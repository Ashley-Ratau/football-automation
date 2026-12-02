"""On-screen evidence, tactical illustrations and closing graphics."""
from PIL import Image, ImageDraw

from gfx import ANTON, INTER, W, H

WHITE = (246, 242, 232, 255)
MUTED = (194, 190, 184, 255)
RED = (235, 45, 57, 255)
PAPER = (237, 231, 217, 255)
DARK = (23, 21, 22, 255)

PANELS = {
    "injury1": ("REAL MADRID · 17 SEP 2025", "HAMSTRING INJURY", "Against Marseille"),
    "injury2": ("REAL MADRID · 4 DEC 2025", "THIGH INJURY", "After Athletic Club"),
    "coaches": ("JANUARY 2026", "CHANGE OF COACH", "Xabi Alonso → Álvaro Arbeloa"),
    "coaches2": ("REAL MADRID · 2025–26", "THREE MANAGERS", "Alonso  /  Arbeloa  /  Mourinho"),
    "prior": ("BBC SPORT · 2025/26 LA LIGA", "14 STARTS", "Out of 38 league matches"),
    "england1": ("ENGLAND · 22 MAY 2026", "WORLD CUP SQUAD", "Alexander-Arnold omitted"),
    "england2": ("ENGLAND · SEPTEMBER 2026", "BACK IN THE SQUAD", "UEFA Nations League"),
    "malaga": ("LA LIGA · 30 AUG 2026", "MADRID 4–0 MÁLAGA", "Trent   /   90 minutes   /   1 assist"),
    "inter_pivot": ("CHAMPIONS LEAGUE · 8 SEP 2026", "A MIDFIELD START", "Alexander-Arnold + Valverde"),
    "inter78": ("REAL MADRID 2–1 INTER", "78 MINUTES", "Alexander-Arnold substituted"),
    "sub51": ("REAL MADRID vs VILLARREAL", "52ND MINUTE", "Trent off   /   Vinícius on"),
    "score": ("BERNABÉU · 10 OCT 2026", "MADRID 1–0 UP", "Down to ten men"),
    "valv": ("REAL MADRID vs VILLARREAL", "VALVERDE MOVES RIGHT", "Midfield → Right-back"),
    "compare": ("MADRID'S THREE OPTIONS", "THREE DIFFERENT JOBS", "Valverde covers   /   Dumfries runs   /   Trent distributes"),
    "games0": ("OCTOBER 2026 · BBC SPORT", "THREE UNUSED BENCHES", "Roma   /   Sevilla   /   RB Leipzig"),
    "clasico1": ("EL CLÁSICO · 25 OCT 2026", "DUMFRIES ON", "Replaces Valverde at right-back"),
    "clasico2": ("EL CLÁSICO · 25 OCT 2026", "TRENT ON", "Second-half stoppage time"),
    "racing": ("RACING SANTANDER · 1 NOV 2026", "90 MINUTES", "Starts at right-back"),
    "starts4": ("BBC SPORT · 1 NOV 2026", "4 STARTS IN 13", "Real Madrid · all competitions"),
    "starts5": ("LIVERPOOL.COM · 2 DEC 2026", "5 LEAGUE STARTS", "2026/27 · before the Real Sociedad match"),
    "ucl": ("CHAMPIONS LEAGUE · THROUGH 24 NOV 2026", "NO MINUTES SINCE INTER", "Roma   /   Leipzig   /   AEK Athens   /   PSV"),
    "celta": ("LA LIGA · 21 NOV 2026", "OFF BEFORE THE HOUR", "Madrid went on to win 2–1"),
}
QUOTES = {
    "tuchel": (["“… he has to take the defensive", "part very seriously.”"], "THOMAS TUCHEL · MAY 2025 · SKY SPORTS NEWS"),
    "interq": (["“He played very well and interpreted", "what he had to do from a tactical", "point of view.”"], "JOSÉ MOURINHO · 8 SEP 2026 · REAL MADRID"),
    "carra": (["“At the moment, he’s actually", "third choice right-back for", "Real Madrid.”"], "JAMIE CARRAGHER · 27 OCT 2026 · THE OVERLAP FAN DEBATE"),
    "mourinho": (["“I was thinking about the team,", "not the players.”"], "JOSÉ MOURINHO · VIA BBC SPORT"),
}


def tracked(draw, xy, value, size=30, fill=MUTED):
    draw.text(xy, value, font=INTER(size, 710), fill=fill)


def headline(draw, xy, value, size=93, fill=WHITE, limit=1540):
    while draw.textlength(value, font=ANTON(size)) > limit:
        size -= 2
    draw.text(xy, value, font=ANTON(size), fill=fill, stroke_width=1)


def draw_lineup(draw, stage):
    draw.rounded_rectangle((105, 224, 1570, 789), 12, fill=(15, 15, 19, 232))
    draw.rectangle((105, 225, 114, 789), fill=RED)
    tracked(draw, (156, 260), "REAL SOCIEDAD vs REAL MADRID     /     2 DEC 2026", 29)
    headline(draw, (152, 302), "THE TEAM SHEET", 92)
    for idx, (role, name) in enumerate([
        ("STARTED AT RIGHT-BACK", "FEDERICO VALVERDE"),
        ("BENCH", "TRENT ALEXANDER-ARNOLD"),
        ("BENCH", "DENZEL DUMFRIES"),
    ]):
        y = 455 + idx * 82
        draw.line((157, y - 11, 1505, y - 11), fill=(105, 101, 99, 175), width=2)
        if stage >= idx + 2 or stage == 4:
            tracked(draw, (157, y + 13), role, 28, RED if idx == 0 else MUTED)
            headline(draw, (545, y - 4), name, 52)
    tracked(draw, (157, 733), "SOURCES  REAL MADRID STARTING XI  /  BBC SPORT FORMATION", 24)


