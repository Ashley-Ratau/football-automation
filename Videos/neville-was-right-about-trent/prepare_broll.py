"""Export stills used from local clips and draw the tactical illustrations."""
from pathlib import Path
import subprocess

from edit_graphics import pitch

ROOT = Path(__file__).resolve().parent
CLIPS = ROOT / "assets" / "clips"
BROLL = ROOT / "assets" / "broll"
STILLS = {
    "valverde2": ("t9I-vDwJVnI", 38),
    "dumfries2": ("9fwhw2NHyVA", 225),
    "sociedad_valverde": ("t9I-vDwJVnI", 18.7),
}

if __name__ == "__main__":
    BROLL.mkdir(parents=True, exist_ok=True)
    for name, (clip, time) in STILLS.items():
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", str(time),
                        "-i", str(CLIPS / f"{clip}.mp4"), "-frames:v", "1", "-q:v", "2",
                        str(BROLL / f"{name}.jpg")], check=True)
    for mode in ("inside", "loss"):
        pitch(mode, BROLL / f"pitch_{mode}.jpg")
