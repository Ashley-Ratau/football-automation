"""Word timings for the finished voice track: faster-whisper large-v3-turbo (int8, CPU), matched to the
script with difflib by content; words Whisper missed are interpolated. Writes assets/vo/words.json."""
from pathlib import Path
import difflib, json, re, subprocess

import numpy as np

from faster_whisper import WhisperModel

P = Path(__file__).resolve().parent
S = json.loads((P / 'script.json').read_text(encoding='utf-8'))
norm = lambda w: re.sub(r"[^a-z0-9']", '', w.lower().replace('’', "'"))

model = WhisperModel('large-v3-turbo', device='cpu', compute_type='int8')
# decode with ffmpeg ourselves: faster-whisper's PyAV loader breaks on newer PyAV releases
pcm = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(P / 'assets/vo/vo.wav'), '-f', 'f32le', '-ac', '1', '-ar', '16000', '-'],
                     check=True, capture_output=True).stdout
segs, _ = model.transcribe(np.frombuffer(pcm, np.float32), language='en', word_timestamps=True, beam_size=5,
                           vad_filter=False, condition_on_previous_text=False)
heard = [dict(w=w.word.strip(), s=w.start, e=w.end, p=w.probability) for seg in segs for w in seg.words]
print('Whisper heard:', ' '.join(h['w'] for h in heard), flush=True)

script = [dict(w=w, line=l['name'], speaker=l['speaker']) for l in S['lines'] for w in l['text'].split()]
a, b = [norm(x['w']) for x in script], [norm(h['w']) for h in heard]
sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag == 'equal' or (tag == 'replace' and i2 - i1 == j2 - j1):  # same count: map one to one (mishearings)
        for i, j in zip(range(i1, i2), range(j1, j2)):
            script[i].update(s=heard[j]['s'], e=heard[j]['e'], heard=heard[j]['w'])
    elif tag == 'replace':  # different count: spread the script words over the heard span
        s0, e0 = heard[j1]['s'], heard[j2 - 1]['e']
        for k, i in enumerate(range(i1, i2)):
            script[i].update(s=s0 + (e0 - s0) * k / (i2 - i1), e=s0 + (e0 - s0) * (k + 1) / (i2 - i1),
                             heard=' '.join(h['w'] for h in heard[j1:j2]), interpolated=True)

missing = [i for i, x in enumerate(script) if 's' not in x]
for i in missing:  # interpolate between the nearest timed neighbours
    p = next(k for k in range(i - 1, -1, -1) if 's' in script[k]) if any('s' in script[k] for k in range(i)) else None
    n = next((k for k in range(i + 1, len(script)) if 's' in script[k]), None)
    t0 = script[p]['e'] if p is not None else 0.0
    t1 = script[n]['s'] if n is not None else t0 + 0.4
    script[i].update(s=t0, e=t1, interpolated=True)

words = [dict(w=x['w'], line=x['line'], speaker=x['speaker'], s=round(x['s'], 3), e=round(x['e'], 3),
              **({'heard': x['heard']} if x.get('heard') and norm(x['heard']) != norm(x['w']) else {}),
              **({'interpolated': True} if x.get('interpolated') else {})) for x in script]
(P / 'assets/vo/words.json').write_text(json.dumps(words, indent=1), encoding='utf-8')
off = [w for w in words if 'heard' in w or w.get('interpolated')]
print(f'{len(words)} words, {len(words) - len(off)} matched exactly, {len(off)} misheard or interpolated:')
for w in off: print('  ', w)
print('Done')
