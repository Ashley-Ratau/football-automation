"""Never Knock Back: builds the whole scene in Blender 4.2 (Eevee Next) from boxes and renders it.
Every animated value is computed per frame in Python and set directly before each frame renders
(nothing interpolates between keys, so lights and faces switch exactly on their frame).

blender -b --factory-startup -P scene.py -- MODE [options]
  MODE  stills  : each shot's middle frame (and --extra frames) to _tmp/stills/
        render  : frames to _tmp/frames/NNNNN.png (skips frames already on disk)
  --pct N  --samples N  --frames A-B  --step N  --out DIR  --shots S1,S2  --noray  --rtscale 1|2  --at t1,t2 (stills at these times)
"""
import bpy, bmesh, math, json, os, sys, time
from mathutils import Vector, Matrix, Euler, Quaternion
from pathlib import Path

P = Path(__file__).resolve().parent
FPS = 30
END = 39.0
W = json.loads((P / 'assets/vo/words.json').read_text())
argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['stills']
MODE = argv[0]
opt = {argv[i][2:]: (argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith('--') else True)
       for i in range(1, len(argv)) if argv[i].startswith('--')}


def word_t(i):
    return W[i]['s']


def wt(text, line=None, nth=0):
    """start time of a script word (by text, optionally within a line)"""
    hits = [w for w in W if w['w'].strip('.,!?…').lower() == text.lower() and (line is None or w['line'] == line)]
    return hits[nth]['s']


# ------------------------------------------------------------------------------------------------
# colour, materials
# ------------------------------------------------------------------------------------------------
def lin(h):
    h = h.lstrip('#'); c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c) + (1.0,)


MATS = {}


def mat(name, hexcol, rough=0.85, emit=None, strength=0.0, metal=0.0, spec=0.25):
    if name in MATS: return MATS[name]
    m = bpy.data.materials.new(name); m.use_nodes = True
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Base Color'].default_value = lin(hexcol)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    b.inputs['Specular IOR Level'].default_value = spec
    if emit:
        b.inputs['Emission Color'].default_value = lin(emit)
        b.inputs['Emission Strength'].default_value = strength
    MATS[name] = m
    return m


def noise_mat(name, a, b_, scale, rough=0.9):
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes['Principled BSDF']
    tc = nt.nodes.new('ShaderNodeTexCoord'); nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = scale; nz.inputs['Detail'].default_value = 3
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.38; ramp.color_ramp.elements[0].color = lin(a)
    ramp.color_ramp.elements[1].position = 0.62; ramp.color_ramp.elements[1].color = lin(b_)
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector']); nt.links.new(nz.outputs['Fac'], ramp.inputs['Fac'])
    nt.links.new(ramp.outputs['Color'], b.inputs['Base Color'])
    b.inputs['Roughness'].default_value = rough; b.inputs['Specular IOR Level'].default_value = 0.15
    MATS[name] = m
    return m


def decal_mat(name, skin_hex, img_path, n_faces, glow=False):
    """skin colour + face atlas on the front 130deg; mapping Y offset picks the face"""
    m = bpy.data.materials.new(name); m.use_nodes = True
    nt = m.node_tree; b = nt.nodes['Principled BSDF']
    b.inputs['Roughness'].default_value = 0.8; b.inputs['Specular IOR Level'].default_value = 0.2
    uv = nt.nodes.new('ShaderNodeUVMap')
    mp = nt.nodes.new('ShaderNodeMapping'); mp.vector_type = 'POINT'
    mp.inputs['Scale'].default_value = (1, 1 / n_faces, 1)
    tex = nt.nodes.new('ShaderNodeTexImage'); tex.image = bpy.data.images.load(str(img_path))
    tex.extension = 'CLIP'; tex.interpolation = 'Cubic'
    nt.links.new(uv.outputs['UV'], mp.inputs['Vector']); nt.links.new(mp.outputs['Vector'], tex.inputs['Vector'])
    mix = nt.nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    mix.inputs['A'].default_value = lin(skin_hex)
    nt.links.new(tex.outputs['Alpha'], mix.inputs['Factor']); nt.links.new(tex.outputs['Color'], mix.inputs['B'])
    nt.links.new(mix.outputs['Result'], b.inputs['Base Color'])
    if glow:  # monster: features glow white, alpha x 6
        b.inputs['Emission Color'].default_value = (1, 1, 1, 1)
        g = nt.nodes.new('ShaderNodeMath'); g.operation = 'MULTIPLY'; g.inputs[1].default_value = 6.0
        nt.links.new(tex.outputs['Alpha'], g.inputs[0]); nt.links.new(g.outputs[0], b.inputs['Emission Strength'])
        b.inputs['Roughness'].default_value = 0.95
    m['_mapping'] = mp.name; m['_n'] = n_faces
    MATS[name] = m
    return m


def set_face(m, idx):
    mp = m.node_tree.nodes[m['_mapping']]
    mp.inputs['Location'].default_value[1] = (m['_n'] - 1 - idx) / m['_n']


def set_emit(m, strength, hexcol=None):
    b = m.node_tree.nodes['Principled BSDF']
    b.inputs['Emission Strength'].default_value = strength
    if hexcol: b.inputs['Base Color'].default_value = lin(hexcol)


# ------------------------------------------------------------------------------------------------
# scene reset, collections
# ------------------------------------------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
SC = bpy.context.scene
COLL = {}


def coll(name):
    if name not in COLL:
        c = bpy.data.collections.new(name); SC.collection.children.link(c); COLL[name] = c
    return COLL[name]


def empty(name, loc=(0, 0, 0), parent=None, c='EXT'):
    o = bpy.data.objects.new(name, None); coll(c).objects.link(o)
    o.parent = parent; o.location = loc; o.empty_display_size = 0.3
    return o


def obj_from_bm(name, bm, m, c, parent=None, loc=(0, 0, 0), smooth=False):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free()
    if isinstance(m, (list, tuple)):
        for mm in m: me.materials.append(mm)
    else:
        me.materials.append(m)
    if smooth:
        for p in me.polygons: p.use_smooth = True
    o = bpy.data.objects.new(name, me); coll(c).objects.link(o)
    o.parent = parent; o.location = loc
    return o


def bm_box(bm, size, center=(0, 0, 0), rz=0.0, mi=0):
    r = bmesh.ops.create_cube(bm, size=1.0)
    vs = r['verts']
    M = Matrix.Translation(center) @ Matrix.Rotation(rz, 4, 'Z') @ Matrix.Diagonal((*size, 1))
    bmesh.ops.transform(bm, matrix=M, verts=vs)
    for f in {f for v in vs for f in v.link_faces}: f.material_index = mi
    return vs


def bm_cyl(bm, r, h, center=(0, 0, 0), seg=24, r2=None, rot=None, mi=0):
    M = Matrix.Translation(center) @ (rot.to_4x4() if rot else Matrix())
    res = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r,
                                radius2=r if r2 is None else r2, depth=h, matrix=M)
    for f in {f for v in res['verts'] for f in v.link_faces}: f.material_index = mi
    return res['verts']


def box(name, size, loc, m, c='EXT', parent=None):
    bm = bmesh.new(); bm_box(bm, size); return obj_from_bm(name, bm, m, c, parent, loc)


class Static:
    """merge static boxes into one mesh per collection: far fewer objects to sync per frame"""
    def __init__(self, c):
        self.c, self.bm, self.mats = c, bmesh.new(), []

    def mi(self, m):
        if m not in self.mats: self.mats.append(m)
        return self.mats.index(m)

    def box(self, m, size, center, rz=0.0):
        bm_box(self.bm, size, center, rz, self.mi(m))

    def cyl(self, m, r, h, center, seg=20, r2=None, rot=None):
        bm_cyl(self.bm, r, h, center, seg, r2, rot, self.mi(m))

    def prism(self, m, w, d, z0, rh, cx, cy):  # gable roof, ridge along y
        bm = self.bm; i = self.mi(m)
        pts = [(-w / 2, -d / 2, z0), (w / 2, -d / 2, z0), (0, -d / 2, z0 + rh),
               (-w / 2, d / 2, z0), (w / 2, d / 2, z0), (0, d / 2, z0 + rh)]
        v = [bm.verts.new((x + cx, y + cy, z)) for x, y, z in pts]
        for f in [(v[0], v[1], v[2]), (v[5], v[4], v[3]), (v[0], v[2], v[5], v[3]), (v[1], v[4], v[5], v[2]), (v[0], v[3], v[4], v[1])]:
            bm.faces.new(f).material_index = i

    def done(self, name):
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        return obj_from_bm(name, self.bm, self.mats, self.c)