def graphic(name, out):
    img = Image.new("RGBA", (W, H))
    draw = ImageDraw.Draw(img)
    if name == "neville_name":
        draw.rounded_rectangle((1163, 742, 1837, 857), 8, fill=(12, 12, 16, 218))
        draw.rectangle((1163, 742, 1171, 857), fill=RED)
        headline(draw, (1200, 755), "FEDERICO VALVERDE", 56, WHITE, 599)
    elif name.startswith("source:"):
        value = name[7:].upper()
        width = int(draw.textlength(value, font=INTER(28, 710))) + 56
        draw.rectangle((70, 67, 70 + width, 123), fill=(12, 12, 16, 218))
        draw.rectangle((70, 67, 77, 123), fill=RED)
        tracked(draw, (98, 78), value, 28, WHITE)
    elif name.startswith("headline:"):
        headline(draw, (137, 403), name[9:], 137)
    elif name.startswith("lineup"):
        # Trent and Dumfries enter together on the third beat.
        draw_lineup(draw, {"lineup1": 1, "lineup2": 2, "lineup3": 4, "lineup4": 4}[name])
    elif name in QUOTES:
        lines, credit = QUOTES[name]
        height = 156 + len(lines) * 79
        y = (940 - height) // 2
        draw.rounded_rectangle((200, y, 1710, y + height), 6, fill=PAPER)
        draw.rectangle((200, y, 212, y + height), fill=RED)
        for index, line in enumerate(lines):
            draw.text((275, y + 48 + index * 79), line, font=INTER(58, 600), fill=DARK)
        draw.line((277, y + height - 97, 1598, y + height - 97), fill=(146, 131, 123), width=2)
        tracked(draw, (277, y + height - 76), credit, 29, DARK)
    elif name in ("opening_title", "end_title"):
        a, b = ("NEVILLE", "WARNED US") if name == "opening_title" else ("NOBODY", "LISTENED")
        draw.rectangle((0, 0, W, H), fill=(9, 9, 12, 125))
        for i, (word, fill) in enumerate([(a, WHITE), (b, RED)]):
            width = draw.textlength(word, font=ANTON(182))
            headline(draw, ((W - width) / 2, 297 + 190 * i), word, 182, fill)
        if name == "end_title":
            draw.text((960, 942), "Dark Times · Echoes of Time v2 · Lasting Hope",
                      font=INTER(26, 680), fill=WHITE, anchor="mm")
            draw.text((960, 982), "Kevin MacLeod (incompetech.com)   /   CC BY 4.0   /   Edited for this film",
                      font=INTER(23, 650), fill=MUTED, anchor="mm")
    else:
        top, main, bottom = PANELS[name]
        draw.rounded_rectangle((104, 298, 1710, 760), 12, fill=(14, 14, 19, 216))
        draw.rectangle((104, 298, 113, 760), fill=RED)
        tracked(draw, (163, 355), top, 36)
        headline(draw, (157, 418), main, 110)
        tracked(draw, (163, 614), bottom, 38, WHITE)
    img.save(out)


def pitch(mode, out):
    image = Image.new("RGB", (W, H), (14, 18, 21))
    draw = ImageDraw.Draw(image)
    tracked(draw, (115, 91), "TACTICAL ILLUSTRATION   /   MADRID'S RIGHT SIDE", 34)
    for i in range(8):
        draw.rectangle((115 + 210 * i, 181, 325 + 210 * i, 842),
                       fill=(30, 62 + i % 2 * 6, 57 + i % 2 * 5))
    draw.rectangle((115, 181, 1795, 842), outline=(178, 200, 187), width=3)
    draw.line((955, 181, 955, 842), fill=(178, 200, 187), width=3)
    draw.ellipse((824, 382, 1086, 642), outline=(178, 200, 187), width=3)
    draw.rectangle((115, 323, 420, 699), outline=(178, 200, 187), width=3)
    draw.rectangle((1490, 323, 1795, 699), outline=(178, 200, 187), width=3)
    for x, y, number, label in [(520, 565, "22", "CENTRE-BACK"), (1420, 733, "25", "WINGER"),
                                (956, 610, "8", "VALVERDE")]:
        draw.ellipse((x - 45, y - 45, x + 45, y + 45), fill=RED if number == "8" else WHITE)
        draw.text((x, y), number, fill=WHITE if number == "8" else DARK, font=ANTON(45), anchor="mm")
        draw.text((x, y + 76), label, font=INTER(27, 700), fill=WHITE, anchor="mm")
    if mode == "inside":
        draw.line((585, 563, 878, 599), fill=WHITE, width=9)
        draw.polygon([(903, 602), (867, 579), (862, 621)], fill=WHITE)
        tracked(draw, (1190, 241), "PASS THROUGH THE PRESS", 29, WHITE)
    else:
        draw.ellipse((1040, 386, 1115, 461), fill=(239, 180, 91))
        draw.line((984, 561, 1053, 473), fill=RED, width=10)
        draw.polygon([(1067, 454), (1031, 475), (1060, 499)], fill=RED)
        tracked(draw, (1190, 241), "CLOSE SPACE AFTER A TURNOVER", 29, WHITE)
    image.save(out, quality=95)
