"""Tile images into a labelled contact sheet: python sheet.py OUT.png COLS img1 img2 ..."""
import sys
from PIL import Image, ImageDraw, ImageFont
out, cols, files = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
ims = [Image.open(f).convert('RGB') for f in files]
w = 270; h = int(ims[0].height * w / ims[0].width)
rows = (len(ims) + cols - 1) // cols
sheet = Image.new('RGB', (cols * (w + 6) + 6, rows * (h + 30) + 6), (25, 25, 28))
try: font = ImageFont.truetype('/home/user/tools/fonts-dl/Montserrat-ExtraBold.ttf', 18)
except Exception: font = None
d = ImageDraw.Draw(sheet)
for i, (f, im) in enumerate(zip(files, ims)):
    x, y = 6 + (i % cols) * (w + 6), 6 + (i // cols) * (h + 30)
    sheet.paste(im.resize((w, h)), (x, y + 24)); d.text((x, y + 2), f.split('/')[-1].rsplit('.', 1)[0], fill=(240, 240, 240), font=font)
sheet.save(out); print(out, sheet.size)