# ------------------------------------------------------------------------------------------------
# palette
# ------------------------------------------------------------------------------------------------
M = dict(
    grass=noise_mat('grass', '#336B24', '#42802B', 0.06),
    road=noise_mat('road', '#212126', '#2E2E33', 0.5),
    dash=mat('dash', '#FAC726', 0.6),
    walk=mat('walk', '#A6A6A0', 0.9),
    curb=mat('curb', '#8A8A86', 0.9),
    white=mat('white', '#E8E4DA', 0.7),
    void=mat('void', '#000000', 1.0, spec=0.0),
    win=mat('win', '#3A2E1E', 0.5, emit='#FCC773', strength=3.2),
    porchbulb=mat('porchbulb', '#FFE2B0', 0.5, emit='#FFD49A', strength=6.0),
    bulb=mat('bulb', '#FFE7C4', 0.4, emit='#FFBD6B', strength=9.0),
    globe=mat('globe', '#FFF1D8', 0.3, emit='#FFC98A', strength=14.0),
    pole=mat('pole', '#2B2D33', 0.6, metal=0.4),
    trunk=mat('trunk', '#5A3B22'),
    leaf1=mat('leaf1', '#2C5A22'), leaf2=mat('leaf2', '#244C1D'),
    brick=mat('brick', '#8E3E2E', 0.9), stone=mat('stone', '#6E6A66', 0.9), roofdark=mat('roofdark', '#3A2A2A'),
    clock=mat('clock', '#F5E2B0', 0.5, emit='#F5E2B0', strength=2.4),
    hand=mat('hand', '#141414', 0.5),
    gold=mat('gold', '#D4A537', 0.32, metal=0.85, spec=0.5),
    wood=mat('wood', '#7A5233'), deck=mat('deck', '#6B4A2E'),
    monster=mat('monster_body', '#0B0B0F', 1.0, spec=0.0),
    moon=mat('moon', '#E8EEFF', 0.5, emit='#E8EEFF', strength=3.0),
)
HOUSE_COLS = [('#C0533F', '#3B2B2B'), ('#4F7CA8', '#2D3340'), ('#D9B44A', '#4A3326'), ('#6E9E6A', '#33302C'),
              ('#B7A089', '#3B2F2F'), ('#8D6CA6', '#2E2A36'), ('#D98E4A', '#3D2A24')]
DOOR_COLS = ['#6B2E1E', '#2E4A3A', '#3C3C5A', '#7A1F24', '#4B3621', '#203A55', '#5A2340']

# ------------------------------------------------------------------------------------------------
# world: gradient sky, tiny stars, moon
# ------------------------------------------------------------------------------------------------
world = bpy.data.worlds.new('night'); SC.world = world; world.use_nodes = True
wn = world.node_tree; bg = wn.nodes['Background']
tc = wn.nodes.new('ShaderNodeTexCoord'); sep = wn.nodes.new('ShaderNodeSeparateXYZ')
wn.links.new(tc.outputs['Generated'], sep.inputs[0])
mr = wn.nodes.new('ShaderNodeMapRange'); mr.inputs['From Min'].default_value = 0.0; mr.inputs['From Max'].default_value = 0.7
wn.links.new(sep.outputs['Z'], mr.inputs['Value'])
ramp = wn.nodes.new('ShaderNodeValToRGB')
ramp.color_ramp.elements[0].color = lin('#212B54'); ramp.color_ramp.elements[1].color = lin('#060917')
wn.links.new(mr.outputs['Result'], ramp.inputs['Fac'])
vor = wn.nodes.new('ShaderNodeTexVoronoi'); vor.inputs['Scale'].default_value = 260
wn.links.new(tc.outputs['Generated'], vor.inputs['Vector'])
st = wn.nodes.new('ShaderNodeMapRange'); st.inputs['From Min'].default_value = 0.035; st.inputs['From Max'].default_value = 0.0
st.inputs['To Min'].default_value = 0.0; st.inputs['To Max'].default_value = 1.6
wn.links.new(vor.outputs['Distance'], st.inputs['Value'])
hz = wn.nodes.new('ShaderNodeMath'); hz.operation = 'MULTIPLY'; wn.links.new(st.outputs['Result'], hz.inputs[0])
hm = wn.nodes.new('ShaderNodeMath'); hm.operation = 'GREATER_THAN'; hm.inputs[1].default_value = 0.12
wn.links.new(sep.outputs['Z'], hm.inputs[0]); wn.links.new(hm.outputs[0], hz.inputs[1])
add = wn.nodes.new('ShaderNodeMix'); add.data_type = 'RGBA'; add.blend_type = 'ADD'
add.inputs['Factor'].default_value = 1.0
wn.links.new(ramp.outputs['Color'], add.inputs['A']); wn.links.new(hz.outputs[0], add.inputs['B'])
wn.links.new(add.outputs['Result'], bg.inputs['Color'])
bg.inputs['Strength'].default_value = 1.0

moon_l = bpy.data.lights.new('moon', 'SUN'); moon_l.energy = 0.55; moon_l.color = lin('#9EB8FF')[:3]; moon_l.angle = math.radians(1.5)
moon_o = bpy.data.objects.new('moon', moon_l); SC.collection.objects.link(moon_o)
moon_o.rotation_euler = Euler((math.radians(52), 0, math.radians(-150)))
bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=22)
obj_from_bm('moon_disc', bm, M['moon'], 'EXT', loc=(-260, 560, 300), smooth=True)

# ------------------------------------------------------------------------------------------------
# town: ground, road, sidewalks, houses, lamps, trees, tower
# ------------------------------------------------------------------------------------------------
ext = Static('EXT')
ext.box(M['grass'], (900, 900, 1), (0, 0, -0.5))
ext.box(M['road'], (420, 12, 0.06), (0, 0, 0.03))
for x in range(-200, 200, 7): ext.box(M['dash'], (3, 0.35, 0.02), (x, 0, 0.07))
for sy in (1, -1):
    ext.box(M['walk'], (420, 4, 0.25), (0, sy * 8, 0.125))
    ext.box(M['curb'], (420, 0.35, 0.3), (0, sy * 6.1, 0.15))

DOORS, PORCH_LIGHTS = {}, []
porch_ld = bpy.data.lights.new('porch', 'POINT'); porch_ld.energy = 650; porch_ld.color = lin('#FFC98A')[:3]
porch_ld.shadow_soft_size = 0.3; porch_ld.use_shadow = False


def house(x, side, i, hero=False):
    """side=+1: north row (front faces -y at y=14), -1: south row (front faces +y at y=-14)"""
    wall, roof = HOUSE_COLS[i % len(HOUSE_COLS)]
    mw, mr = mat(f'wall{i % 7}', wall, 0.9), mat(f'roof{i % 7}', roof, 0.8)
    w, d, h = (20, 16, 10) if hero else (18, 15, 9.5 + (i % 3) * 0.8)
    fy = side * 14            # front wall plane
    cy = fy + side * d / 2
    ext.box(mw, (w, d, h), (x, cy, h / 2))
    # gable roof (ridge along y, triangle faces the street)
    rp = Static.prism
    if side == 1:
        ext.prism(mr, w + 1.4, d + 1.4, h, 6.0, x, cy)
    else:
        ext.prism(mr, w + 1.4, d + 1.4, h, 6.0, x, cy)
    out = -side  # outward normal of the front wall along y
    # two lit windows + one attic window
    for wx in (-w / 2 + 4.2, w / 2 - 4.2):
        ext.box(M['white'], (3.6, 0.3, 3.6), (x + wx, fy + out * 0.12, 5.4))
        ext.box(M['win'], (3.0, 0.32, 3.0), (x + wx, fy + out * 0.14, 5.4))
        ext.box(M['white'], (3.0, 0.34, 0.18), (x + wx, fy + out * 0.15, 5.4))
        ext.box(M['white'], (0.18, 0.34, 3.0), (x + wx, fy + out * 0.15, 5.4))
    ext.box(M['white'], (2.2, 0.3, 2.2), (x, fy + out * 0.12, h + 2.0))
    ext.box(M['win'], (1.7, 0.32, 1.7), (x, fy + out * 0.14, h + 2.0))
    # door: void panel in the wall, door slab on a hinge
    ext.box(M['white'], (4.4, 0.34, 8.0), (x, fy + out * 0.1, 4.0))
    ext.box(M['void'], (3.6, 0.36, 7.4), (x, fy + out * 0.12, 3.7))
    hinge = empty(f'door{i}_hinge', (x - 1.8, fy + out * 0.42, 0.15))
    dm = mat(f'door{i % 7}', DOOR_COLS[i % 7], 0.7)
    bm = bmesh.new(); bm_box(bm, (3.6, 0.22, 7.25), (1.8, 0, 3.625))
    bm_cyl(bm, 0.18, 0.3, (3.1, out * 0.2, 3.5), 12, rot=Euler((math.pi / 2, 0, 0)).to_matrix(), mi=1)
    obj_from_bm(f'door{i}', bm, [dm, M['gold']], 'EXT', hinge)
    if side == -1: hinge.rotation_euler.z = math.pi; hinge.location.x = x + 1.8
    DOORS[i] = dict(hinge=hinge, side=side, x=x)
    # porch light beside the door
    ext.box(M['pole'], (0.7, 0.5, 0.9), (x + 3.0, fy + out * 0.4, 8.0))
    ext.box(M['porchbulb'], (0.5, 0.52, 0.6), (x + 3.0, fy + out * 0.45, 7.95))
    pl = bpy.data.objects.new(f'porch{i}', porch_ld); coll('EXT').objects.link(pl)
    pl.location = (x + 3.0, fy + out * 1.2, 7.6); PORCH_LIGHTS.append(pl)
    # path to the sidewalk + steps
    ext.box(M['walk'], (3.6, abs(fy) - 10, 0.2), (x, side * (10 + (abs(fy) - 10) / 2), 0.1))
    ext.box(M['stone'], (5.0, 1.2, 0.5), (x, fy + out * 0.8, 0.25))


