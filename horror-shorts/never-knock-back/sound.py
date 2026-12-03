"""Never Knock Back: synthesised SFX, drone and music bed (all original, generated here), mixed with the VO.
Levels follow the brief: voice median -15 dB, music -29 dB RMS ducked 7 dB under words, drone -40 dB,
SFX levels measured on their loudest 0.3 s (3 dB under the listed level) with that 0.3 s placed on the word.
Mix to -13 LUFS, tanh soft clip at 0.75. Writes _tmp/mix.wav (48 kHz stereo)."""
from pathlib import Path
import json, subprocess
import numpy as np
from scipy import signal
import pyloudnorm as pyln

P = Path(__file__).resolve().parent
SR = 48000
END = 39.0
N = int(END * SR)
W = json.loads((P / 'assets/vo/words.json').read_text())
rng = np.random.default_rng(11)


def wt(text, line):
    return next(w for w in W if w['w'].strip('.,!?…').lower() == text.lower() and w['line'] == line)


T_OUT = wt('out', 'L10')['s'] + 0.06
T_BACK = wt('back', 'L11')['s'] + 0.06
T_FLASH = wt('When', 'L11')['s'] + 0.08
T_MID = wt('midnight', 'L04')['s']
T_SHUT = wt('shut', 'L02')['s']
T_OPEN = wt('open', 'L13')['s']
T_TWO = wt('two', 'L18')['s']
T_MON = wt('I', 'L18')['s']
T_LAST_END = W[-1]['e']


# ---------------------------------------------------------------- dsp helpers
def tt(d): return np.arange(int(d * SR)) / SR
def db(x): return 10 ** (x / 20)
def noise(d): return rng.standard_normal(int(d * SR))
def lp(x, f, o=4): return signal.sosfilt(signal.butter(o, f, 'low', fs=SR, output='sos'), x)
def hp(x, f, o=2): return signal.sosfilt(signal.butter(o, f, 'high', fs=SR, output='sos'), x)
def bp(x, lo, hi, o=2): return signal.sosfilt(signal.butter(o, [lo, hi], 'band', fs=SR, output='sos'), x)
def env(d, a, tau): t = tt(d); return np.minimum(t / max(a, 1e-4), 1) * np.exp(-t / tau)
def sweep(f0, f1, d, curve=3.0):
    t = tt(d); f = f1 + (f0 - f1) * np.exp(-curve * t / d); return np.sin(2 * np.pi * np.cumsum(f) / SR)


def reverb(x, rt=1.8, mix=0.3, tone=5000):
    ir_t = tt(rt); ir = lp(noise(rt), tone) * np.exp(-6.9 * ir_t / rt); ir /= np.sqrt(np.sum(ir ** 2))
    wet = signal.fftconvolve(x, ir)[:len(x) + int(rt * SR)]
    out = np.zeros(len(wet)); out[:len(x)] += x * (1 - mix)
    return out + wet * mix


def loud03(x):
    """RMS dB and start index of the loudest 0.3 s"""
    w = int(0.3 * SR)
    if len(x) <= w: return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12), 0
    c = np.cumsum(np.concatenate([[0], x ** 2]))
    e = (c[w:] - c[:-w]) / w; i = int(np.argmax(e))
    return 10 * np.log10(e[i] + 1e-20), i


# ---------------------------------------------------------------- sound design
def deep_impact():
    d = 3.0
    body = sweep(70, 30, d, 4) * env(d, 0.004, 0.9)
    crack = lp(noise(d), 900) * env(d, 0.002, 0.08)
    x = np.tanh(1.6 * (body + 0.5 * crack))
    return reverb(x, 2.5, 0.35, 2500)


def boom_big():
    d = 2.6
    x = np.tanh(2.2 * (sweep(58, 26, d, 3) * env(d, 0.003, 1.1) + 0.7 * lp(noise(d), 1400) * env(d, 0.001, 0.12)))
    return reverb(x, 2.2, 0.3, 2000)


