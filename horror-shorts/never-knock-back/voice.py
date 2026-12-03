"""One ElevenLabs take of the whole script (all lines, one request, line breaks between them).
Saves assets/vo/take.mp3 and take.json (character alignment). Never re-spends credits for the same text."""
from pathlib import Path
import base64, hashlib, json, os, sys
import requests

P = Path(__file__).resolve().parent
S = json.loads((P / 'script.json').read_text(encoding='utf-8'))
KEY = os.environ['ELEVENLABS_API_KEY'].strip().strip('"').strip("'")
text = '\n'.join(l['text'] for l in S['lines'])
digest = hashlib.sha256((text + S['voice']['model_id'] + S['voice']['voice_id']).encode()).hexdigest()
out, meta = P / 'assets/vo/take.mp3', P / 'assets/vo/take.json'
if out.exists() and meta.exists() and json.loads(meta.read_text()).get('sha256') == digest and '--force' not in sys.argv:
    sys.exit('cached take, nothing spent')

payload = {'text': text, 'model_id': S['voice']['model_id'], 'seed': 77}
r = requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{S["voice"]["voice_id"]}/with-timestamps',
                  params={'output_format': 'mp3_44100_128'},
                  headers={'xi-api-key': KEY, 'Content-Type': 'application/json'}, json=payload, timeout=300)
if r.status_code != 200:
    sys.exit(f'ElevenLabs error {r.status_code}: {r.text[:400]}')
d = r.json()
out.write_bytes(base64.b64decode(d.pop('audio_base64')))
d.update(sha256=digest, text=text, model_id=S['voice']['model_id'], voice_id=S['voice']['voice_id'],
         request_id=r.headers.get('request-id'), chars_billed=r.headers.get('character-cost'))
meta.write_text(json.dumps(d), encoding='utf-8')
print('saved', out, 'billed chars:', d['chars_billed'])