north = [-66, -44, -22, 0, 22, 44, 66]
south = [-55, -33, -11, 11, 33, 55]
for i, x in enumerate(north): house(x, 1, i, hero=(x == 0))
for j, x in enumerate(south): house(x, -1, 10 + j)
HERO = 3  # north index of x=0

# hero porch: deck, posts, roof, fence, mailbox
ext.box(M['deck'], (17, 4.4, 0.6), (0, 11.8, 0.3))
for px in (-8, 8): ext.box(M['white'], (0.5, 0.5, 8.0), (px, 9.9, 4.3))
ext.box(MATS.get('roof3', M['roofdark']), (18, 5.2, 0.5), (0, 11.6, 8.55))
for fx in [x * 0.9 for x in range(-11, -2)] + [x * 0.9 for x in range(3, 12)]:
    ext.box(M['white'], (0.28, 0.2, 2.0), (fx, 10.6, 1.0))
for sx, ex_ in ((-10, -2.4), (2.4, 10)):
    ext.box(M['white'], (ex_ - sx, 0.16, 0.22), ((sx + ex_) / 2, 10.6, 1.4))
ext.box(M['white'], (0.3, 0.3, 3.0), (5.0, 9.4, 1.5)); ext.box(mat('mailbox', '#3A5F8A', 0.6), (1.0, 1.6, 1.0), (5.0, 9.4, 3.3))

# streetlamps: 13.2 tall, 30 apart, one shared light datablock + one bulb material
lamp_ld = bpy.data.lights.new('streetlamp', 'SPOT'); lamp_ld.energy = 4200; lamp_ld.color = lin('#FFBD6B')[:3]
lamp_ld.spot_size = math.radians(118); lamp_ld.spot_blend = 0.45; lamp_ld.shadow_soft_size = 0.4
LAMPS = []
for lx in (-75, -45, -15, 15, 45, 75):
    ext.cyl(M['pole'], 0.25, 13.2, (lx, 8.6, 6.6), 12)
    ext.box(M['pole'], (0.3, 2.8, 0.3), (lx, 7.3, 13.1))
    ext.box(M['pole'], (1.4, 1.4, 0.6), (lx, 6.0, 12.9))
    ext.box(M['bulb'], (1.0, 1.0, 0.2), (lx, 6.0, 12.55))
    o = bpy.data.objects.new(f'lamp{lx}', lamp_ld); coll('EXT').objects.link(o); o.location = (lx, 6.0, 12.3); LAMPS.append(o)
# the last light: a globe on the corner by the tower
globe_ld = bpy.data.lights.new('globe', 'POINT'); globe_ld.energy = 9000; globe_ld.color = lin('#FFC98A')[:3]; globe_ld.shadow_soft_size = 0.9
ext.cyl(M['pole'], 0.3, 11, (88, 8.6, 5.5), 12)
bm = bmesh.new(); bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.95)
obj_from_bm('globe', bm, M['globe'], 'EXT', loc=(88, 8.6, 11.9), smooth=True)
o = bpy.data.objects.new('globe_light', globe_ld); coll('EXT').objects.link(o); o.location = (88, 8.6, 11.9)

# trees behind and between houses
import random
random.seed(7)
for tx, ty in [(-77, 36), (-55, 40), (-33, 35), (-11, 42), (11, 38), (33, 41), (55, 36), (77, 40), (-90, 22), (100, 40),
               (-44, -38), (-22, -42), (0, -36), (22, -40), (44, -37), (-66, -36), (66, -40), (-11, 34), (30, 30)]:
    s = 0.85 + random.random() * 0.5
    ext.box(M['trunk'], (1.1 * s, 1.1 * s, 6 * s), (tx, ty, 3 * s))
    ext.box(M['leaf1'], (6 * s, 6 * s, 4.5 * s), (tx, ty, 7.5 * s), rz=random.random())
    ext.box(M['leaf2'], (4.2 * s, 4.2 * s, 3.2 * s), (tx, ty, 10.8 * s), rz=random.random())

# swing set in the yard of the house at x=22
for px in (17.5, 24.5):
    for py in (9.6, 12.4):
        ext.box(M['pole'], (0.25, 0.25, 6.6), (px, 11 + (py - 11) * 0.6, 3.2))
ext.box(M['pole'], (7.6, 0.3, 0.3), (21, 11, 6.5))
SWING = empty('swing_pivot', (21, 11, 6.4))
bm = bmesh.new(); bm_box(bm, (0.08, 0.08, 4.6), (-0.8, 0, -2.3)); bm_box(bm, (0.08, 0.08, 4.6), (0.8, 0, -2.3))
bm_box(bm, (2.0, 0.8, 0.18), (0, 0, -4.6), mi=1)
obj_from_bm('swing', bm, [M['pole'], mat('seat', '#B3402F')], 'EXT', SWING)

# rocking chair on the hero porch
ROCK = empty('rocker_pivot', (-5.0, 11.8, 0.6))
bm = bmesh.new()
for sx in (-0.9, 0.9):
    bm_box(bm, (0.16, 2.4, 0.16), (sx, 0, 0.08)); bm_box(bm, (0.14, 0.14, 1.6), (sx, -0.6, 0.9)); bm_box(bm, (0.14, 0.14, 3.2), (sx, 0.8, 1.7))
bm_box(bm, (2.0, 1.7, 0.18), (0, 0.1, 1.6)); bm_box(bm, (2.0, 0.16, 1.8), (0, 0.85, 2.7))
obj_from_bm('rocker', bm, M['wood'], 'EXT', ROCK)

# clock tower with lit clock face and a gold bell in the belfry
TX, TY = 95, 26
ext.box(M['brick'], (8, 8, 28), (TX, TY, 14))
for sx in (-3.4, 3.4):
    for sy in (-3.4, 3.4):
        ext.box(M['brick'], (1.2, 1.2, 5.5), (TX + sx, TY + sy, 30.75))
ext.box(M['stone'], (9, 9, 0.8), (TX, TY, 28.2)); ext.box(M['stone'], (9, 9, 0.8), (TX, TY, 33.6))
ext.cyl(M['roofdark'], 6.6, 6, (TX, TY, 37.0), 4, r2=0.0, rot=Euler((0, 0, math.pi / 4)).to_matrix())
ext.cyl(M['stone'], 3.3, 0.4, (TX, TY - 4.05, 22), 32, rot=Euler((math.pi / 2, 0, 0)).to_matrix())
ext.cyl(M['clock'], 3.0, 0.4, (TX, TY - 4.2, 22), 48, rot=Euler((math.pi / 2, 0, 0)).to_matrix())
for k in range(12):
    a = k * math.pi / 6
    ext.box(M['hand'], (0.22, 0.1, 0.6 if k % 3 else 0.9), (TX + 2.45 * math.sin(a), TY - 4.42, 22 + 2.45 * math.cos(a)), rz=0)
CLOCK_C = (TX, TY - 4.5, 22)
MIN_HAND = empty('min_pivot', CLOCK_C); HOUR_HAND = empty('hour_pivot', CLOCK_C); SEC_HAND = empty('sec_pivot', CLOCK_C)
box('min_hand', (0.24, 0.1, 2.5), (0, 0, 1.1), M['hand'], 'EXT', MIN_HAND)
box('hour_hand', (0.34, 0.1, 1.6), (0, -0.05, 0.7), M['hand'], 'EXT', HOUR_HAND)
box('sec_hand', (0.08, 0.1, 2.6), (0, -0.1, 1.0), mat('sec', '#B3262B', 0.5), 'EXT', SEC_HAND)
BELL = empty('bell_pivot', (TX, TY, 32.6))
bm = bmesh.new(); bm_cyl(bm, 1.65, 2.3, (0, 0, -1.6), 32, r2=0.85); bm_cyl(bm, 0.3, 0.6, (0, 0, -3.0), 12)
obj_from_bm('bell', bm, M['gold'], 'EXT', BELL, smooth=True)
ext.box(M['wood'], (8, 0.5, 0.5), (TX, TY, 32.8))
belfry_ld = bpy.data.lights.new('belfry', 'POINT'); belfry_ld.energy = 900; belfry_ld.color = lin('#FFC98A')[:3]
o = bpy.data.objects.new('belfry_light', belfry_ld); coll('EXT').objects.link(o); o.location = (TX, TY - 1.5, 30.3)
ext.done('town')

# ------------------------------------------------------------------------------------------------
# interior set (far away from the town): living room, front door onto a black void
# ------------------------------------------------------------------------------------------------
O = Vector((0, 400, 0))
I = Static('INT')
wallp, wains, floor_ = mat('wallpaper', '#3F5A58', 0.9), mat('wainscot', '#283A38', 0.85), mat('floor', '#6E4A2F', 0.75)
ceil = mat('ceiling', '#C9C1B0', 0.95)


def iv(x, y, z): return (O.x + x, O.y + y, O.z + z)