def riser(d=2.2):
    t = tt(d); k = (t / d) ** 2.2
    nz = noise(d); out = np.zeros_like(t)
    for i, (lo, hi) in enumerate([(300, 900), (900, 2600), (2600, 7000)]):
        out += bp(nz, lo, hi) * np.clip((t / d) * 3 - i, 0, 1)
    tone = np.sin(2 * np.pi * np.cumsum(110 + 330 * k) / SR) * 0.4
    return (out * 0.6 + tone) * k


def braam():
    d = 3.2; t = tt(d); x = np.zeros_like(t)
    for f, a in ((55, 1.0), (55.4, 0.8), (82.4, 0.6), (110.3, 0.5), (65.4, 0.45)):
        x += a * signal.sawtooth(2 * np.pi * f * t)
    cut = 180 + 2200 * np.exp(-t / 0.5) * np.minimum(t / 0.06, 1)
    y = np.zeros_like(x); zi = None
    for i in range(0, len(x), 512):  # time-varying lowpass
        sos = signal.butter(2, min(cut[i], SR / 2 - 100), 'low', fs=SR, output='sos')
        if zi is None: zi = signal.sosfilt_zi(sos) * 0
        y[i:i + 512], zi = signal.sosfilt(sos, x[i:i + 512], zi=zi)
    y = np.tanh(1.5 * y) * env(d, 0.03, 1.4)
    return reverb(y, 2.8, 0.35, 3000)


def sting():
    d = 2.2; t = tt(d); x = np.zeros_like(t)
    for f in (880, 932.3, 1244.5, 1318.5, 1864.7):
        vib = 1 + 0.006 * np.sin(2 * np.pi * 6.3 * t + f)
        x += signal.sawtooth(2 * np.pi * np.cumsum(f * vib) / SR, 0.5)
    x = bp(x, 500, 6000) * env(d, 0.008, 0.55)
    return reverb(x, 2.5, 0.45)


def trailer_hit():
    d = 3.0; t = tt(d)
    metal = sum(np.sin(2 * np.pi * f * t) * np.exp(-t / (0.9 / (i + 1))) for i, f in enumerate((173, 311, 467, 733, 1049, 1601)))
    x = np.tanh(2.0 * (sweep(62, 27, d, 3) * env(d, 0.002, 1.2) + 0.5 * lp(noise(d), 2500) * env(d, 0.001, 0.15) + 0.25 * metal))
    return reverb(x, 3.0, 0.4, 3000)


def knock(heavy=True):
    d = 0.5; t = tt(d)
    modes = (95, 180, 410, 760) if heavy else (210, 430, 880, 1500)
    x = sum(np.sin(2 * np.pi * f * t) * np.exp(-t / (0.09 if heavy else 0.05) * (1 + i * 0.6)) for i, f in enumerate(modes))
    x += (0.6 if heavy else 0.4) * bp(noise(d), 300, 3000) * np.exp(-t / 0.012)
    return reverb(np.tanh(1.4 * x), 0.7, 0.2)


def door_slam():
    d = 0.9; t = tt(d)
    x = sweep(110, 50, d, 6) * np.exp(-t / 0.12) + 0.7 * lp(noise(d), 2500) * np.exp(-t / 0.05)
    rattle = bp(noise(d), 1500, 5000) * np.exp(-t / 0.2) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 23 * t))) * 0.25
    return reverb(np.tanh(1.8 * x) + rattle, 1.2, 0.25)


def bolt():
    d = 0.35; t = tt(d)
    scrape = bp(noise(d), 1800, 5200) * np.clip(t / 0.2, 0, 1) * (t < 0.22)
    click = bp(noise(d), 2000, 8000) * np.exp(-np.maximum(t - 0.22, 0) / 0.01) * (t >= 0.22)
    return scrape * 0.4 + click


def sub_step():
    d = 0.8; return np.tanh(1.5 * sweep(80, 32, d, 5) * env(d, 0.004, 0.22)) + 0.2 * lp(noise(d), 500) * env(d, 0.002, 0.03)


