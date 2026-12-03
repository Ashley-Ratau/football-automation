"""Burn captions onto the rendered frames and encode the Short.
python edit.py [frames_dir] [out.mp4] [step]
Captions: one word at a time, Title Case, Montserrat ExtraBold 104 px, white, 13 px black outline, black shadow
4 px right / 7 px down at 60 %, key words red #EC1C24, centred with their middle at 64 % of the height.
Each word appears 0.03 s before it is spoken and stays until the next; the last word holds 0.25 s after it ends."""
from pathlib import Path
import json, re, subprocess, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter

P = Path(__file__).resolve().parent
def find_ffmpeg():
    """ffmpeg on PATH, else $FFMPEG, else the imageio-ffmpeg binary (PC)"""
    import os, shutil
    if os.environ.get('FFMPEG'): return os.environ['FFMPEG']
    if shutil.which('ffmpeg'): return shutil.which('ffmpeg')
    try:
        import imageio_ffmpeg; return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        return 'ffmpeg'


FFMPEG = find_ffmpeg()
FPS, END, WD, HT = 30, 39.0, 1080, 1920
NF = int(round(END * FPS))
frames = P / '_tmp' / (sys.argv[1] if len(sys.argv) > 1 else 'frames')
out = Path(sys.argv[2]) if len(sys.argv) > 2 else P / 'final video' / 'never-knock-back.mp4'
step = int(sys.argv[3]) if len(sys.argv) > 3 else 1
out.parent.mkdir(parents=True, exist_ok=True)
W = json.loads((P / 'assets/vo/words.json').read_text())
FONT = ImageFont.truetype(str(P / 'assets/fonts/Montserrat-ExtraBold.ttf'), 104)
RED = {'knock', 'knocks', 'knocked', 'door', 'dark', 'home', 'light', 'twice', 'two', 'one', 'cap', 'open', 'midnight', 'child'}


def clean(w): return re.sub(r"[^A-Za-z0-9']", '', w.replace('’', "'"))


def title(w): return w[:1].upper() + w[1:].lower() if w else w


def caption_layer(word):
    txt = title(clean(word)); col = (0xEC, 0x1C, 0x24, 255) if clean(word).lower() in RED else (255, 255, 255, 255)
    l, t, r, b = FONT.getbbox(txt, stroke_width=13)
    w, h = r - l + 40, b - t + 40
    lay = Image.new('RGBA', (w + 8, h + 12), (0, 0, 0, 0))
    sh = Image.new('RGBA', lay.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).text((20 - l + 4, 20 - t + 7), txt, font=FONT, fill=(0, 0, 0, 153), stroke_width=13, stroke_fill=(0, 0, 0, 153))
    lay.alpha_composite(sh)
    ImageDraw.Draw(lay).text((20 - l, 20 - t), txt, font=FONT, fill=col, stroke_width=13, stroke_fill=(0, 0, 0, 255))
    # vertical middle of the glyphs (without shadow) sits at 64 % of the height
    x = (WD - (w + 8)) // 2 + 2
    y = int(HT * 0.64 - (20 + (b - t) / 2))
    return lay, (x, y)


LAYERS = [caption_layer(w['w']) for w in W]


def word_at(t):
    for i, w in enumerate(W):
        on = w['s'] - 0.03
        off = W[i + 1]['s'] - 0.03 if i + 1 < len(W) else w['e'] + 0.25
        if on <= t < off: return i
    return None


def src_frame(f):
    g = 1 + ((f - 1) // step) * step
    return frames / f'{g:05d}.png'


enc = subprocess.Popen([FFMPEG, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{WD}x{HT}', '-r', str(FPS), '-i', '-',
                        '-i', str(P / '_tmp/mix.wav'), '-map', '0:v', '-map', '1:a',
                        '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-maxrate', '6M', '-bufsize', '12M', '-pix_fmt', 'yuv420p',
                        '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-t', f'{END:.3f}', '-movflags', '+faststart', str(out)],
                       stdin=subprocess.PIPE)
cache = {}
for f in range(1, NF + 1):
    t = (f - 1) / FPS
    sp = src_frame(f)
    if sp not in cache:
        cache.clear()
        im = Image.open(sp).convert('RGB')
        if im.size != (WD, HT): im = im.resize((WD, HT), Image.LANCZOS)
        cache[sp] = im
    im = cache[sp].copy().convert('RGBA')
    i = word_at(t)
    if i is not None:
        lay, pos = LAYERS[i]; im.alpha_composite(lay, pos)
    enc.stdin.write(im.convert('RGB').tobytes())
    if f % 150 == 0: print(f'frame {f}/{NF}', flush=True)
enc.stdin.close(); enc.wait()
print('Done', out, 'exit', enc.returncode)