I.box(floor_, (32, 26, 0.4), iv(0, 12, -0.2))
for k in range(-15, 16, 2): I.box(mat('floorline', '#5A3B24', 0.8), (0.08, 26, 0.02), iv(k, 12, 0.005))
I.box(ceil, (32, 26, 0.4), iv(0, 12, 14.2))
for sx in (-15.25, 15.25):
    I.box(wallp, (0.5, 26, 14), iv(sx, 12, 7)); I.box(wains, (0.56, 26, 4.2), iv(sx, 12, 2.1))
I.box(wallp, (32, 0.5, 14), iv(0, 24.25, 7)); I.box(wains, (32, 0.56, 4.2), iv(0, 24.0, 2.1))
# front wall at y=0 with the door opening x[-1.9,1.9] z[0,7.6]
for a, b in ((-16, -1.9), (1.9, 16)):
    I.box(wallp, (b - a, 0.5, 14), iv((a + b) / 2, -0.25, 7)); I.box(wains, (b - a, 0.56, 4.2), iv((a + b) / 2, 0.0, 2.1))
I.box(wallp, (3.8, 0.5, 6.4), iv(0, -0.25, 10.8))
I.box(M['white'], (0.35, 0.7, 7.9), iv(-2.07, 0.0, 3.95)); I.box(M['white'], (0.35, 0.7, 7.9), iv(2.07, 0.0, 3.95))
I.box(M['white'], (4.5, 0.7, 0.35), iv(0, 0.0, 7.78))
# the void outside: a closed black box
I.box(M['void'], (26, 0.4, 30), iv(0, -16, 12)); I.box(M['void'], (0.4, 16, 30), iv(-13, -8, 12)); I.box(M['void'], (0.4, 16, 30), iv(13, -8, 12))
I.box(M['void'], (26, 16, 0.4), iv(0, -8, -0.15)); I.box(M['void'], (26, 16, 0.4), iv(0, -8, 26))
# porch-light glow on the floor just outside the door (the gap under the door shows it)
GLOW = mat('doorglow', '#000000', 1.0, emit='#FFB870', strength=2.2)
I.box(GLOW, (3.6, 1.2, 0.02), iv(0, -0.75, 0.075))
# sofa against the back wall, table + lamp, rug, frames, window, coat rack
sofa = mat('sofa', '#7A2E3A', 0.9)
I.box(sofa, (11, 3.6, 1.9), iv(4, 21.4, 0.95)); I.box(sofa, (11, 1.2, 4.2), iv(4, 22.9, 2.1))
I.box(sofa, (1.1, 3.6, 2.9), iv(-1.6, 21.4, 1.45)); I.box(sofa, (1.1, 3.6, 2.9), iv(9.6, 21.4, 1.45))
I.box(mat('cushion', '#8E3A47', 0.9), (4.6, 3.0, 0.5), iv(1.6, 21.2, 2.1)); I.box(mat('cushion', '#8E3A47', 0.9), (4.6, 3.0, 0.5), iv(6.6, 21.2, 2.1))
I.box(mat('rug', '#5B3A6E', 0.95), (12, 8, 0.06), iv(2, 13, 0.03))
I.box(M['wood'], (3, 3, 2.6), iv(-6.5, 21.5, 1.3))
I.cyl(mat('lampbase', '#C9B27A', 0.5), 0.5, 2.2, iv(-6.5, 21.5, 3.7), 16)
LAMPSHADE = mat('lampshade', '#F2DDB0', 0.6, emit='#FFD49A', strength=3.0)
I.cyl(LAMPSHADE, 1.3, 1.6, iv(-6.5, 21.5, 5.4), 24, r2=0.85)
for fx, fz, fc in ((-15.0, 8, '#C9A15A'), (15.0, 8.5, '#8A5A3A')):
    I.box(mat('frame' + fc, fc, 0.6), (0.3, 3.6, 2.8), iv(fx + (0.2 if fx < 0 else -0.2), 8, fz))
    I.box(mat('pic' + fc, '#4A6E8A' if fx < 0 else '#6E8A4A', 0.8), (0.32, 3.0, 2.2), iv(fx + (0.22 if fx < 0 else -0.22), 8, fz))
NIGHTWIN = mat('nightwin', '#0A1430', 0.3, emit='#2A3E7A', strength=0.7)
I.box(M['white'], (0.4, 5.6, 5.6), iv(-15.0, 15, 7)); I.box(NIGHTWIN, (0.45, 4.8, 4.8), iv(-15.0, 15, 7))
I.box(M['white'], (0.5, 4.8, 0.2), iv(-15.0, 15, 7)); I.box(M['white'], (0.5, 0.2, 4.8), iv(-15.0, 15, 7))
I.box(M['wood'], (0.3, 0.3, 7), iv(-5.5, 1.6, 3.5)); I.box(M['wood'], (2.4, 0.2, 0.2), iv(-5.5, 1.6, 6.8))
I.box(mat('coat', '#3A4E2A', 0.9), (1.4, 0.9, 3.0), iv(-6.2, 1.6, 5.0))
I.box(mat('shoe_mat', '#5A4A3A', 0.95), (4.2, 1.8, 0.06), iv(0, 1.4, 0.03))
I.done('room')
# interior door (opens inward), hinge on the left edge
IDOOR = empty('idoor_hinge', iv(-1.85, 0.12, 0.25), c='INT')
bm = bmesh.new(); bm_box(bm, (3.7, 0.22, 7.3), (1.85, 0, 3.65))
for px, pz in ((0.95, 5.2), (2.75, 5.2), (0.95, 1.9), (2.75, 1.9)): bm_box(bm, (1.25, 0.06, 2.2), (px, 0.13, pz), mi=2)
bm_cyl(bm, 0.18, 0.4, (3.15, 0.22, 3.5), 12, rot=Euler((math.pi / 2, 0, 0)).to_matrix(), mi=1)
bm_box(bm, (0.5, 0.18, 0.12), (3.1, 0.18, 4.6), mi=1); bm_box(bm, (0.5, 0.18, 0.12), (3.1, 0.18, 4.9), mi=1)
obj_from_bm('idoor', bm, [mat('idoor', '#6B2E1E', 0.7), M['gold'], mat('idoorpanel', '#5A2618', 0.7)], 'INT', IDOOR)
# interior lights
ceil_ld = bpy.data.lights.new('ceiling', 'POINT'); ceil_ld.energy = 1600; ceil_ld.color = lin('#FFD7A8')[:3]; ceil_ld.shadow_soft_size = 1.2
lamp2_ld = bpy.data.lights.new('tablelamp', 'POINT'); lamp2_ld.energy = 420; lamp2_ld.color = lin('#FFC98A')[:3]
hall_ld = bpy.data.lights.new('hall', 'POINT'); hall_ld.energy = 700; hall_ld.color = lin('#FFD7A8')[:3]; hall_ld.shadow_soft_size = 0.8
dark_ld = bpy.data.lights.new('darkfill', 'POINT'); dark_ld.energy = 0; dark_ld.color = lin('#7F9CFF')[:3]; dark_ld.shadow_soft_size = 2
do_ = bpy.data.objects.new('darkfill', dark_ld); coll('INT').objects.link(do_); do_.location = iv(5, 3, 9)
fill_ld = bpy.data.lights.new('fill', 'AREA'); fill_ld.energy = 2600; fill_ld.size = 22; fill_ld.color = lin('#FFE2C0')[:3]
fo = bpy.data.objects.new('fill', fill_ld); coll('INT').objects.link(fo); fo.location = iv(0, 11, 13.6)
for nm, ld, p in (('ceil', ceil_ld, iv(1, 13, 13)), ('tablelamp', lamp2_ld, iv(-6.5, 21.5, 5.4)), ('hall', hall_ld, iv(-3, 5, 12.5))):
    o = bpy.data.objects.new(nm, ld); coll('INT').objects.link(o); o.location = p
I.bm = None
fixture = Static('INT'); fixture.cyl(LAMPSHADE, 1.1, 0.6, iv(1, 13, 13.7), 20); fixture.done('ceiling_fixture')
moonfill_ld = bpy.data.lights.new('moonfill', 'AREA'); moonfill_ld.energy = 260; moonfill_ld.color = lin('#9EB8FF')[:3]; moonfill_ld.size = 5
o = bpy.data.objects.new('moonfill', moonfill_ld); coll('INT').objects.link(o); o.location = iv(-14.2, 15, 7)
o.rotation_euler = Euler((0, math.radians(-90), 0))

# claw: three long black fingers curl from the void round the door frame (one shot only)
CLAW = empty('claw', iv(1.86, 0.44, 5.0), c='CLAW')
CLAW_F = []
for k, (dz, ln) in enumerate(((-0.5, 1.0), (0.0, 1.25), (0.5, 1.1))):
    f = empty(f'claw_f{k}', (0, 0, dz), CLAW, 'CLAW'); f['tilt'] = (-14, 0, 12)[k]
    bm = bmesh.new(); bm_box(bm, (ln, 0.17, 0.17), (ln / 2, 0, 0)); bm_box(bm, (0.2, 0.2, 0.2), (ln, 0.02, 0))
    bm_cyl(bm, 0.09, 0.7, (ln + 0.42, 0.05, 0), 6, r2=0.0, rot=Euler((0, math.pi / 2, 0)).to_matrix())
    obj_from_bm(f'claw_finger{k}', bm, M['monster'], 'CLAW', f)
    CLAW_F.append(f)