def bell_toll(f0=196):
    d = 5.0; t = tt(d)
    x = sum(a * np.sin(2 * np.pi * f0 * r * t) * np.exp(-t / (3.2 / (1 + i * 0.5))) for i, (r, a) in
            enumerate(((0.5, 0.6), (1.0, 1.0), (1.19, 0.7), (1.5, 0.5), (2.0, 0.45), (2.52, 0.3), (3.01, 0.2))))
    x *= np.minimum(t / 0.004, 1)
    return reverb(x, 3.0, 0.35)


def tick():
    d = 0.08; t = tt(d); return bp(noise(d), 2500, 9000) * np.exp(-t / 0.006)


def click():
    d = 0.12; t = tt(d); return bp(noise(d), 1200, 7000) * np.exp(-t / 0.008) + 0.5 * np.sin(2 * np.pi * 2400 * t) * np.exp(-t / 0.01)


def creak(d=1.35):
    t = tt(d)
    f = 260 + 140 * np.sin(2 * np.pi * 0.7 * t) + 60 * lp(noise(d), 8) * 20
    pulses = signal.sawtooth(2 * np.pi * np.cumsum(f) / SR) * (0.6 + 0.4 * np.abs(lp(noise(d), 30)) * 6)
    x = bp(pulses, 300, 3500) * np.sin(np.pi * np.clip(t / d, 0, 1)) ** 0.7
    return reverb(x, 1.0, 0.25)


def buzz(d=0.9):
    t = tt(d); x = signal.square(2 * np.pi * 100 * t) * 0.3 + bp(noise(d), 2000, 6000) * 0.2
    return bp(x, 100, 6000) * np.exp(-t / 0.4)


def scrape(d=1.3):
    t = tt(d); return bp(noise(d), 600, 2400) * np.sin(np.pi * t / d) * (0.6 + 0.4 * np.sin(2 * np.pi * 9 * t))


def whoosh(d=0.35):
    t = tt(d); return bp(noise(d), 400, 2500) * np.sin(np.pi * t / d) ** 2


# ---------------------------------------------------------------- music bed (D minor) and drone
def piano(f, d=2.6, vel=1.0):
    t = tt(d); x = sum((1 / k ** 1.4) * np.sin(2 * np.pi * f * k * (1 + 0.0004 * k * k) * t) * np.exp(-t * (1.3 + 0.9 * k)) for k in range(1, 9))
    return vel * x * np.minimum(t / 0.004, 1)


def pad(freqs, d, att=1.2, cutoff=900):
    t = tt(d); x = sum(signal.sawtooth(2 * np.pi * f * (1 + dt) * t) for f in freqs for dt in (-0.004, 0.0, 0.0045))
    x = lp(x, cutoff) * np.minimum(t / att, 1) * np.minimum((d - t) / 0.6, 1)
    return x * (1 + 0.25 * np.sin(2 * np.pi * 5.2 * t))  # tremolo


def nt(n): return 440 * 2 ** ((n - 69) / 12)


