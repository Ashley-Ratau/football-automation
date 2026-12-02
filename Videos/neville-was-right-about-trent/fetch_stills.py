"""Fetch article photos used in the cut and record their source pages."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path

from bs4 import BeautifulSoup
from PIL import Image
import requests

DEST = Path(__file__).resolve().parent / "assets" / "broll"
RM = "https://www.realmadrid.com/en-US/news/football/first-team/"
PAGES = {
    "lineup": RM + "latest-news/once-inicial-del-real-madrid-frente-a-la-real-sociedad-02-12-2026",
    "sociedad": RM + "fixtures/real-sociedad-real-madrid-primero-de-los-tres-partidos-seguidos-a-domicilio-02-12-2026",
    "valverde": RM + "reports/liverpool-real-madrid-04-11-2025",
    "third": "https://www.bbc.com/sport/football/articles/c9e8lp357je7o",
    "hamstring": RM + "medical-reports/parte-medico-de-trent-17-09-2025",
    "thigh": RM + "medical-reports/parte-medico-de-trent-04-12-2025",
    "arbeloa": "https://www.realmadrid.com/en-US/news/club/announcements/comunicado-oficial-alvaro-arbeloa-12-01-2026",
    "villarreal": RM + "reports/cronica-real-madrid-villarreal-j8-liga-10-10-2026",
    "anfield": RM + "reports/liverpool-real-madrid-04-11-2025",
    "mural": "https://www.bbc.com/sport/football/articles/c5ylv513lgjo",
    "anfield_sub": "https://www.bola.com/dunia/read/6203842/foto-reuni-pahit-di-anfield-trent-alexander-arnold-akui-kekalahan-dari-sang-mantan",
    "anfield_trent": "https://www.bola.com/dunia/read/6203842/foto-reuni-pahit-di-anfield-trent-alexander-arnold-akui-kekalahan-dari-sang-mantan",
    "inter_press": RM + "press-conference/mourinho-08-09-2026",
    "inter_match": RM + "reports/cronica-real-madrid-inter-j1-ucl-08-09-2026",
    "midfield": "https://www.bbc.com/sport/football/articles/c980lgdrlzno",
    "squad": "https://www.theguardian.com/football/2026/may/22/england-world-cup-squad-announced-thomas-tuchel-spence-toney-palmer-alexander-arnold-foden",
    "clasico": RM + "reports/cronica-barcelona-real-madrid-j10-liga-25-10-2026",
    "celta": RM + "reports/cronica-real-madrid-celta-j13-liga-21-11-2026",
    "england": RM + "latest-news/cronica-republica-checa-inglaterra-29-09-2026",
    "dumfries": "https://www.realmadrid.com/en-US/news/club/announcements/comunicado-oficial-dumfries-17-07-2026",
}
DIRECT_IMAGES = {
    "anfield_sub": "https://cdn1-production-images-kly.akamaized.net/FeiUg28zUTxY7g9XADMomFAQnAU=/1231x710/smart/filters:quality(75):strip_icc():format(webp)/kly-media-production/medias/5403121/original/039450400_1762317494-AP25308782438871.jpg",
    "anfield_trent": "https://cdn1-production-images-kly.akamaized.net/2R99xFW55OzfkHjGHi0IVu45VVo=/1231x710/smart/filters:quality(75):strip_icc():format(webp)/kly-media-production/medias/5403120/original/099467800_1762317493-AP25308782893768.jpg",
    "valverde": "https://assets.realmadrid.com/is/image/realmadrid/40-VALVERDE_1PC2052?wid=1920&hei=1080&fit=constrain",
}


def fetch(item):
    name, page = item
    target = DEST / f"{name}.jpg"
    try:
        url = DIRECT_IMAGES.get(name)
        if not url:
            response = requests.get(page, timeout=15)
            response.raise_for_status()
            html = BeautifulSoup(response.content, "html.parser")
            meta = html.select_one('meta[property="og:image"]')
            if not meta or not meta.get("content"):
                raise ValueError("article has no preview image")
            url = meta["content"]
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        image = Image.open(BytesIO(response.content)).convert("RGB")
        image.thumbnail((1920, 1080))
        image.save(target, quality=93)
        return name, {"page": page, "image": url}
    except (requests.RequestException, ValueError, OSError) as exc:
        print(f"{name}: {exc}", flush=True)
        return name, {"page": page, "error": str(exc)}


if __name__ == "__main__":
    DEST.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=8) as pool:
        manifest = dict(pool.map(fetch, PAGES.items()))
    (DEST / "sources.json").write_text(json.dumps(manifest, indent=2) + "\n")