bm = bmesh.new(); bm_box(bm, (0.5, 0.9, 1.5), (-0.1, -0.8, 0)); bm_box(bm, (0.42, 6.0, 0.42), (-0.1, -4.0, -0.6))
obj_from_bm('claw_hand', bm, M['monster'], 'CLAW', CLAW)


# ------------------------------------------------------------------------------------------------
# characters
# ------------------------------------------------------------------------------------------------
def head_mesh(r, h, bevel, n_faces_v=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=64, radius1=r, radius2=r, depth=h)
    rim = [e for e in bm.edges if abs(e.verts[0].co.z - e.verts[1].co.z) < 1e-5 and abs(abs(e.verts[0].co.z) - h / 2) < 1e-5]
    bmesh.ops.bevel(bm, geom=rim, offset=bevel, segments=6, profile=0.5, affect='EDGES')
    uv = bm.loops.layers.uv.new('UVMap')
    for f in bm.faces:
        cap = abs(f.normal.z) > 0.6
        for lp in f.loops:
            x, y, z = lp.vert.co
            ang = math.degrees(math.atan2(x, -y))       # 0 = front (-y)
            u = (ang + 65) / 130
            if cap: u = 5.0                              # caps never show the face
            lp[uv].uv = (u, (z + h / 2) / h)
    return bm


def hair_wedge(bm, r_out, r_in, a0, a1, z0, z1, mi=0):
    n = 28
    ring = []
    for k in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * k / n)
        sx, sy = math.sin(a), -math.cos(a)
        ring.append([bm.verts.new((r * sx, r * sy, z)) for r, z in ((r_out, z0), (r_out, z1), (r_in, z1), (r_in, z0))])
    for k in range(n):
        A, B = ring[k], ring[k + 1]
        for q in range(4):
            bm.faces.new((A[q], A[(q + 1) % 4], B[(q + 1) % 4], B[q])).material_index = mi
    bm.faces.new(ring[0][::-1]).material_index = mi; bm.faces.new(ring[-1]).material_index = mi


FACE_IDX = {k: i for i, k in enumerate(['smile', 'stern', 'angry', 'scared', 'panic', 'shock', 'determined'])}


def make_kid(name, scale, skin, shirt, pants, shoes, hair, hair_long, cap=None):
    c = name
    root = empty(f'{name}_root', c=c); root.scale = (scale,) * 3
    hips = empty(f'{name}_hips', (0, 0, 2.0), root, c)
    ms, mp, mshoe, mh = mat(f'{name}_shirt', shirt), mat(f'{name}_pants', pants), mat(f'{name}_shoes', shoes, 0.6), mat(f'{name}_hair', hair, 0.75)
    mskin = mat(f'{name}_skin', skin, 0.8)
    box(f'{name}_torso', (2, 1, 2), (0, 0, 1.0), ms, c, hips)
    legs, arms = {}, {}
    for side, sx in (('R', -0.5), ('L', 0.5)):
        lg = empty(f'{name}_leg{side}', (sx, 0, 0), hips, c)
        bm = bmesh.new(); bm_box(bm, (1, 1, 1.62), (0, 0, -0.81)); bm_box(bm, (1.02, 1.04, 0.38), (0, -0.02, -1.81), mi=1)
        obj_from_bm(f'{name}_legmesh{side}', bm, [mp, mshoe], c, lg)
        legs[side] = lg
    for side, sx in (('R', -1.5), ('L', 1.5)):
        ar = empty(f'{name}_arm{side}', (sx, 0, 1.5), hips, c)
        bm = bmesh.new(); bm_box(bm, (1, 1, 1.4), (0, 0, -0.2 + 0.5 - 0.7 + 0.0)); bm_box(bm, (0.98, 0.98, 0.6), (0, 0, -1.2), mi=1)
        obj_from_bm(f'{name}_armmesh{side}', bm, [ms, mskin], c, ar)
        arms[side] = ar
    neck = empty(f'{name}_neck', (0, 0, 2.0), hips, c)
    face = decal_mat(f'{name}_face', skin, P / 'assets/tex/kid_faces.png', 7)
    hb = head_mesh(0.62, 1.22, 0.22)
    obj_from_bm(f'{name}_head', hb, face, c, neck, (0, 0, 0.63), smooth=True)
    bm = bmesh.new(); bm_cyl(bm, 0.665, 0.36, (0, 0, 1.08), 48)
    if hair_long: hair_wedge(bm, 0.70, 0.58, 62, 298, 0.05, 1.04)
    else: hair_wedge(bm, 0.665, 0.58, 80, 280, 0.62, 1.06)
    obj_from_bm(f'{name}_hair', bm, mh, c, neck, smooth=True)
    capo = None
    if cap:
        mc = mat(f'{name}_cap', cap, 0.7)
        bm = bmesh.new(); bm_cyl(bm, 0.74, 0.46, (0, 0, 1.24), 48, r2=0.6); bm_cyl(bm, 0.1, 0.1, (0, 0, 1.5), 12); bm_box(bm, (1.05, 0.85, 0.08), (0, -0.85, 1.05))
        capo = obj_from_bm(f'{name}_capobj', bm, mc, c, neck, smooth=False)
    return dict(name=name, root=root, hips=hips, legs=legs, arms=arms, neck=neck, face=face, cap=capo, scale=scale)


THEO = make_kid('Theo', 1.0, '#EDC29A', '#2F8F6F', '#2A3A5C', '#1E1E1E', '#4A2E1B', False)
SIS = make_kid('Sis', 0.8, '#EDC29A', '#F2B630', '#7B4FA0', '#EDEDED', '#B5532A', True, cap='#D7262E')
# flashlight in Theo's right hand: light points down the arm, plus a faint beam cone
fl = empty('flash_mount', (0, -0.1, -1.55), THEO['arms']['R'], 'FLASH')
bm = bmesh.new(); bm_cyl(bm, 0.24, 1.0, (0, 0, 0), 16); bm_cyl(bm, 0.3, 0.12, (0, 0, -0.55), 16, mi=1)
obj_from_bm('flashlight', bm, [mat('flashbody', '#2A2A30', 0.5, metal=0.5), mat('lens', '#FFF6E0', 0.2, emit='#FFF2D0', strength=8)], 'FLASH', fl, (0, 0, 0))
flash_ld = bpy.data.lights.new('flash', 'SPOT'); flash_ld.energy = 1400; flash_ld.spot_size = math.radians(34); flash_ld.spot_blend = 0.3
flash_ld.color = lin('#FFF2D8')[:3]; flash_ld.shadow_soft_size = 0.1
FLASH = bpy.data.objects.new('flash_light', flash_ld); coll('FLASH').objects.link(FLASH); FLASH.parent = fl; FLASH.location = (0, 0, -0.62)
beam = bpy.data.materials.new('beam'); beam.use_nodes = True; beam.surface_render_method = 'BLENDED'
bb = beam.node_tree.nodes['Principled BSDF']; bb.inputs['Alpha'].default_value = 0.045
bb.inputs['Emission Color'].default_value = lin('#FFF2D8'); bb.inputs['Emission Strength'].default_value = 0.35
bb.inputs['Base Color'].default_value = (0, 0, 0, 1)
beam.use_backface_culling = False
L_ = 7.0
bm = bmesh.new(); bmesh.ops.create_cone(bm, cap_ends=False, segments=32, radius1=0.3, radius2=L_ * math.tan(math.radians(17)), depth=L_,
                                        matrix=Matrix.Translation((0, 0, -L_ / 2 - 0.6)))
obj_from_bm('beam', bm, beam, 'FLASH', fl, smooth=True)
# loose red cap prop (left on the floor)
bm = bmesh.new(); bm_cyl(bm, 0.74, 0.46, (0, 0, 0.23), 48, r2=0.6); bm_cyl(bm, 0.1, 0.1, (0, 0, 0.5), 12); bm_box(bm, (1.05, 0.85, 0.08), (0, -0.85, 0.04))
CAPPROP = obj_from_bm('cap_prop', bm, MATS['Sis_cap'], 'CAPPROP', loc=iv(0.9, 2.6, 0.0))
CAPPROP.scale = (0.8,) * 3; CAPPROP.rotation_euler = Euler((math.radians(-8), math.radians(10), math.radians(140)))

# the monster
MON = {}
mroot = empty('mon_root', c='MON'); MON['root'] = mroot
waist = empty('mon_waist', (0, 0, 4.4), mroot, 'MON'); MON['waist'] = waist
mm = M['monster']
for side, sx in (('R', -0.45), ('L', 0.45)):
    lg = empty(f'mon_leg{side}', (sx, 0, 0), waist, 'MON')
    box(f'mon_legmesh{side}', (0.62, 0.62, 4.4), (0, 0, -2.2), mm, 'MON', lg); MON['leg' + side] = lg
box('mon_chest', (1.6, 0.7, 3.4), (0, 0, 1.7), mm, 'MON', waist)
for side, sx in (('R', -1.05), ('L', 1.05)):
    ar = empty(f'mon_arm{side}', (sx, 0, 3.15), waist, 'MON')
    box(f'mon_armmesh{side}', (0.42, 0.42, 5.8), (0, 0, -2.75), mm, 'MON', ar)
    fingers = []
    for k, a in enumerate((-14, 0, 14)):
        fp = empty(f'mon_f{side}{k}', (0.12 * (k - 1), 0, -5.65), ar, 'MON')
        fp.rotation_euler = Euler((0, math.radians(a), 0))
        box(f'mon_fmesh{side}{k}', (0.13, 0.13, 1.1), (0, 0, -0.55), mm, 'MON', fp)
        fingers.append(fp)
    MON['arm' + side] = ar; MON['f' + side] = fingers
