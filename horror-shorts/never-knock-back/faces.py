"""Face decals, drawn flat in Pillow and stacked into atlases (one face per 1024x578 row).
Kids: black strokes on transparent, features in the middle 45%. Monster: white features (they glow).
Each face is drawn at the head's true aspect, then stretched to 1024x578 so it lands undistorted
on the front 130 degrees of the cylinder head."""
from pathlib import Path
from PIL import Image, ImageDraw
import math

P = Path(__file__).resolve().parent
OUT = P / 'assets/tex'; OUT.mkdir(parents=True, exist_ok=True)
H = 578
KID_FACES = ['smile', 'stern', 'angry', 'scared', 'panic', 'shock', 'determined']
MON_FACES = ['grin', 'speak']
SS = 4  # supersample


def canvas(w):
    return Image.new('RGBA', (w * SS, H * SS), (0, 0, 0, 0))


def S(*v):
    return [x * SS for x in v]


def kid(kind, w):
    im = canvas(w); d = ImageDraw.Draw(im); cx = w / 2; K = (12, 12, 14, 255); W_ = (255, 255, 255, 255)
    ey, ex, lw = 262, 58, 13

    def eye(x, y, rw=17, rh=27, white=False, pupil=1.0):
        if white:
            d.ellipse(S(x - rw - 9, y - rh - 9, x + rw + 9, y + rh + 9), fill=W_, outline=K, width=7 * SS)
            pr = rw * 0.55 * pupil
            d.ellipse(S(x - pr, y - pr * 1.3, x + pr, y + pr * 1.3), fill=K)
        else:
            d.ellipse(S(x - rw, y - rh, x + rw, y + rh), fill=K)
            d.ellipse(S(x - rw * 0.25 - 6, y - rh * 0.55 - 6, x - rw * 0.25 + 6, y - rh * 0.55 + 6), fill=W_)

    def brow(x, y, ang, ln=44):  # ang>0 lifts the outer end
        side = 1 if x > cx else -1
        a = math.radians(ang)
        x0, y0 = x - side * ln / 2 * math.cos(a), y + ln / 2 * math.sin(a)
        x1, y1 = x + side * ln / 2 * math.cos(a), y - ln / 2 * math.sin(a)
        d.line(S(x0, y0, x1, y1), fill=K, width=lw * SS)
        for px, py in ((x0, y0), (x1, y1)):
            d.ellipse(S(px - lw / 2, py - lw / 2, px + lw / 2, py + lw / 2), fill=K)

    def arc(y, wdt, depth, up=True):  # smile (up=True) or frown
        pts = [(cx + wdt * (i / 20 - 0.5), y + (depth if up else -depth) * (1 - (2 * i / 20 - 1) ** 2)) for i in range(21)]
        d.line([tuple(S(*p)) for p in pts], fill=K, width=lw * SS, joint='curve')
        for p in (pts[0], pts[-1]):
            d.ellipse(S(p[0] - lw / 2, p[1] - lw / 2, p[0] + lw / 2, p[1] + lw / 2), fill=K)

    def mouth_o(y, rw, rh, teeth=False):
        d.ellipse(S(cx - rw, y - rh, cx + rw, y + rh), fill=(70, 18, 24, 255), outline=K, width=8 * SS)
        if teeth:
            d.rectangle(S(cx - rw * 0.6, y - rh + 6, cx + rw * 0.6, y - rh + 18), fill=W_)

    if kind == 'smile':
        eye(cx - ex, ey); eye(cx + ex, ey); brow(cx - ex, ey - 52, 8); brow(cx + ex, ey - 52, 8); arc(355, 92, 30)
    elif kind == 'stern':
        eye(cx - ex, ey, rh=22); eye(cx + ex, ey, rh=22); brow(cx - ex, ey - 44, -4); brow(cx + ex, ey - 44, -4)
        d.line(S(cx - 34, 362, cx + 34, 362), fill=K, width=lw * SS)
    elif kind == 'angry':
        eye(cx - ex, ey + 4, rh=20); eye(cx + ex, ey + 4, rh=20); brow(cx - ex, ey - 36, 24); brow(cx + ex, ey - 36, 24); arc(372, 70, 20, up=False)
    elif kind == 'scared':
        eye(cx - ex, ey, white=True, rw=17, rh=24, pupil=0.8); eye(cx + ex, ey, white=True, rw=17, rh=24, pupil=0.8)
        brow(cx - ex, ey - 62, -22); brow(cx + ex, ey - 62, -22)
        pts = [(cx - 40 + 10 * i, 368 + (7 if i % 2 else -7)) for i in range(9)]
        d.line([tuple(S(*p)) for p in pts], fill=K, width=10 * SS, joint='curve')
    elif kind == 'panic':
        eye(cx - ex, ey - 4, white=True, rw=21, rh=30, pupil=0.6); eye(cx + ex, ey - 4, white=True, rw=21, rh=30, pupil=0.6)
        brow(cx - ex, ey - 74, -26); brow(cx + ex, ey - 74, -26); mouth_o(378, 34, 40, teeth=True)
    elif kind == 'shock':
        eye(cx - ex, ey - 6, white=True, rw=24, rh=32, pupil=0.35); eye(cx + ex, ey - 6, white=True, rw=24, rh=32, pupil=0.35)
        brow(cx - ex, ey - 82, -10); brow(cx + ex, ey - 82, -10); mouth_o(380, 20, 30)
    elif kind == 'determined':
        eye(cx - ex, ey + 2, rh=21); eye(cx + ex, ey + 2, rh=21); brow(cx - ex, ey - 38, 18); brow(cx + ex, ey - 38, 18)
        d.line(S(cx - 38, 364, cx + 26, 356), fill=K, width=lw * SS)
    return im


