"""Edit the raw take: re-time pauses, speed up the narrator, split off and process the monster line.
in : assets/vo/take.mp3 + take.json (ElevenLabs character alignment)
out: assets/vo/narration.wav, monster.wav, vo.wav (full timeline), _tmp/vo_edit.json (edit map)
usage: python process_vo.py [speed]   (default 1.15)"""
from pathlib import Path
import json, subprocess, sys
import numpy as np

P = Path(__file__).resolve().parent
SR = 44100
SPEED = float(sys.argv[1]) if len(sys.argv) > 1 else 1.15
S = json.loads((P / 'script.json').read_text(encoding='utf-8'))
T = json.loads((P / 'assets/vo/take.json').read_text(encoding='utf-8'))

SIL_DB, MIN_SIL, MIN_BLIP, KEEP = -44.0, 0.06, 0.06, 0.035
INSIDE, AFTER_BLACKOUT = 0.11, 0.95
# between lines: 0.06 s + 0.13-0.30 s; the longest (0.30) goes right before the twist
EXTRA = {n: 0.13 for n in [l['name'] for l in S['lines']]}
EXTRA.update({'L01': 0.20, 'L04': 0.18, 'L08': 0.13, 'L09': 0.22, 'L12': 0.20, 'L13': 0.30, 'L15': 0.20, 'L16': 0.16})


def ff(*a):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', *a], check=True)


def load(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.float32).copy()


def save(x, path):
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '1', '-i', '-',
                    '-c:a', 'pcm_s24le', str(path)], input=x.astype(np.float32).tobytes(), check=True)


x = load(P / 'assets/vo/take.mp3')

# --- line spans from the alignment -------------------------------------------------------------
st, en = T['alignment']['character_start_times_seconds'], T['alignment']['character_end_times_seconds']
spans, i = [], 0
for l in S['lines']:
    j = i + len(l['text'])
    last = max(k for k in range(i, j) if T['text'][k].isalnum())  # punctuation timings stretch over the pause
    spans.append((l['name'], st[i], en[last]))
    i = j + 1

# --- silence runs: every 2 ms frame whose peak is under -44 dBFS --------------------------------
hop = int(SR * 0.002)
n = len(x) // hop
peak = np.abs(x[:n * hop]).reshape(n, hop).max(1)
quiet = 20 * np.log10(peak + 1e-9) < SIL_DB
runs, k = [], 0
while k < n:
    if quiet[k]:
        s = k
        while k < n and quiet[k]: k += 1
        runs.append([s * hop / SR, k * hop / SR])
    else:
        k += 1
merged = []  # merge runs separated by blips shorter than 0.06 s
for r in runs:
    if merged and r[0] - merged[-1][1] < MIN_BLIP: merged[-1][1] = r[1]
    else: merged.append(r)
sil = [r for r in merged if r[1] - r[0] >= MIN_SIL]


def classify(a, b):
    """what this silence sits in: ('lead'|'tail'|'between', line before)|('inside', line)"""
    if a <= 0.001: return 'lead', None
    if b >= len(x) / SR - 0.001: return 'tail', spans[-1][0]
    for (n1, s1, e1), (n2, s2, e2) in zip(spans, spans[1:]):  # overlaps the gap between two lines
        if a < s2 + 0.05 and b > e1 - 0.05 and (a + b) / 2 > e1 - 0.1: return 'between', n1
    return 'inside', next((nm for nm, s1, e1 in spans if s1 <= (a + b) / 2 <= e1), spans[-1][0])


# --- split the monster line off at the last silence before it ------------------------------------
mon_start = spans[-1][1]
cut = max((r for r in sil if r[1] <= mon_start + 0.15), key=lambda r: r[0])
narr_end, mon_begin = cut[0] + KEEP, cut[1] - KEEP
mon = x[int(mon_begin * SR):]
narr = x[:int(narr_end * SR)]

# --- rebuild the narration with new pauses ---------------------------------------------------------
pieces, edits, pos = [], [], 0.0
runs_n = [(a, b, *classify(a, b)) for a, b in sil if b <= narr_end - 0.01]
longest = {}  # the pause between two lines is the longest silence in that gap; the rest stay as they are
for a, b, kind, line in runs_n:
    if kind == 'between' and b - a > longest.get(line, (0, 0))[1] - longest.get(line, (0, 0))[0]:
        longest[line] = (a, b)
for a, b, kind, line in runs_n:
    keep_a, keep_b = (a + KEEP, b - KEEP)
    if kind == 'lead':
        pieces.append(np.zeros(0)); pos = b - KEEP; continue
    if kind == 'between' and longest[line] == (a, b):
        total = AFTER_BLACKOUT if line == S['blackout_line'] else 0.06 + EXTRA[line]
    elif kind == 'between':
        continue  # a short run beside the real gap (a consonant closure): leave it untouched
    else:
        total = min(INSIDE, b - a)  # inside a line: shorten to 0.11 s, never stretch a short closure
    gap = max(total - 2 * KEEP, 0.0)
    pieces.append(narr[int(pos * SR):int(keep_a * SR)])
    pieces.append(np.zeros(int(gap * SR)))
    edits.append(dict(kind=kind, after=line, src=[round(a, 3), round(b, 3)], new_pause=round(total, 3)))
    pos = keep_b
pieces.append(narr[int(pos * SR):])
narr2 = np.concatenate(pieces)

tmp = P / '_tmp'; tmp.mkdir(exist_ok=True)
save(narr2, tmp / 'narr_paused.wav')
# speed up without touching pitch or formants
ff('-i', str(tmp / 'narr_paused.wav'), '-af', f'atempo={SPEED}', '-c:a', 'pcm_s24le', str(P / 'assets/vo/narration.wav'))

# --- monster: 5 semitones down, net speed 0.92x, short room echo, lowpass 6.5 kHz -------------------
save(mon, tmp / 'monster_raw.wav')
r = 2 ** (-5 / 12)
ff('-i', str(tmp / 'monster_raw.wav'), '-af',
   f'asetrate={SR * r:.2f},aresample={SR},atempo={0.92 / r:.4f},'
   f'aecho=0.8:0.6:55|110:0.35|0.2,lowpass=f=6500,apad=pad_dur=0.25,silenceremove=stop_periods=1:stop_duration=0.3:stop_threshold=-60dB',
   '-c:a', 'pcm_s24le', str(P / 'assets/vo/monster.wav'))

n_dur = len(load(P / 'assets/vo/narration.wav')) / SR
m = load(P / 'assets/vo/monster.wav')
mon_at = n_dur + 0.22
full = np.zeros(int((mon_at + len(m) / SR) * SR) + 1)
nar = load(P / 'assets/vo/narration.wav'); full[:len(nar)] += nar
full[int(mon_at * SR):int(mon_at * SR) + len(m)] += m
save(full, P / 'assets/vo/vo.wav')

info = dict(speed=SPEED, narration_s=round(n_dur, 3), monster_at=round(mon_at, 3), monster_s=round(len(m) / SR, 3),
            vo_s=round(len(full) / SR, 3), edits=edits)
(tmp / 'vo_edit.json').write_text(json.dumps(info, indent=1))
print(json.dumps({k: v for k, v in info.items() if k != 'edits'}))
print('pauses:', sum(e['kind'] == 'between' for e in edits), 'between,', sum(e['kind'] == 'inside' for e in edits), 'inside')