mneck = empty('mon_neck', (0, 0, 3.4), waist, 'MON'); MON['neck'] = mneck
MON['face'] = decal_mat('mon_face', '#0B0B0F', P / 'assets/tex/monster_faces.png', 2, glow=True)
obj_from_bm('mon_head', head_mesh(0.86, 1.8, 0.3), MON['face'], 'MON', mneck, (0, 0, 0.95), smooth=True)

# ------------------------------------------------------------------------------------------------
# camera, render settings
# ------------------------------------------------------------------------------------------------
cam_d = bpy.data.cameras.new('cam'); cam_d.sensor_fit = 'VERTICAL'; cam_d.sensor_height = 24; cam_d.clip_start = 0.1; cam_d.clip_end = 2000
CAM = bpy.data.objects.new('cam', cam_d); SC.collection.objects.link(CAM); SC.camera = CAM
R = SC.render
R.engine = 'BLENDER_EEVEE_NEXT'; R.resolution_x, R.resolution_y = 1080, 1920
R.resolution_percentage = int(opt.get('pct', 100)); R.fps = FPS
R.image_settings.file_format = 'PNG'; R.image_settings.color_mode = 'RGB'; R.image_settings.compression = 15
R.use_motion_blur = False
SC.view_settings.view_transform = 'Standard'; SC.view_settings.look = 'None'; SC.view_settings.exposure = 0.0
E = SC.eevee
E.taa_render_samples = int(opt.get('samples', 32))
E.use_shadows = True
E.use_raytracing = not opt.get('noray', False)
try:
    E.ray_tracing_options.resolution_scale = str(opt.get('rtscale', '2'))
except Exception:
    pass
E.shadow_ray_count = 1; E.shadow_step_count = 6


# ------------------------------------------------------------------------------------------------
# animation helpers
# ------------------------------------------------------------------------------------------------
def ease_out(x):
    x = min(max(x, 0.0), 1.0); return 1 - (1 - x) ** 3


def ease_io(x):
    x = min(max(x, 0.0), 1.0); return x * x * (3 - 2 * x)


def back(x, s=2.2):
    x = min(max(x, 0.0), 1.0); x -= 1; return x * x * ((s + 1) * x + s) + 1


def lerp(a, b, k): return a + (b - a) * k


def vlerp(a, b, k): return Vector(a).lerp(Vector(b), k)


def wave(t, f, ph=0.0): return math.sin(2 * math.pi * f * t + ph)


POSES = {
    'idle': {},
    'sit': dict(legL=-88, legR=-88, lean=-4, armL=-12, armR=-12),
    'scared': dict(armL=-28, armR=-28, armLy=-10, armRy=10, lean=-6, headx=-6),
    'pull': dict(armR=40, armL=-14, lean=10),
    'pulled': dict(armL=-70, armLy=-20, lean=-8, headz=150),
    'fist_up': dict(armR=-150, armRy=8, lean=4, headx=-10),
    'flash': dict(armR=-52, lean=3),
    'flash_scared': dict(armR=-52, armL=-30, armLy=-14, lean=-5, headx=-4),
    'flash_aim': dict(armR=-63, lean=4, headx=12),
}
CH = ['legL', 'legR', 'armL', 'armR', 'armLy', 'armRy', 'lean', 'headx', 'headz', 'heady', 'hipz']


def pose_at(track, t):
    """track: [(t, pose, face)], ease-out cubic over 0.28 s; the face swaps on the same frame"""
    cur = None; prev = None
    for k in track:
        if k[0] <= t: prev, cur = cur, k
    if cur is None: cur = track[0]
    a = POSES[prev[1]] if prev else POSES[cur[1]]
    b = POSES[cur[1]]
    e = ease_out((t - cur[0]) / 0.28)
    return {c: lerp(a.get(c, 0.0), b.get(c, 0.0), e) for c in CH}, cur[2]


def apply_kid(K, t, track, loc, rz, walk=0.0, extra=None, seed=0.0):
    p, face = pose_at(track, t)
    if extra: p.update({k: p.get(k, 0) + v for k, v in extra.items()})
    r = K['root']; r.location = loc; r.rotation_euler = Euler((0, 0, math.radians(rz)))
    s = seed
    # idle: head drift, nod, breathing lean, arm sway, slight roll, each with its own phase
    p['headz'] += 5 * wave(t, 1.3 / 4, s); p['headx'] += 2.5 * wave(t, 1.3 / 2.6, s + 1.1); p['heady'] += 1.2 * wave(t, 0.37, s + 2)
    p['lean'] += 1.5 * wave(t, 0.28, s + 0.5)
    p['armL'] += 3 * wave(t, 0.4, s + 3); p['armR'] += 3 * wave(t, 0.43, s + 4)
    if walk:
        ph = 2 * math.pi * walk * t
        p['legL'] += 26 * math.sin(ph); p['legR'] -= 26 * math.sin(ph)
        if abs(p['armL']) < 40: p['armL'] -= 20 * math.sin(ph)
        if abs(p['armR']) < 40: p['armR'] += 20 * math.sin(ph)
    K['hips'].location.z = 2.0 + p['hipz']
    K['hips'].rotation_euler = Euler((math.radians(p['lean']), 0, 0))
    K['legs']['L'].rotation_euler = Euler((math.radians(p['legL']), 0, 0))
    K['legs']['R'].rotation_euler = Euler((math.radians(p['legR']), 0, 0))
    K['arms']['L'].rotation_euler = Euler((math.radians(p['armL']), math.radians(p['armLy']), 0))
    K['arms']['R'].rotation_euler = Euler((math.radians(p['armR']), math.radians(p['armRy']), 0))
    K['neck'].rotation_euler = Euler((math.radians(p['headx']), math.radians(p['heady']), math.radians(p['headz'])))
    set_face(K['face'], FACE_IDX[face])


def apply_mon(t, loc, rz, bend=0.0, neck=0.0, roll=0.0, walk=0.0, armL=0.0, armR=0.0, armLy=0.0, armRy=0.0, curl=0.0, face=0, breathe=True):
    r = MON['root']; r.location = loc; r.rotation_euler = Euler((0, 0, math.radians(rz)))
    b = 2.0 * wave(t, 0.22) if breathe else 0.0
    lg = 0.0
    if walk:
        ph = 2 * math.pi * walk * t; lg = 26 * math.sin(ph)
        armL += 10 * math.sin(ph); armR -= 10 * math.sin(ph)
    MON['legL'].rotation_euler = Euler((math.radians(lg), 0, 0)); MON['legR'].rotation_euler = Euler((math.radians(-lg), 0, 0))
    MON['waist'].rotation_euler = Euler((math.radians(bend + b), 0, 0))
    MON['neck'].rotation_euler = Euler((math.radians(neck + 1.5 * wave(t, 0.31, 1)), math.radians(roll), math.radians(2.5 * wave(t, 0.19, 2))))
    MON['armL'].rotation_euler = Euler((math.radians(armL + 2 * wave(t, 0.27, 3)), math.radians(armLy), 0))
    MON['armR'].rotation_euler = Euler((math.radians(armR + 2 * wave(t, 0.24, 4)), math.radians(armRy), 0))
    for side in ('L', 'R'):
        for k, f in enumerate(MON['f' + side]):
            f.rotation_euler.x = math.radians(curl + 6 * wave(t, 0.5, k))
    set_face(MON['face'], face)


def put_cam(pos, tgt, fov_deg, t, lt, handheld=True, push=None):
    pos, tgt = Vector(pos), Vector(tgt)
    if handheld:
        d = (tgt - pos).length; a = 0.02 + 0.006 * d
        pos = pos + Vector((a * wave(t, 0.23, 0.3) + 0.4 * a * wave(t, 0.61, 1.7), a * wave(t, 0.19, 2.1), a * wave(t, 0.29, 0.9)))
        tgt = tgt + Vector((1.4 * a * wave(t, 0.17, 1.3), 1.4 * a * wave(t, 0.21, 0.2), 1.4 * a * wave(t, 0.26, 2.6)))
    CAM.location = pos
    CAM.rotation_euler = (tgt - pos).to_track_quat('-Z', 'Y').to_euler()
    cam_d.lens = 12 / math.tan(math.radians(fov_deg) / 2)


# ------------------------------------------------------------------------------------------------
# timeline: lights, doors, clock, bell
# ------------------------------------------------------------------------------------------------
T_OUT = wt('out', 'L10') + 0.06          # the blackout word
T_BACK = wt('back', 'L11') + 0.06        # lights come back
T_FLASH = wt('When', 'L11') + 0.08       # flashlight clicks on
T_MID = wt('midnight', 'L04')
T_SHUT = wt('shut', 'L02')
T_OPEN = wt('open', 'L13')
T_TWO = wt('two', 'L18')
KNOCKS_OUT = [11.98, 12.72]              # the thing's two slow knocks
KNOCKS_SIS = [18.28, 18.66]              # her two knocks back