def music():
    m = np.zeros(N + SR * 4)
    beat = 60 / 92

    def put(sig, t0, gain=1.0):
        i = int(t0 * SR); j = min(len(m), i + len(sig)); m[i:j] += sig[:j - i] * gain

    # A: sparse low piano, a high glint now and then
    seq = [50, 45, 53, 52, 50, 45, 46, 45]  # D3 A2 F3 E3 D3 A2 Bb2 A2
    k = 0; t = 0.15
    while t < 16.3:
        put(piano(nt(seq[k % len(seq)])), t, 0.9); put(piano(nt(seq[k % len(seq)] - 12), 3.0), t, 0.5)
        if k % 4 == 3: put(piano(nt(seq[k % len(seq)] + 24), 2.0), t + beat, 0.18)
        t += 2 * beat; k += 1
    # step-up from "She raised her little fist": eighth-note pulse + rising tremolo cluster, lands on "knocked"
    T_UP = wt('She', 'L08')['s']
    put(pad([nt(38), nt(50), nt(53), nt(56)], T_OUT - T_UP + 0.3, att=1.4, cutoff=1400), T_UP, 0.35)
    t = T_UP
    while t < T_OUT:
        pl = signal.sawtooth(2 * np.pi * nt(38) * tt(0.2)) * np.exp(-tt(0.2) / 0.06)
        put(lp(pl, 700), t, 0.9); t += beat / 2
    hit_t = wt('knocked', 'L09')['s']
    put(piano(nt(38), 3.0, 1.4) + piano(nt(50), 3.0, 1.0) + piano(nt(53), 3.0, 0.8), hit_t, 1.0)
    # B: after the lights come back, a low dissonant string pad that thickens toward the end
    put(pad([nt(38), nt(45), nt(51)], 35.4 - T_BACK, att=2.5, cutoff=700), T_BACK, 0.35)
    put(pad([nt(50), nt(51), nt(57)], 35.4 - 29.2, att=3.0, cutoff=1600), 29.2, 0.25)
    t = 27.3
    while t < 35.0:
        put(piano(nt(38), 2.0, 0.9), t, 0.7); t += 2 * beat
    m = reverb(m, 2.6, 0.3)[:N]
    # cut dead on the blackout word, come back quiet with the lights, fade 0.5 s before the monster
    g = np.ones(N); ti = np.arange(N) / SR
    g[(ti >= T_OUT)] = 0.0
    g[ti >= T_BACK] = np.clip((ti[ti >= T_BACK] - T_BACK) / 1.5, 0, 1) * 0.7
    fade0 = T_MON - 1.0
    g[ti >= fade0] *= np.clip(1 - (ti[ti >= fade0] - fade0) / 0.5, 0, 1)
    return m * g


def drone():
    t = np.arange(N) / SR
    x = (np.sin(2 * np.pi * 36.7 * t) + 0.7 * np.sin(2 * np.pi * 55.2 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.11 * t))
         + 0.5 * np.sin(2 * np.pi * 73.6 * t + np.sin(2 * np.pi * 0.07 * t)))
    x += 0.8 * lp(noise(END), 160)
    g = np.ones(N); g[t >= T_OUT] = 0; g[t >= T_BACK] = np.clip((t[t >= T_BACK] - T_BACK) / 2.0, 0, 1) * 0.7
    return x * g


# ---------------------------------------------------------------- assemble
def load_vo():
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(P / 'assets/vo/vo.wav'), '-f', 'f32le', '-ac', '1', '-ar', str(SR), '-'],
                         check=True, capture_output=True).stdout
    v = np.frombuffer(raw, np.float32).astype(np.float64)
    out = np.zeros(N); out[:min(N, len(v))] = v[:N]
    return out


def rms_db(x): return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


