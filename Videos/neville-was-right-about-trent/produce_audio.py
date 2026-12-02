"""Generate and align ElevenLabs narration for the documentary."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess

import requests

P = Path(__file__).resolve().parent
SECRET = Path(r'C:\Users\Wendy\Documents\Football Channel\work\secrets\.env.local')
FF = r'C:\Users\Wendy\AppData\Roaming\Python\Python312\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe'
if os.name != 'nt':
    FF = 'ffmpeg'


def speech(scene, options, key):
    name = scene['name']
    out = options.output_dir / f'{name}.wav'
    meta = out.with_suffix('.json')
    payload = {
        'text': scene['text'],
        'model_id': options.model,
        'voice_settings': {
            'stability': options.stability,
            'similarity_boost': 0.82,
            'style': options.style,
            'use_speaker_boost': True,
        },
        'seed': options.seed if options.seed is not None else scene.get('seed', 77),
    }
    generation = {'voice_id': options.voice_id, 'payload': payload}
    digest = hashlib.sha256(json.dumps(generation, sort_keys=True).encode()).hexdigest()
    if out.exists() and meta.exists():
        saved = json.loads(meta.read_text(encoding='utf-8'))
        if saved.get('generation_sha256') == digest:
            return f'cached {name}'
    response = requests.post(
        f'https://api.elevenlabs.io/v1/text-to-speech/{options.voice_id}/with-timestamps',
        params={'output_format': 'mp3_44100_128'},
        headers={'xi-api-key': key},
        json=payload,
        timeout=180,
    )
    if response.status_code != 200:
        raise RuntimeError(f'{name}: {response.status_code} {response.text[:200]}')
    data = response.json()
    mp3 = out.with_suffix('.mp3')
    mp3.write_bytes(base64.b64decode(data.pop('audio_base64')))
    subprocess.run(
        [FF, '-y', '-i', str(mp3), '-af', 'highpass=f=70,loudnorm=I=-16:TP=-1.5:LRA=7',
         '-ar', '44100', '-ac', '2', str(out)],
        check=True, capture_output=True,
    )
    data.update(generation_sha256=digest, generation=generation)
    meta.write_text(json.dumps(data), encoding='utf-8')
    return f'generated {name}'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--voice-id', default=os.getenv('ELEVENLABS_VOICE_ID'))
    parser.add_argument('--model', default='eleven_multilingual_v2')
    parser.add_argument('--stability', type=float, default=0.42)
    parser.add_argument('--style', type=float, default=0.10)
    parser.add_argument('--seed', type=int)
    parser.add_argument('--output-dir', type=Path, default=P / 'assets' / 'vo')
    parser.add_argument('scenes', nargs='*')
    options = parser.parse_args()
    if not options.voice_id:
        parser.error('--voice-id or ELEVENLABS_VOICE_ID is required')
    local_env = {}
    if SECRET.exists():
        local_env = dict(
            line.strip().split('=', 1) for line in SECRET.read_text().splitlines()
            if '=' in line and not line.lstrip().startswith('#')
        )
    key = os.environ.get('ELEVENLABS_API_KEY') or local_env.get('ELEVENLABS_API_KEY')
    if not key:
        parser.error('ELEVENLABS_API_KEY is required')
    key = key.strip().strip('"').strip("'")
    sections = [scene for scene in json.loads((P / 'script.json').read_text(encoding='utf-8'))
                if scene['type'] == 'vo']
    unknown = set(options.scenes) - {scene['name'] for scene in sections}
    if unknown:
        parser.error(f'unknown narration scenes: {", ".join(sorted(unknown))}')
    options.output_dir.mkdir(parents=True, exist_ok=True)
    for scene in sections:
        if not options.scenes or scene['name'] in options.scenes:
            print(speech(scene, options, key), flush=True)


if __name__ == '__main__':
    main()