def flicker(t, t0, turning_off=True):
    """0.12 s flicker at the change: lit while both sines are above -0.25"""
    if t < t0: return 1.0 if turning_off else 0.0
    if t >= t0 + 0.12: return 0.0 if turning_off else 1.0
    tt = t - t0
    lit = math.sin(61 * tt) > -0.25 and math.sin(37 * tt + 1.0) > -0.25
    return 1.0 if lit else 0.0


def power(t):
    if t < T_OUT + 0.12: return flicker(t, T_OUT, True)
    return flicker(t, T_BACK, False)


def apply_world(t, shot):
    p = power(t)
    dark = 1 - p
    bg.inputs['Strength'].default_value = lerp(1.0, 0.12, dark) * (1.0 if 'EXT' in shot['sets'] else 0.0)
    moon_l.energy = lerp(0.55, 0.04, dark)
    set_emit(M['moon'], lerp(3.0, 0.4, dark))
    lamp_ld.energy = 4200 * p; globe_ld.energy = 9000 * p; porch_ld.energy = 650 * p; belfry_ld.energy = 900 * p
    set_emit(M['bulb'], 9.0 * p, '#FFE7C4' if p else '#5A5A58')
    set_emit(M['globe'], 14.0 * p, '#FFF1D8' if p else '#5A5A58')
    set_emit(M['porchbulb'], 6.0 * p, '#FFE2B0' if p else '#5A5A58')
    set_emit(M['win'], 3.2 * p, '#3A2E1E' if p else '#0E1018')
    set_emit(M['clock'], 2.4 * p, '#F5E2B0' if p else '#3A372E')
    ceil_ld.energy = 1600 * p; fill_ld.energy = 2600 * p; dark_ld.energy = 320 * dark; lamp2_ld.energy = 420 * p; hall_ld.energy = 700 * p
    set_emit(LAMPSHADE, 3.0 * p, '#F2DDB0' if p else '#4A4438')
    set_emit(NIGHTWIN, lerp(0.7, 0.18, dark)); moonfill_ld.energy = lerp(260, 60, dark)
    glow_on = p if t < 25.0 else 0.0
    set_emit(GLOW, 2.2 * glow_on)
    flash_ld.energy = 1400 if t >= T_FLASH else 0.0
    bb.inputs['Emission Strength'].default_value = 0.35 if t >= T_FLASH else 0.0
    # clock: minute hand ticks onto 12 at "midnight", second hand ticks every 0.5 s, bell swings after
    minute = -6.0 if t < T_MID else 0.0
    MIN_HAND.rotation_euler = Euler((0, math.radians(minute), 0)); HOUR_HAND.rotation_euler = Euler((0, math.radians(-0.5), 0))
    SEC_HAND.rotation_euler = Euler((0, math.radians(6 * math.floor(t * 2) - 6 * math.floor(T_MID * 2)), 0))
    sw = 26 * math.sin(2 * math.pi * 0.85 * (t - T_MID)) * min(1, (t - T_MID) / 0.4) if T_MID <= t < T_OUT else 0.0
    BELL.rotation_euler = Euler((math.radians(sw), 0, 0))
    SWING.rotation_euler = Euler((math.radians(9 * math.sin(2 * math.pi * 0.33 * t)), 0, 0))
    ROCK.rotation_euler = Euler((math.radians(9 * math.sin(2 * math.pi * 0.75 * t)), 0, 0))
    # neighbours slam their doors shut, one by one, landing on "shut"
    for i, d in DOORS.items():
        ang = 0.0
        if i in (0, 1, 2):
            ts = T_SHUT - 0.03 - (2 - i) * 0.42
            ang = -100 * (1 - back((t - (ts - 0.32)) / 0.32, 1.4)) if t < ts else 0.0
            if t < ts - 0.32: ang = -100
        base = 0 if d['side'] == 1 else 180
        d['hinge'].rotation_euler = Euler((0, 0, math.radians(base + ang)))
    # interior door: jolts on each knock, swings open by itself before "open"
    jolt = sum(math.exp(-(t - k) / 0.06) * (1 if t >= k else 0) for k in KNOCKS_OUT + KNOCKS_SIS)
    ang = 0.9 * jolt * (1 if t < 20 else 0)
    if t >= T_OPEN - 1.0:
        ang = 78 * ease_io((t - (T_OPEN - 1.0)) / 1.15)
    IDOOR.rotation_euler = Euler((0, 0, math.radians(ang)))


# ------------------------------------------------------------------------------------------------
# shots
# ------------------------------------------------------------------------------------------------
def cut(word, line):  # cuts land 0.04 s before the word
    return wt(word, line) - 0.04


SH = []


def shot(name, t0, sets, fn): SH.append(dict(name=name, t0=t0, sets=sets, fn=fn))


THEO_T = [(0, 'sit', 'stern'), (13.32, 'pull', 'scared'), (15.3, 'scared', 'scared'), (22.36, 'flash_scared', 'panic'),
          (24.0, 'flash_aim', 'scared'), (27.2, 'flash', 'scared'), (33.08, 'flash_scared', 'shock'), (34.4, 'flash', 'shock')]
SIS_T = [(0, 'sit', 'smile'), (13.32, 'pulled', 'smile'), (15.02, 'idle', 'smile'), (16.55, 'fist_up', 'determined')]


def S1(t, lt):  # rule: high wide over the town, push in
    k = ease_io(lt / 4.46)
    put_cam(vlerp((-46, -9, 44), (-9, -3.5, 12.5), k), vlerp((10, 18, 0), (0, 14, 4.5), k), lerp(64, 54, k), t, lt, handheld=False)
    apply_mon(t, (0, -300, -50), 0)


def S2(t, lt):  # street level along the row: doors slam
    put_cam((-84, 3.2, 4.2), (-24, 14, 4.8), 50, t, lt)


def S3(t, lt):  # inside: the two of them on the sofa
    put_cam(iv(4.0, 11.0, 5.8), iv(4.2, 20.8, 4.2), 50, t, lt)
    apply_kid(THEO, t, THEO_T, iv(2.2, 20.8, 0.15), 0, seed=0.3)
    apply_kid(SIS, t, SIS_T, iv(6.2, 20.8, 0.55), -8, seed=1.7)


def S4a(t, lt):  # clock: the minute hand ticks onto 12, the bell above
    put_cam((TX - 5, TY - 30, 13), (TX, TY - 4.3, 26.5), 44, t, lt)


def S4b(t, lt):  # low on the porch: long black legs walk up to the door
    put_cam((5.5, 3.0, 1.3), (0.5, 14, 4.2), 52, t, lt)
    k = ease_out(lt / 1.4)
    apply_mon(t, vlerp((16, 6.5, 0.6), (0.4, 11.6, 0.6), k), lerp(130, 180, k), walk=1.1 if lt < 1.4 else 0)


def S5(t, lt):  # the door from inside: two slow knocks, feet in the light under it
    put_cam(iv(1.0, 9.5, 1.3), iv(0, 0, 3.0), 48, t, lt)
    apply_mon(t, iv(0, -0.95, 0.0), 180, breathe=False)


def S6(t, lt):  # Theo pulls his sister away from the door
    put_cam(iv(7.5, 14.5, 5.6), iv(0, 5, 3.6), 52, t, lt)
    k = ease_io(lt / 1.4)
    apply_kid(THEO, t, THEO_T, vlerp(iv(-1.0, 3.6, 0), iv(-0.6, 7.6, 0), k), 180, walk=2.0 if lt < 1.4 else 0, seed=0.3)
    apply_kid(SIS, t, SIS_T, vlerp(iv(0.6, 2.4, 0), iv(0.8, 6.0, 0), k), 200, walk=2.0 if lt < 1.4 else 0, seed=1.7)


def S7(t, lt):  # close: she grins
    put_cam(iv(0.7, 2.3, 3.75), iv(0.8, 6.1, 3.45), 40, t, lt)
    apply_kid(SIS, t, SIS_T, iv(0.8, 6.1, 0), 0, seed=1.7)
    apply_kid(THEO, t, THEO_T, iv(-2.6, 9.6, 0), 10, seed=0.3)


def S8(t, lt):  # low angle: her fist goes up toward the door
    put_cam(iv(-2.6, 8.8, 1.0), iv(0.3, 0.2, 4.4), 52, t, lt)
    k = ease_io(lt / 0.9)
    apply_kid(SIS, t, SIS_T, vlerp(iv(0.7, 4.2, 0), iv(0.5, 1.45, 0), k), 0, walk=2.2 if lt < 0.9 else 0, seed=1.7)


def S9(t, lt):  # close on the fist: two knocks back
    put_cam(iv(-4.2, 2.6, 3.4), iv(-0.6, 0.35, 2.8), 40, t, lt)
    arm = -150
    for kt in KNOCKS_SIS:
        if t >= kt - 0.22:
            x = (t - (kt - 0.22)) / 0.22
            arm = lerp(-150 if kt == KNOCKS_SIS[0] else -112, -93, ease_out(x)) if x < 1 else lerp(-93, -112, ease_out((t - kt) / 0.12))
    if t >= KNOCKS_SIS[1] + 0.12: arm = -112
    apply_kid(SIS, t, SIS_T, iv(0.5, 1.45, 0), 0, extra={'armR': arm + 150}, seed=1.7)