def monster(kind, w):
    im = canvas(w); d = ImageDraw.Draw(im); cx = w / 2; W_ = (255, 255, 255, 255)
    for side in (-1, 1):  # hollow, tilted, pupil-less eyes
        ex, ey = cx + side * 92, 222
        pts = []
        for i in range(40):
            a = 2 * math.pi * i / 40
            x, y = 62 * math.cos(a), 30 * math.sin(a) * (1.0 if math.sin(a) > 0 else 0.55)
            t = math.radians(-22 * side)  # inner corners drop
            pts.append((ex + x * math.cos(t) - y * math.sin(t), ey + x * math.sin(t) + y * math.cos(t)))
        d.polygon([tuple(S(*p)) for p in pts], fill=W_)
    # the grin: a wide upward curve of separate, gapped teeth
    open_ = kind == 'speak'
    n, span = 13, 330
    for i in range(n):
        u = i / (n - 1) * 2 - 1
        x = cx + u * span / 2
        y = 372 - 62 * (u ** 2)                # corners curl up
        th = 46 * (1 - 0.35 * u ** 2) * (1.35 if open_ else 1.0)
        tw = 17
        top = y - (8 if open_ else 0)
        d.rounded_rectangle(S(x - tw / 2, top - th / 2, x + tw / 2, top + th / 2), radius=6 * SS, fill=W_)
        if open_:
            d.rounded_rectangle(S(x - tw / 2, top + th / 2 + 18, x + tw / 2, top + th + 10), radius=6 * SS, fill=W_)
    return im


def atlas(faces, fn, true_w, name):
    rows = [fn(k, true_w).resize((1024, H), Image.LANCZOS) for k in faces]
    out = Image.new('RGBA', (1024, H * len(rows)), (0, 0, 0, 0))
    for i, r in enumerate(rows): out.paste(r, (0, i * H))
    out.save(OUT / name)
    return out


# kid head: r 0.62, h 1.22 -> front 130deg arc = 1.407 wide; monster: r 0.86, h 1.8 -> 1.951 wide
atlas(KID_FACES, kid, round(H * 0.62 * math.radians(130) / 1.22), 'kid_faces.png')
atlas(MON_FACES, monster, round(H * 0.86 * math.radians(130) / 1.8), 'monster_faces.png')
# preview sheet
prev = Image.new('RGBA', (1024 * 3, H * 3), (230, 190, 150, 255))
k = Image.open(OUT / 'kid_faces.png'); m = Image.open(OUT / 'monster_faces.png')
for i in range(7):
    prev.alpha_composite(k.crop((0, i * H, 1024, (i + 1) * H)), ((i % 3) * 1024, (i // 3) * H))
bg = Image.new('RGBA', (1024, H), (10, 10, 12, 255)); bg.alpha_composite(m.crop((0, 0, 1024, H)))
prev.paste(bg, (1024, 2 * H)); bg = Image.new('RGBA', (1024, H), (10, 10, 12, 255)); bg.alpha_composite(m.crop((0, H, 1024, 2 * H)))
prev.paste(bg, (2048, 2 * H))
prev.convert('RGB').resize((1536, 867)).save(P / '_tmp/faces_preview.png')
print('faces ok')