vo = load_vo()
fr = vo[:len(vo) // 2400 * 2400].reshape(-1, 2400)
fdb = 20 * np.log10(np.sqrt(np.mean(fr ** 2, 1)) + 1e-12)
vo *= db(-15 - np.median(fdb[fdb > np.max(fdb) - 30]))           # speech median at -15 dB
vo[int((T_MON - 0.08) * SR):] *= db(4.0)                          # the monster's line sits on top of the mix

sfx = np.zeros(N + SR * 6)
LOG = []


def place(sig, t_word, level, name, align='peak', trim_after=None):
    """level is the brief's level; everything sits 3 dB under it. align='peak': loudest 0.3 s starts on t_word"""
    l, i = loud03(sig)
    sig = sig * db(level - 3 - l)
    if trim_after is not None:  # cut after the peak (keeps the blackout silent)
        j = i + int(trim_after * SR); fade = int(0.03 * SR)
        sig = sig[:j + fade].copy(); sig[j:j + fade] *= np.linspace(1, 0, len(sig[j:j + fade]))
    start = t_word - (i / SR if align == 'peak' else 0.0)
    a = int(round(start * SR))
    if a < 0: sig, a = sig[-a:], 0
    sfx[a:a + len(sig)] += sig[:len(sfx) - a]
    LOG.append((round(t_word, 2), name, level))


place(deep_impact(), 0.02, -15, 'open: deep impact')
for i in range(3):
    ts = T_SHUT - 0.03 - (2 - i) * 0.42
    place(door_slam(), ts, -19, f'door slam {i}')
    place(bolt(), ts + 0.12, -20, f'bolt {i}')
for k in range(4): place(tick(), T_MID - 0.5 * (3 - k) - 0.25, -26, 'clock tick', align='start')
place(bell_toll(), T_MID, -16, 'midnight bell (big hit)')
for st in (10.23, 10.68, 11.14, 11.48): place(sub_step(), st, -17, 'monster step')
for kt in (11.98, 12.72): place(knock(True), kt, -17, 'heavy knock')
place(riser(1.3), wt('She', 'L08')['s'] + 0.1, -24, 'fist up: soft riser')
for kt in (18.28, 18.66): place(knock(False), kt, -20, 'small knock back')
place(deep_impact(), wt('knocked', 'L09')['s'], -16, 'step-up lands')
place(riser(2.2), wt('went', 'L10')['s'], -21, 'riser to the blackout')
place(deep_impact(), wt('went', 'L10')['s'], -15, 'boom on the word before')
place(boom_big(), T_OUT, -11, 'BLACKOUT boom', trim_after=0.45)
place(click(), T_FLASH, -20, 'flashlight click', align='start')
place(buzz(), T_BACK, -24, 'lights buzz back', align='start')
place(braam(), T_BACK, -15, 'lights back: braam')
place(sting(), wt('cap', 'L12')['s'], -19, 'cap sting')
place(creak(), T_OPEN, -18, 'door creak (peaks on open)')
place(deep_impact(), wt('It', 'L14')['s'], -15, 'twist impact')
place(scrape(), wt('one', 'L15')['s'] + 0.1, -22, 'claw scrape')
place(riser(2.4), 35.5, -21, 'riser: it bends down')
place(trailer_hit(), T_LAST_END + 0.12, -11, 'TRAILER HIT')
place(sting(), T_LAST_END + 0.12, -19, 'final sting')
sfx = sfx[:N]
# keep the blackout truly silent (nothing but the VO) until the flashlight
ti = np.arange(N) / SR
quiet = (ti > T_OUT + 0.5) & (ti < T_FLASH - 0.02)
sfx[quiet] *= 0.0

mus = music(); mus_active = mus[np.abs(mus) > 1e-4]
mus *= db(-29 - rms_db(mus[(ti < T_OUT) & (ti > 1)]))
# duck 7 dB under every word: fast attack, 0.25 s release
gate = np.zeros(N)
for w in W: gate[int(w['s'] * SR):int(w['e'] * SR)] = 1.0
envd = np.zeros(N); a_c, r_c = np.exp(-1 / (0.01 * SR)), np.exp(-1 / (0.25 * SR)); e = 0.0
for i in range(0, N, 48):  # 1 ms steps
    g = gate[i]; c = a_c ** 48 if g > e else r_c ** 48; e = g + (e - g) * c; envd[i:i + 48] = e
mus *= db(-7 * envd)
dr = drone(); dr *= db(-40 - rms_db(dr[ti < T_OUT]))

L = vo + sfx + 0.92 * mus + dr
Rr = vo + sfx + 0.92 * np.roll(mus, 9) + np.roll(dr, 17)  # a little width on the bed
mix = np.stack([L, Rr], 1)
meter = pyln.Meter(SR)
lufs = meter.integrated_loudness(mix)
mix *= db(-13 - lufs)
mix = 0.75 * np.tanh(mix / 0.75)
print(f'pre-clip LUFS {lufs:.1f} -> after gain/clip {meter.integrated_loudness(mix):.1f}, peak {20 * np.log10(np.max(np.abs(mix))):.1f} dBFS')
out = P / '_tmp/mix.wav'
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-', '-c:a', 'pcm_s24le', str(out)],
               input=mix.astype(np.float32).tobytes(), check=True)
(P / '_tmp/sfx_log.json').write_text(json.dumps(LOG, indent=0))
for l in LOG: print('  ', l)
print('Done', out)