def S10(t, lt):  # wide: every light on the street goes out
    put_cam((-24, -3.0, 7.0), (1, 13, 6.5), 60, t, lt)
    apply_mon(t, (0.4, 11.6, 0.6), 180)


def S11(t, lt):  # dark: the flashlight clicks on, she's gone, the lights come back
    put_cam(iv(5.8, 13.0, 5.6), iv(-0.8, 4.0, 2.6), 52, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-0.4, 7.4, 0), 10 + 32 * math.sin(lt * 2.4 - 0.6), seed=0.3)


def S12(t, lt):  # the cap on the floor, in the beam
    put_cam(iv(2.4, 6.2, 1.7), iv(0.9, 2.6, 0.3), 38, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-2.6, 10.5, 0), math.degrees(math.atan2(-(0.9 + 2.6), -(2.6 - 10.5))) * -1 + 0, seed=0.3)
    aim_theo_at(iv(0.9, 2.6, 0.2))


def aim_theo_at(target):
    """turn Theo and tilt his flashlight arm so the beam lands on the target"""
    r = THEO['root']; bpy.context.view_layer.update()
    sh = THEO['arms']['R'].matrix_world.translation
    d = Vector(target) - sh
    r.rotation_euler.z = math.atan2(d.x, -d.y) * 1.0 + math.radians(4)
    pitch = math.degrees(math.atan2(-d.z, Vector((d.x, d.y)).length))
    THEO['arms']['R'].rotation_euler.x = math.radians(-(90 - pitch))


def S13(t, lt):  # the front door swings open by itself onto black
    put_cam(iv(-1.2, 11.5, 4.0), iv(0, 0, 3.7), 44, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-3.4, 7.2, 0), 8, seed=0.3)


def S14(t, lt):  # twist: slow push on the dark doorway
    k = ease_io(lt / 1.96)
    put_cam(vlerp(iv(0, 15.0, 4.6), iv(0, 10.0, 4.3), k), iv(0, 0, 3.9), 50, t, lt, handheld=False)


def S15a(t, lt):  # outside: it stands on the porch roof, one long arm hanging past the door
    put_cam((9.0, -6.0, 2.0), (1.5, 12.0, 10.5), 62, t, lt)
    apply_mon(t, (2.6, 11.2, 8.8), 0, bend=30, neck=-16, armR=-26, armRy=-6, armL=-4, curl=25, face=0)


def S15b(t, lt):  # three long fingers curl round the door frame
    put_cam(iv(3.6, 5.6, 5.0), iv(2.0, 0.3, 5.0), 40, t, lt)
    for i, f in enumerate(CLAW_F):
        f.rotation_euler = Euler((0, math.radians(f['tilt']), math.radians(lerp(-95, -4, ease_out((lt - 0.12 * i) / 1.1)) + 3 * wave(t, 0.6, i))))
    apply_kid(THEO, t, THEO_T, iv(-3.6, 9.4, 0), 24, seed=0.3)


def S16(t, lt):  # close: Theo, terrified, in his own flashlight
    put_cam(iv(-0.9, 3.6, 4.7), iv(-0.4, 7.4, 4.6), 36, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-0.4, 7.4, 0), 0, seed=0.3)


T17 = cut('It', 'L17')


def bend_at(t):
    return 72 * ease_io((t - (T17 + 0.15)) / 0.95)


def S17(t, lt):  # it bends down into the doorway
    put_cam(iv(1.8, 11.0, 1.6), iv(0, 0, 5.0), 50, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-3.6, 6.4, 0), -12, seed=0.3)
    b = bend_at(t)
    apply_mon(t, iv(0, -5.3, 0), 180, bend=b, neck=-b * 0.85, armL=-b * 0.5, armR=-b * 0.5, face=0)


def S18(t, lt):  # close-up: "I heard two." head snaps sideways on "two"
    b = 72
    snap = 24 * back((t - T_TWO) / 0.14, 2.2) if t >= T_TWO else 0.0
    face = 1 if wt('I', 'L18') - 0.03 <= t < W[-1]['e'] + 0.05 else 0
    apply_mon(t, iv(0, -5.3, 0), 180, bend=b, neck=-b * 0.85, armL=-36, armR=-36, roll=snap, face=face)
    bpy.context.view_layer.update()
    hp = MON['neck'].matrix_world @ Vector((0, 0, 0.95))
    put_cam(hp + Vector((0.3, 6.6, -0.5)), hp + Vector((0, 0, -0.15)), 38, t, lt)
    apply_kid(THEO, t, THEO_T, iv(-3.6, 6.4, 0), -12, seed=0.3)


shot('S1', 0.0, ['EXT', 'MON'], S1)
shot('S2', cut('Every', 'L02'), ['EXT'], S2)
shot('S3', cut('Tonight', 'L03'), ['INT', 'Theo', 'Sis'], S3)
shot('S4a', cut('At', 'L04'), ['EXT'], S4a)
shot('S4b', cut('something', 'L04'), ['EXT', 'MON'], S4b)
shot('S5', cut('Two', 'L05'), ['INT', 'MON'], S5)
shot('S6', cut('Theo', 'L06'), ['INT', 'Theo', 'Sis'], S6)
shot('S7', cut('But', 'L07'), ['INT', 'Theo', 'Sis'], S7)
shot('S8', cut('She', 'L08'), ['INT', 'Sis'], S8)
shot('S9', cut('and', 'L09'), ['INT', 'Sis'], S9)
shot('S10', cut('Every', 'L10'), ['EXT', 'MON'], S10)
shot('S11', cut('When', 'L11'), ['INT', 'Theo', 'FLASH'], S11)
shot('S12', cut('only', 'L12'), ['INT', 'Theo', 'FLASH', 'CAPPROP'], S12)
shot('S13', cut('And', 'L13'), ['INT', 'Theo', 'FLASH', 'CAPPROP'], S13)
shot('S14', cut('It', 'L14'), ['INT', 'CAPPROP'], S14)
shot('S15a', cut('Every', 'L15'), ['EXT', 'MON'], S15a)
shot('S15b', cut('one', 'L15'), ['INT', 'CLAW', 'Theo', 'FLASH', 'CAPPROP'], S15b)
shot('S16', cut('She', 'L16'), ['INT', 'Theo', 'FLASH'], S16)
shot('S17', T17, ['INT', 'Theo', 'FLASH', 'MON'], S17)
shot('S18', cut('I', 'L18'), ['INT', 'MON', 'Theo', 'FLASH'], S18)
for i, s in enumerate(SH): s['t1'] = SH[i + 1]['t0'] if i + 1 < len(SH) else END
ALL_SETS = ['EXT', 'INT', 'MON', 'Theo', 'Sis', 'FLASH', 'CAPPROP', 'CLAW']


def apply(t):
    s = next(s for s in reversed(SH) if s['t0'] <= t + 1e-6)
    for c in ALL_SETS:
        coll(c).hide_render = c not in s['sets']
    apply_world(t, s)
    s['fn'](t, t - s['t0'])
    return s


def frame_t(f): return (f - 1) / FPS


N_FRAMES = int(round(END * FPS))
print(f'SHOTS {len(SH)} frames {N_FRAMES}', flush=True)
for s in SH: print(f"  {s['name']:5s} {s['t0']:6.2f}-{s['t1']:6.2f}", flush=True)
(P / '_tmp').mkdir(exist_ok=True)
(P / '_tmp/shots.json').write_text(json.dumps([{k: s[k] for k in ('name', 't0', 't1')} for s in SH], indent=1))


def render_to(path):
    R.filepath = str(path); bpy.ops.render.render(write_still=True)


if MODE == 'stills':
    out = P / '_tmp/stills'; out.mkdir(parents=True, exist_ok=True)
    want = opt.get('shots')
    times = []
    if opt.get('at'):
        times = [(f'at{float(x):05.2f}', float(x)) for x in str(opt['at']).split(',')]
    else:
        for s in SH:
            if want and s['name'] not in want.split(','): continue
            times.append((s['name'], (s['t0'] + s['t1']) / 2))
    for nm, t in times:
        t0 = time.time(); apply(t); render_to(out / f'{nm}.png')
        print(f'STILL {nm} t={t:.2f} {time.time() - t0:.1f}s', flush=True)
elif MODE == 'save':
    bpy.ops.wm.save_as_mainfile(filepath=str(P / '_tmp/never_knock_back.blend'))
elif MODE == 'render':
    out = P / '_tmp' / str(opt.get('out', 'frames')); out.mkdir(parents=True, exist_ok=True)
    a, b = (1, N_FRAMES)
    if opt.get('frames'): a, b = map(int, str(opt['frames']).split('-'))
    step = int(opt.get('step', 1))
    for f in range(a, b + 1, step):
        fp = out / f'{f:05d}.png'
        if fp.exists() and fp.stat().st_size > 0: continue
        t0 = time.time(); s = apply(frame_t(f))
        tmp = out / f'{f:05d}.tmp.png'; render_to(tmp); os.replace(tmp, fp)
        print(f'FRAME {f}/{N_FRAMES} {s["name"]} {time.time() - t0:.1f}s', flush=True)
print('Done', flush=True)
