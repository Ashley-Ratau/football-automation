"""Download and frame the licensed archive stills used in the broadcast revision."""

from io import BytesIO
import json
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parent
BROLL = ROOT / "assets" / "broll"


def main():
    sources = json.loads((ROOT / "claim-stills.json").read_text(encoding="utf-8"))
    BROLL.mkdir(parents=True, exist_ok=True)
    for name, source in sources.items():
        target = BROLL / f"claim-{name}.jpg"
        if target.exists():
            continue
        request = Request(source["image"], headers={
            "User-Agent": "AshFootballProduction/1.0 (YouTube documentary archive stills)"
        })
        with urlopen(request, timeout=35) as response:
            data = response.read()
        with Image.open(BytesIO(data)) as image:
            image = ImageOps.fit(image.convert("RGB"), (1600, 900), Image.Resampling.LANCZOS,
                                 centering=(0.5, source.get("vertical_focus", 0.5)))
            image.save(target, quality=92)


if __name__ == "__main__":
    main()
