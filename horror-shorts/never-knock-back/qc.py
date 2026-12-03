"""QC the finished Short: loudness, contact sheet, still stretches, key-word frames, and a Whisper re-check.
python qc.py [video.mp4] [--no-whisper]"""
from pathlib import Path
import difflib, json, re, subprocess, sys
import numpy as np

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
V = Path(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else P / 'final video/never-knock-back.mp4'
Q = P / '_tmp/qc'; Q.mkdir(parents=True, exist_ok=True)
W = json.loads((P / 'assets/vo/words.json').read_text())
BLACKOUT = (W[[w['line'] for w in W].index('L10')]['s'] + 1.5, next(w for w in W if w['line'] == 'L11' and w['w'].startswith('back'))['s'] + 0.1)

# 1. loudness (YouTube normalises to about -14 LUFS)
r = subprocess.run([FFMPEG, '-hide_banner', '-nostats', '-i', str(V), '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True).stderr
summ = r[r.rfind('Summary:'):]
lufs = float(re.search(r'I:\s+(-?[\d.]+) LUFS', summ).group(1)); tp = float(re.search(r'Peak:\s+(-?[\d.]+) dBFS', summ).group(1))
print(f'loudness {lufs} LUFS, true peak {tp} dBFS')

# 2. contact sheet, one frame every 4 s... plus one per second for a short
subprocess.run([FFMPEG, '-v', 'error', '-y', '-i', str(V), '-vf', 'fps=1,scale=180:-1,tile=10x4', '-frames:v', '1', str(Q / 'contact_1s.png')], check=True)
subprocess.run([FFMPEG, '-v', 'error', '-y', '-i', str(V), '-vf', 'fps=1/4,scale=320:-1,tile=8x14', '-frames:v', '1', str(Q / 'contact_4s.png')], check=True)

# 3. still stretches: frames whose mean abs difference from the previous is tiny, for longer than 1 s
raw = subprocess.run([FFMPEG, '-v', 'error', '-i', str(V), '-vf', 'scale=108:192,format=gray', '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
fr = np.frombuffer(raw, np.uint8).reshape(-1, 192, 108).astype(np.int16)
d = np.abs(np.diff(fr, axis=0)).mean(axis=(1, 2))
still = d < 0.15
runs, i = [], 0
while i < len(still):
    if still[i]:
        j = i
        while j < len(still) and still[j]: j += 1
        a, b = (i + 1) / 30, (j + 1) / 30
        if b - a > 1.0 and not (a >= BLACKOUT[0] - 0.2 and b <= BLACKOUT[1] + 0.2): runs.append((round(a, 2), round(b, 2)))
        i = j
    else:
        i += 1
print('still stretches > 1 s outside the blackout:', runs or 'none')

# 4. frames on key words (caption should sit on its shot)
keys = [('never', 'L01'), ('shut', 'L02'), ('midnight', 'L04'), ('knocks', 'L05'), ('game', 'L07'), ('Twice', 'L09'), ('out', 'L10'),
        ('cap', 'L12'), ('open', 'L13'), ('child', 'L15'), ('one', 'L17'), ('two', 'L18')]
for k, ln in keys:
    w = next(x for x in W if x['line'] == ln and x['w'].strip('.,').lower() == k.lower())
    subprocess.run([FFMPEG, '-v', 'error', '-y', '-ss', f"{w['s'] + 0.05:.2f}", '-i', str(V), '-frames:v', '1', '-vf', 'scale=360:-1', str(Q / f'key_{ln}_{k}.png')], check=True)
print('key frames in', Q)

# 5. transcribe the final audio and compare with the script
if '--no-whisper' not in sys.argv:
    from faster_whisper import WhisperModel
    pcm = subprocess.run([FFMPEG, '-v', 'error', '-i', str(V), '-f', 'f32le', '-ac', '1', '-ar', '16000', '-'], capture_output=True, check=True).stdout
    segs, _ = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8').transcribe(np.frombuffer(pcm, np.float32), language='en', beam_size=5)
    heard = ' '.join(s.text.strip() for s in segs)
    norm = lambda s: re.sub(r"[^a-z0-9' ]", '', s.lower()).split()
    a, b = norm(' '.join(w['w'] for w in W)), norm(heard)
    sm = difflib.SequenceMatcher(None, a, b)
    print(f'Whisper on the final mix: {sm.ratio() * 100:.1f}% match')
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != 'equal': print(f'  {tag}: script "{" ".join(a[i1:i2])}" / heard "{" ".join(b[j1:j2])}"')
print('Done')
