"""Frame-accurate documentary edit with word-aligned captions and an audio mix."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import wave

import numpy as np

import edit_graphics as graphics

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
CACHE = ROOT / "_tmp" / "cut"
CACHE.mkdir(parents=True, exist_ok=True)
FPS, SR = 25, 44100
PACE = 0.96
PAD = 0.25
TITLE = "Gary Neville Was Right About Trent"
CAPTION_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Anton,56,&H00FFFFFF,&H00FFFFFF,&H00121317,&H64121317,0,0,0,0,100,100,2,0,1,4,2,2,90,90,99,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


@dataclass
class Shot:
    at: float
    scene: str
    source: str
    start: float
    graphic: str = ""
    grade: str = ""
    end: float = 0.0

    @property
    def path(self):
        if self.source.startswith("@"):
            return ASSETS / "broll" / (self.source[1:] + ".jpg")
        return ASSETS / "clips" / (self.source + ".mp4")


def run(args):
    result = subprocess.run(args, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-3500:])
    return result.stdout


def ff(*args):
    run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)])


def json_file(path):
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(None)
def duration(path):
    return float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                      "-of", "default=nw=1:nk=1", str(path)]))


def snapped(t):
    return round(t * FPS) / FPS


def vo_alignment(meta, start):
    alignment = meta["alignment"]
    char_times = alignment["character_start_times_seconds"]
    end_times = alignment["character_end_times_seconds"]
    transcript = "".join(alignment["characters"])
    words, offset = [], 0
    for word in transcript.split():
        index = transcript.index(word, offset)
        offset = index + len(word)
        words.append((start + char_times[index] / PACE, start + end_times[offset - 1] / PACE, word))
    return transcript, char_times, words


def caption_chunks(words):
    groups, phrase = [], []
    for index, (a, b, word) in enumerate(words):
        phrase.append((a, b, word))
        following = words[index + 1][0] if index + 1 < len(words) else float("inf")
        if len(phrase) == 5 or word[-1:] in ".!?:" or following - b > 0.32:
            groups.append((phrase[0][0], min(following, max(phrase[0][0] + 0.45, b + 0.17)),
                           " ".join(p[2] for p in phrase)))
            phrase = []
    return groups


def timeline():
    script = json_file(ROOT / "script.json")
    plan = json_file(ROOT / "visual_plan.json")
    quotes = json_file(ROOT / "soundbites.json")
    shots, captions, stems, events = [], [], [], {}
    now = 0.0
    for scene in script:
        name = scene["name"]
        events[name] = now
        if scene["type"] == "vo":
            path = ASSETS / "vo" / (name + ".wav")
            text, char_times, words = vo_alignment(json_file(path.with_suffix(".json")), now)
            captions.extend(caption_chunks(words))
            offset = 0
            for term, source, start, graphic, grade in plan[name]:
                at = now
                if term:
                    index = text.index(term, offset)
                    offset = index + len(term)
                    at += max(0, char_times[index] / PACE - 0.10)
                shots.append(Shot(snapped(at), name, source, start, graphic, grade))
            length = duration(path) / PACE
            stems.append((name, "vo", now, str(path), 0, length))
        else:
            quote = quotes[name]
            start, end = quote["in"], quote["out"]
            length = end - start
            shots.append(Shot(now, name, scene["clip"], start, "source:" + quote["credit"]))
            for delta, text in quote.get("changes", []):
                shots.append(Shot(snapped(now + delta), name, scene["clip"], start + delta, text))
            captions.extend((now + a, now + b, text) for a, b, text in quote["captions"])
            stems.append((name, "quote", now, str(shots[-1].path), start, length))
        now = snapped(now + length + PAD)
        if name == "hook":
            events["title"] = now
            shots.append(Shot(now, "title", "th6WHv7auUQ", 62, "opening_title", "mono"))
            now = snapped(now + 2.64)
    shots.append(Shot(now, "ending", "th6WHv7auUQ", 46, "end_title", "mono"))
    events["ending"] = now
    end = snapped(now + 4.16)
    for shot, following in zip(shots, shots[1:] + [Shot(end, "end", "", 0)]):
        shot.end = following.at
        if shot.end - shot.at < 0.24:
            raise ValueError(f"Shot under six frames: {shot}")
    return shots, captions, stems, events, end


def timecode(n):
    cs = max(0, round(n * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def ass_rows(captions, start, end):
    rows = []
    for a, b, text in captions:
        if a < end and b > start:
            t1, t2 = timecode(max(a, start) - start), timecode(min(b, end) - start)
            if t1 != t2:
                rows.append(f"Dialogue: 0,{t1},{t2},Cap,,0,0,0,,{text.upper()}\n")
    return "".join(rows)


def render_shot(data):
    index, shot, captions = data
    out = CACHE / f"{index:03d}.mp4"
    caps = ass_rows(captions, shot.at, shot.end)
    frames = round(shot.end * FPS) - round(shot.at * FPS)
    signature = repr((shot, shot.path.stat().st_mtime_ns, caps, Path(__file__).stat().st_mtime_ns,
                      Path(graphics.__file__).stat().st_mtime_ns))
    digest = hashlib.sha256(signature.encode()).hexdigest()
    stamp = out.with_suffix(".sha")
    if out.exists() and stamp.exists() and stamp.read_text() == digest:
        return out
    still = shot.path.suffix == ".jpg"
    args = ["-threads", "1"]
    if not still:
        args.extend(["-ss", shot.start])
    args.extend(["-i", shot.path])
    filters = ["scale=1920:1080:force_original_aspect_ratio=increase", "crop=1920:1080", "setsar=1"]
    if shot.graphic == "neville_name":
        filters.extend(["crop=1680:944:10:64", "scale=1920:1080"])
    if still:
        filters += ["scale=3840:2160", f"zoompan=z='1.013+0.00032*on':x='iw/2-iw/zoom/2':"
                    f"y='ih/2-ih/zoom/2':d={frames}:s=1920x1080:fps={FPS}"]
    else:
        filters.append(f"fps={FPS}")
    if shot.grade == "mono":
        filters.extend(["hue=s=0", "eq=contrast=1.1:brightness=-0.025"])
    elif shot.grade == "dim":
        filters.extend(["eq=contrast=1.04:saturation=0.49:brightness=-0.095", "gblur=sigma=2.4"])
    else:
        filters.append("eq=contrast=1.045:saturation=0.79:brightness=-0.012")
    if not shot.source.startswith("@pitch"):
        filters.append("vignette=angle=PI/7")
    if shot.scene == "ending":
        filters.append("fade=t=out:st=3.3:d=0.84")
    video = ",".join(filters)
    if shot.graphic:
        overlay = out.with_suffix(".png")
        graphics.graphic(shot.graphic, overlay)
        args.extend(["-i", overlay])
        video = f"[0:v]{video}[base];[base][1:v]overlay=0:0"
        if shot.scene == "ending":
            video += ",fade=t=out:st=3.33:d=0.81"
    if caps:
        cap_path = out.with_suffix(".ass")
        cap_path.write_text(CAPTION_HEADER + caps, encoding="utf-8")
        video += f",ass='{cap_path.as_posix()}':fontsdir='{(ASSETS / 'fonts').as_posix()}'"
    ff(*args, "-filter_threads", 1, "-filter_complex_threads", 1,
       "-filter_complex", video + ",format=yuv420p[v]", "-map", "[v]", "-an", "-frames:v", frames,
       "-c:v", "libx264", "-threads", 2, "-preset", "veryfast", "-crf", 20,
       "-maxrate", "8M", "-bufsize", "12M", "-color_primaries", "bt709",
       "-color_trc", "bt709", "-colorspace", "bt709", "-video_track_timescale", 25000, out)
    frame_count = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                       "stream=nb_frames", "-of", "csv=p=0", str(out)]).strip()
    if int(frame_count) != frames:
        raise ValueError(f"Rendered {frame_count!r} frames, expected {frames}: {shot}")
    stamp.write_text(digest)
    if index % 10 == 0:
        print(f"Rendered {index:03d} · {shot.scene}", flush=True)
    return out


def read_wav(path):
    with wave.open(str(path)) as file:
        assert file.getframerate() == SR and file.getnchannels() == 2 and file.getsampwidth() == 2
        return np.frombuffer(file.readframes(file.getnframes()), dtype="<i2").reshape((-1, 2)).astype(np.float32) / 32768


def write_wav(path, audio):
    with wave.open(str(path), "wb") as file:
        file.setparams((2, 2, SR, 0, "NONE", "not compressed"))
        file.writeframes(np.round(np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def audio_file(source, name, filters, start=None, length=None):
    out = CACHE / (name + ".wav")
    args = []
    if start is not None:
        args.extend(["-ss", start])
    args += ["-i", source]
    if length is not None:
        args.extend(["-t", length])
    ff(*args, "-vn", "-af", filters, "-ac", 2, "-ar", SR, out)
    return read_wav(out)


def mix(stems, events, shots, end):
    n = round(end * SR)
    voice = np.zeros((n, 2), dtype=np.float32)
    music = np.zeros_like(voice)
    gain = np.full(n, 0.36, dtype=np.float32)
    for name, kind, t, path, start, length in stems:
        if kind == "quote":
            voice_filter = ("highpass=f=90,loudnorm=I=-15:TP=-2:LRA=6,"
                            f"afade=t=in:d=0.035,afade=t=out:st={length - 0.09}:d=0.085")
            sample = audio_file(path, "quote_" + name, voice_filter, start, length)
            floor = 0.22
        else:
            sample = audio_file(path, "vo_" + name, f"atempo={PACE}")
            floor = 0.35
        a = round(t * SR)
        count = min(len(sample), n - a)
        voice[a:a+count] += sample[:count]
        gain[a:a+count] = np.minimum(floor, gain[a:a+count])
    # Build a smooth music envelope at 100 Hz.
    smooth = np.convolve(gain[::441], np.full(39, 1 / 39), mode="same")
    envelope = np.interp(np.arange(n), np.arange(len(smooth)) * 441, smooth).astype(np.float32)
    tracks = [
        ("Dark Times", 0.0, events["arrival"] + 1.5, 0.67),
        ("Echoes of Time v2", events["title"], events["villarreal"] + 2.0, 0.52),
        ("Dark Times", events["villarreal"], events["fair"] + 2.0, 0.51),
        ("Lasting Hope", events["fair"], end, 0.59),
    ]
    music_assets = {}
    for title, a, b, level in tracks:
        if title not in music_assets:
            music_assets[title] = audio_file(ASSETS / "music" / (title + ".mp3"), "music_" + title,
                                             "highpass=f=42,loudnorm=I=-23:TP=-3:LRA=9")
        count = round(b * SR) - round(a * SR)
        cue = music_assets[title]
        if a == events["villarreal"]:
            cue = np.roll(cue, -27 * SR, axis=0)
        excerpt = np.resize(cue, (count, 2)) * level
        fade_in = min(count, round((1 if a == 0 else 1.8) * SR))
        fade_out = min(count, round((3.6 if b == end else 2.5) * SR))
        excerpt[:fade_in] *= np.linspace(0, 1, fade_in)[:, None]
        excerpt[-fade_out:] *= np.linspace(1, 0, fade_out)[:, None]
        music[round(a * SR):round(b * SR)] += excerpt
    music *= envelope[:, None]
    sfx = np.zeros_like(voice)

    def add_effect(t, length, level, pitch):
        count = round(length * SR)
        time = np.arange(count) / SR
        sound = np.sin(2 * np.pi * (pitch * time - 19 * time * time)) * np.exp(-8 * time)
        sound *= np.minimum(time / 0.024, 1) * level
        first = round(t * SR)
        sfx[first:first + count] += sound[:, None]

    # Lineup and score reveal impacts sit beneath the speaking voice.
    for shot in shots:
        if shot.graphic in ("lineup2", "lineup3", "sub51", "score", "valv"):
            add_effect(shot.at, 0.46, 0.036, 75)
    add_effect(events["title"], 0.9, 0.075, 76)
    add_effect(events["ending"], 0.95, 0.064, 65)
    for scene, start, delta, length, level in [
        ("villarreal", 1091.8, 0.0, 1.2, 0.18),
        ("villarreal", 575, 0.0, 1.4, 0.14),
        ("liverpool", 757, 0.0, 2.0, 0.12),
    ]:
        shot = next(s for s in shots if s.scene == scene and s.start == start)
        length = min(length, shot.end - shot.at)
        atmosphere = audio_file(shot.path, f"atmos_{start}", "highpass=f=120,lowpass=f=1900,"
                                f"afade=t=in:d=0.18,afade=t=out:st={max(0.18, length - 0.33)}:d=0.31",
                                start, length)
        first = round((shot.at + delta) * SR)
        sfx[first:first + len(atmosphere)] += atmosphere * level
    out = CACHE / "mix.wav"
    write_wav(out, voice + music + sfx)
    write_wav(CACHE / "voice_only.wav", voice)
    normalized = CACHE / "mix_normalized.wav"
    ff("-i", out, "-af", "loudnorm=I=-14:TP=-1.5:LRA=8", "-ar", SR, normalized)
    return normalized


def validate(shots):
    played = defaultdict(list)
    for shot in shots:
        if not shot.path.exists():
            raise FileNotFoundError(shot.path)
        if shot.path.suffix == ".jpg":
            continue
        length = shot.end - shot.at
        if duration(shot.path) < shot.start + length - 0.08:
            raise ValueError(f"Source is shorter than shot: {shot}")
        for a, b, previous in played[shot.path]:
            if min(b, shot.start + length) - max(a, shot.start) > 0.10:
                print(f"Overlapping source range: {previous.scene} / {shot.scene} · {shot.source}"
                      f" · {a:.2f}–{b:.2f} / {shot.start:.2f}–{shot.start + length:.2f}", flush=True)
        played[shot.path].append((shot.start, shot.start + length, shot))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    options = parser.parse_args()
    shots, captions, stems, events, end = timeline()
    print(f"{len(shots)} shots / {end:.2f}s / {len(captions)} caption cues", flush=True)
    validate(shots)
    (ROOT / "shot_timeline.json").write_text(json.dumps([vars(s) for s in shots], indent=2) + "\n")
    (ROOT / "captions.ass").write_text(CAPTION_HEADER + ass_rows(captions, 0, end), encoding="utf-8")
    (CACHE / "events.json").write_text(json.dumps(events, indent=2))
    if options.plan:
        for shot in shots:
            print(f"{shot.at:7.2f}  {shot.end-shot.at:5.2f}  {shot.scene:13s} {shot.source:15s}"
                  f" @ {shot.start:7.2f}  {shot.graphic}")
        return
    out = ROOT / "final video" / (TITLE + ".mp4")
    out.parent.mkdir(exist_ok=True)
    staging = CACHE / "render.mp4"
    with ThreadPoolExecutor(max_workers=options.workers) as pool:
        audio = pool.submit(mix, stems, events, shots, end)
        paths = list(pool.map(render_shot, ((i, shot, captions) for i, shot in enumerate(shots))))
        tracks = CACHE / "concat.txt"
        tracks.write_text("".join(f"file '{p.as_posix()}'\n" for p in paths))
        ff("-f", "concat", "-safe", 0, "-i", tracks, "-i", audio.result(), "-map", "0:v",
           "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "224k", "-t", f"{end:.3f}",
           "-movflags", "+faststart", staging)
    staging.replace(out)
    print("Done", out, flush=True)


if __name__ == "__main__":
    main()
