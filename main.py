#!/usr/bin/env python3
"""Sum up 5 December's world news in one image — make.fun news-image-20261205.

One file, Python standard library only, no LLM at runtime.

Two modes:
  python3 solution.py           Render entry.png from assets/ — fully offline
                                and deterministic (the graded mode: the
                                sandbox has no network, and reaching for the
                                network there is a disqualification).
  python3 solution.py --fetch   Build-time refresh (dev machine, online):
                                re-pull the market and weather rows in
                                assets/data.json from free keyless sources.

The news selection itself is curated at build time into assets/data.json
(every item dated, sourced, and checked against the live RSS wires of the
day); photos, the world coastline and the glyph atlas sit beside it in
assets/. The renderer draws everything itself: canvas, polygon map,
bilinear photo scaling, glyph-atlas text, and a hand-written PNG encoder.
"""
import json, math, os, struct, sys, zlib
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "assets")

TARGET = date(2026, 12, 5)          # the day this image sums up
TARGET_ISO = "2026-12-05"

W = H = 1024
BG = (13, 21, 32)
PANEL = (19, 31, 45)
PANEL_LINE = (43, 62, 82)
INK = (238, 243, 247)
SUB = (165, 181, 197)
FAINT = (112, 130, 148)
AMBER = (245, 176, 77)
GREEN = (76, 195, 138)
RED = (229, 83, 75)
LAND = (39, 76, 100)
LAND_LINE = (70, 116, 145)
GRATICULE = (23, 37, 53)

REGION_COLORS = {
    "EUROPE": (96, 165, 250), "N AMERICA": (248, 113, 113),
    "BUSINESS": (192, 132, 252), "ASIA": (52, 211, 153),
    "SE ASIA": (45, 212, 191), "SOUTH ASIA": (52, 211, 153),
    "AFRICA": (251, 191, 36), "LATIN AMERICA": (244, 114, 182),
    "OCEANIA": (103, 232, 249), "MIDDLE EAST": (251, 146, 60),
    "SCIENCE": (167, 139, 250), "ENVIRONMENT": (74, 222, 128),
    "CULTURE": (249, 168, 212),
}

# ------------------------------------------------------------------ assets
def load_json(name):
    with open(os.path.join(ASSETS, name), encoding="utf-8") as f:
        return json.load(f)

def load_zraw(name):
    with open(os.path.join(ASSETS, name), "rb") as f:
        return zlib.decompress(f.read())

# ------------------------------------------------------------------ fonts
class Fonts:
    """Glyph atlas: grayscale coverage bitmaps rasterised at build time
    from DejaVu Sans (a free font); drawn here with plain blending."""
    def __init__(self):
        meta = load_json("fonts.json")
        self.aw, self.ah = meta["w"], meta["h"]
        self.atlas = load_zraw("fonts.zraw")
        self.glyphs = meta["glyphs"]  # style -> char -> [x, y, w, h, adv]

    def _g(self, style, ch):
        table = self.glyphs[style]
        g = table.get(ch) or table.get("?") or [0, 0, 8, 8, 8]
        return g

    def width(self, style, s, spacing=0):
        total = 0
        for ch in s:
            total += self._g(style, ch)[4] + spacing
        return total - (spacing if s else 0)

    def line_height(self, style):
        return self.glyphs[style]["A"][3]

    def draw(self, cv, x, y, style, s, color, spacing=0):
        """Draw s with the top of its line box at y; returns end x."""
        r, g, b = color
        for ch in s:
            gx, gy, gw, gh, adv = self._g(style, ch)
            if ch != " ":
                base = gy * self.aw + gx
                for row in range(gh):
                    yy = y + row
                    if yy < 0 or yy >= H:
                        continue
                    src = base + row * self.aw
                    dst = (yy * W + x) * 3
                    for col in range(gw):
                        cov = self.atlas[src + col]
                        if cov:
                            i = dst + col * 3
                            if cov == 255:
                                cv[i], cv[i + 1], cv[i + 2] = r, g, b
                            else:
                                ic = 255 - cov
                                cv[i] = (r * cov + cv[i] * ic) // 255
                                cv[i + 1] = (g * cov + cv[i + 1] * ic) // 255
                                cv[i + 2] = (b * cov + cv[i + 2] * ic) // 255
            x += adv + spacing
        return x

def wrap(fonts, style, s, maxw):
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if fonts.width(style, trial) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines

# ------------------------------------------------------------------ canvas
def new_canvas():
    return bytearray(bytes(BG) * (W * H))

def px(cv, x, y, color):
    if 0 <= x < W and 0 <= y < H:
        i = (y * W + x) * 3
        cv[i], cv[i + 1], cv[i + 2] = color

def fill_rect(cv, x, y, w, h, color):
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + w), min(H, y + h)
    if x1 <= x0 or y1 <= y0:
        return
    row = bytes(color) * (x1 - x0)
    for yy in range(y0, y1):
        i = (yy * W + x0) * 3
        cv[i:i + len(row)] = row

def rect_outline(cv, x, y, w, h, color):
    fill_rect(cv, x, y, w, 1, color)
    fill_rect(cv, x, y + h - 1, w, 1, color)
    fill_rect(cv, x, y, 1, h, color)
    fill_rect(cv, x + w - 1, y, 1, h, color)

def draw_line(cv, x0, y0, x1, y1, color):
    steps = max(abs(x1 - x0), abs(y1 - y0), 1)
    for i in range(steps + 1):
        t = i / steps
        px(cv, int(round(x0 + (x1 - x0) * t)), int(round(y0 + (y1 - y0) * t)), color)

def fill_circle(cv, cx, cy, r, color):
    for yy in range(cy - r, cy + r + 1):
        dx = int(math.sqrt(max(0, r * r - (yy - cy) ** 2)))
        fill_rect(cv, cx - dx, yy, dx * 2 + 1, 1, color)

def fill_polygon(cv, pts, color):
    """Scanline fill of one ring (list of (x, y) pixel points)."""
    ys = [p[1] for p in pts]
    y0, y1 = max(0, int(min(ys))), min(H - 1, int(max(ys)))
    n = len(pts)
    for yy in range(y0, y1 + 1):
        yc = yy + 0.5
        xs = []
        for i in range(n):
            xa, ya = pts[i]
            xb, yb = pts[(i + 1) % n]
            if (ya <= yc < yb) or (yb <= yc < ya):
                xs.append(xa + (yc - ya) * (xb - xa) / (yb - ya))
        xs.sort()
        for i in range(0, len(xs) - 1, 2):
            fill_rect(cv, int(math.ceil(xs[i])), yy,
                      int(math.floor(xs[i + 1])) - int(math.ceil(xs[i])) + 1, 1, color)

def blit_photo(cv, raw, pw, ph, x, y, dw, dh):
    """Bilinear-blend a raw RGB photo into (x, y, dw, dh), centre-cropped."""
    src_aspect = pw / ph
    dst_aspect = dw / dh
    if src_aspect > dst_aspect:      # crop left/right
        cw = ph * dst_aspect
        cx0, cy0, cw_, ch_ = (pw - cw) / 2, 0.0, cw, float(ph)
    else:                            # crop top/bottom (bias to top third)
        ch = pw / dst_aspect
        cx0, cy0, cw_, ch_ = 0.0, max(0.0, (ph - ch) / 3), float(pw), ch
    for dy in range(dh):
        sy = cy0 + (dy + 0.5) * ch_ / dh - 0.5
        sy = min(max(sy, 0.0), ph - 1.001)
        syi, fy = int(sy), sy - int(sy)
        for dx in range(dw):
            sx = cx0 + (dx + 0.5) * cw_ / dw - 0.5
            sx = min(max(sx, 0.0), pw - 1.001)
            sxi, fx = int(sx), sx - int(sx)
            i00 = (syi * pw + sxi) * 3
            i10 = i00 + 3
            i01 = i00 + pw * 3
            i11 = i01 + 3
            di = ((y + dy) * W + (x + dx)) * 3
            for c in range(3):
                top = raw[i00 + c] * (1 - fx) + raw[i10 + c] * fx
                bot = raw[i01 + c] * (1 - fx) + raw[i11 + c] * fx
                cv[di + c] = int(top * (1 - fy) + bot * fy + 0.5)

# ------------------------------------------------------------------ PNG out
def png_bytes(cv):
    raw = bytearray()
    stride = W * 3
    for yy in range(H):
        raw.append(0)
        raw += cv[yy * stride:(yy + 1) * stride]
    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        return out + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))

# ------------------------------------------------------------------ checks
def check_data(data):
    """Date and content checks: refuse to draw the wrong day or a thin page."""
    assert TARGET.strftime("%A") == "Saturday", "2026-12-05 is not a Saturday"
    assert TARGET.isoformat() == TARGET_ISO
    stories = data["leads"] + data["briefs"]
    assert len(data["leads"]) >= 3, "need at least 3 photo stories"
    assert len(stories) >= 20, "need at least 20 dated stories"
    assert len(data["briefs"]) >= 10, "need at least 10 briefs"
    assert len(data["markets"]) >= 3, "need at least 3 market rows"
    assert len(data["weather"]) >= 1, "need at least 1 weather row"
    for s in stories:
        assert s["date"] == TARGET_ISO, f"story not dated {TARGET_ISO}: {s['headline']}"
        assert s["source"] and s["headline"] and s["region"]
    for lead in data["leads"]:
        assert os.path.exists(os.path.join(ASSETS, lead["photo"])), lead["photo"]

# ------------------------------------------------------------------ layout
def render(data):
    fonts = Fonts()
    cv = new_canvas()
    M = 28                      # page margin
    CW = W - 2 * M              # content width = 968

    # ---- header
    fill_rect(cv, 0, 0, W, 6, AMBER)
    fonts.draw(cv, M, 18, "bold13", "ONE DAY · ONE IMAGE · THE WORLD'S NEWS", AMBER, spacing=2)
    date_label = "SATURDAY 5 DECEMBER 2026"
    date_style = "bold30"
    for cand in ("bold60", "bold44", "bold30"):
        if fonts.width(cand, date_label) <= CW:
            date_style = cand
            break
    fonts.draw(cv, M - 2, 40, date_style, date_label, INK)
    sub_y = 40 + fonts.line_height(date_style) + 4
    fonts.draw(cv, M, sub_y, "reg13",
               "The events that happened — or were first reported — on Saturday 5 December 2026, "
               "in every time zone.", SUB)

    # ---- world map
    map_y, map_h = 134, 166
    fill_rect(cv, M, map_y, CW, map_h, PANEL)
    rect_outline(cv, M, map_y, CW, map_h, PANEL_LINE)
    ix, iy, iw, ih = M + 8, map_y + 6, CW - 16, map_h - 12

    def project(lon, lat):
        return (ix + (lon + 180) / 360 * iw, iy + (84 - lat) / 143 * ih)

    for glon in range(-150, 181, 30):
        gx, _ = project(glon, 0)
        draw_line(cv, int(gx), iy, int(gx), iy + ih, GRATICULE)
    for glat in (-60, -30, 0, 30, 60):
        _, gy = project(0, glat)
        draw_line(cv, ix, int(gy), ix + iw, int(gy), GRATICULE)

    for ring in load_json("map.json"):
        pts = [(ring[i], ring[i + 1]) for i in range(0, len(ring) - 1, 2)]
        pxs = [project(lon, lat) for lon, lat in pts]
        fill_polygon(cv, pxs, LAND)
        for i in range(len(pxs)):
            ax, ay = pxs[i]
            bx, by = pxs[(i + 1) % len(pxs)]
            draw_line(cv, int(ax), int(ay), int(bx), int(by), LAND_LINE)

    placed = []
    stories = data["leads"] + data["briefs"]
    for s in stories:
        if s["lat"] is None:
            continue
        x, y = project(s["lon"], s["lat"])
        x, y = int(x), int(y)
        for ox, oy in ((0, 0), (13, -7), (-13, -7), (13, 9), (-13, 9), (0, -14), (0, 14)):
            if all((x + ox - px_) ** 2 + (y + oy - py_) ** 2 >= 130 for px_, py_ in placed):
                x, y = x + ox, y + oy
                break
        placed.append((x, y))
        fill_circle(cv, x, y, 8, AMBER)
        label = str(s["n"])
        lw = fonts.width("bold11", label)
        lh = fonts.line_height("bold11")
        fonts.draw(cv, x - lw // 2, y - lh // 2, "bold11", label, BG)
    cap = "Numbers match the stories below · Coastline: Natural Earth (public domain)"
    fonts.draw(cv, M + CW - 12 - fonts.width("reg11", cap), map_y + map_h - 19,
               "reg11", cap, FAINT)

    # ---- lead stories
    fonts.draw(cv, M, 312, "bold13", "TOP STORIES", AMBER, spacing=2)
    draw_line(cv, M + fonts.width("bold13", "TOP STORIES", 2) + 12, 319, M + CW, 319, PANEL_LINE)
    card_y, card_h, card_w, gap = 330, 260, 309, 20
    for i, lead in enumerate(data["leads"]):
        x = M + i * (card_w + gap)
        fill_rect(cv, x, card_y, card_w, card_h, PANEL)
        rect_outline(cv, x, card_y, card_w, card_h, PANEL_LINE)
        raw = load_zraw(lead["photo"])
        blit_photo(cv, raw, lead["pw"], lead["ph"], x + 10, card_y + 10, card_w - 20, 96)
        fonts.draw(cv, x + 10, card_y + 108, "reg11", lead["photo_credit"], FAINT)
        tag = f"{lead['n']} · {lead['region']}"
        fonts.draw(cv, x + 10, card_y + 124, "bold11", tag,
                   REGION_COLORS.get(lead["region"].split(" ·")[0], AMBER))
        yy = card_y + 142
        for line in wrap(fonts, "bold20", lead["headline"], card_w - 20)[:2]:
            fonts.draw(cv, x + 10, yy, "bold20", line, INK)
            yy += 24
        yy += 4
        for line in wrap(fonts, "reg12", lead["summary"], card_w - 20)[:3]:
            fonts.draw(cv, x + 10, yy, "reg12", line, SUB)
            yy += 15
        fonts.draw(cv, x + 10, card_y + card_h - 16, "reg11",
                   f"{lead['source']} — Sat 5 Dec 2026", FAINT)

    # ---- briefs grid
    fonts.draw(cv, M, 602, "bold13", "AROUND THE WORLD IN BRIEF", AMBER, spacing=2)
    draw_line(cv, M + fonts.width("bold13", "AROUND THE WORLD IN BRIEF", 2) + 12, 609, M + CW, 609, PANEL_LINE)
    grid_y, cell_h, col_gap = 620, 47, 16
    col_w = (CW - 2 * col_gap) // 3
    for idx, b in enumerate(data["briefs"]):
        col, row = idx % 3, idx // 3
        x = M + col * (col_w + col_gap)
        y = grid_y + row * cell_h
        num = f"{b['n']}"
        nx = fonts.draw(cv, x, y, "bold13", num, AMBER)
        lines = wrap(fonts, "bold13", b["headline"], col_w - (nx - x) - 4)
        fonts.draw(cv, nx + 5, y, "bold13", lines[0], INK)
        if len(lines) > 1:
            fonts.draw(cv, x, y + 16, "bold13", " ".join(lines[1:]), INK)
        meta = f"{b['region']} · {b['source']} · 5 Dec"
        fonts.draw(cv, x, y + 33, "reg11", meta,
                   REGION_COLORS.get(b["region"], FAINT))

    # ---- markets & weather band
    band_y = 910
    fill_rect(cv, M, band_y, 600, 84, PANEL)
    rect_outline(cv, M, band_y, 600, 84, PANEL_LINE)
    fonts.draw(cv, M + 10, band_y + 6, "bold11",
               "MARKETS — FRI 4 DEC CLOSE · BITCOIN LIVE SAT 5 DEC", AMBER, spacing=1)
    mk = data["markets"]
    for i, row in enumerate(mk):
        col, r = i % 2, i // 2
        x = M + 10 + col * 296
        y = band_y + 25 + r * 15
        nx = fonts.draw(cv, x, y, "reg12", row["name"], SUB)
        nx = fonts.draw(cv, nx + 8, y - 1, "bold13", row["value"], INK)
        if row["chg"]:
            arrow = "↑" if row["up"] else "↓"
            fonts.draw(cv, nx + 8, y, "reg12", f"{arrow} {row['chg'].lstrip('+-')}",
                       GREEN if row["up"] else RED)
        else:
            fonts.draw(cv, nx + 8, y, "reg12", f"· {row['asof'][5:]}", FAINT)
    wx_x = M + 616
    fill_rect(cv, wx_x, band_y, CW - 616, 84, PANEL)
    rect_outline(cv, wx_x, band_y, CW - 616, 84, PANEL_LINE)
    fonts.draw(cv, wx_x + 10, band_y + 6, "bold11", "WEATHER · SAT 5 DEC", AMBER, spacing=1)
    cond_short = {"Overcast": "Cloudy", "Partly cloudy": "P. cloudy",
                  "Heavy rain": "Rain", "Mostly clear": "M. clear"}
    for i, row in enumerate(data["weather"]):
        col, r = i % 2, i // 2
        x = wx_x + 10 + col * 172
        y = band_y + 25 + r * 15
        nx = fonts.draw(cv, x, y, "bold12", row["city"], INK)
        fonts.draw(cv, nx + 6, y, "reg12",
                   f"{row['hi']}°/{row['lo']}° {cond_short.get(row['cond'], row['cond'])}", SUB)

    # ---- footer
    fonts.draw(cv, M, 1002, "reg11",
               "Sources: Reuters · AP · BBC · Al Jazeera · Guardian · SCMP · Japan Times · WSTM · NYT · "
               "Yahoo Finance · ECB · CoinGecko · Open-Meteo", FAINT)
    return png_bytes(cv)

# ------------------------------------------------------------------ fetch
def fetch_all():
    """Build-time refresh of the market/weather rows (stdlib only, online).
    The curated story selection is editorial and stays as checked."""
    import urllib.request
    from datetime import datetime, timezone
    hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                         "AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
    def get(url):
        req = urllib.request.Request(url, headers=hdr)
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode()
    def yahoo(sym, name, fmt):
        d = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"))
        r = d["chart"]["result"][0]
        pairs = [(t, c) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
        (_, c1), (t0, c0) = pairs[-2], pairs[-1]
        chg = (c0 - c1) / c1 * 100.0
        return {"name": name, "value": fmt.format(c0), "chg": f"{chg:+.2f}%",
                "up": chg >= 0,
                "asof": datetime.fromtimestamp(t0, timezone.utc).strftime("%Y-%m-%d"),
                "source": "Yahoo Finance"}
    rows = [yahoo(s, n, f) for s, n, f in
            [("%5EGSPC", "S&P 500", "{:,.0f}"), ("%5ENDX", "Nasdaq 100", "{:,.0f}"),
             ("%5EN225", "Nikkei 225", "{:,.0f}"), ("GC%3DF", "Gold", "{:,.0f}"),
             ("CL%3DF", "Oil WTI", "{:.2f}")]]
    fx = json.loads(get("https://api.frankfurter.app/latest?from=USD&to=EUR,JPY"))
    rows.append({"name": "EUR / USD", "value": f"{1 / fx['rates']['EUR']:.4f}", "chg": "",
                 "up": True, "asof": fx["date"], "source": "ECB via Frankfurter"})
    rows.append({"name": "USD / JPY", "value": f"{fx['rates']['JPY']:.2f}", "chg": "",
                 "up": True, "asof": fx["date"], "source": "ECB via Frankfurter"})
    cg = json.loads(get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin"
                        "&vs_currencies=usd&include_24hr_change=true"))["bitcoin"]
    rows.append({"name": "Bitcoin", "value": f"{cg['usd']:,.0f}",
                 "chg": f"{cg['usd_24h_change']:+.1f}% 24h",
                 "up": cg["usd_24h_change"] >= 0, "asof": TARGET_ISO, "source": "CoinGecko"})
    wc = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog",
          48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle", 61: "Rain", 63: "Rain",
          65: "Heavy rain", 71: "Snow", 73: "Snow", 75: "Heavy snow", 80: "Showers",
          81: "Showers", 82: "Showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}
    weather = []
    for name, la, lo in [("Tokyo", 35.68, 139.69), ("Delhi", 28.61, 77.21),
                         ("London", 51.51, -0.13), ("New York", 40.71, -74.01),
                         ("Cairo", 30.04, 31.24), ("Sydney", -33.87, 151.21)]:
        u = (f"https://api.open-meteo.com/v1/forecast?latitude={la}&longitude={lo}"
             f"&daily=temperature_2m_max,temperature_2m_min,weather_code&timezone=auto"
             f"&start_date={TARGET_ISO}&end_date={TARGET_ISO}")
        d = json.loads(get(u))["daily"]
        weather.append({"city": name, "hi": round(d["temperature_2m_max"][0]),
                        "lo": round(d["temperature_2m_min"][0]),
                        "cond": wc.get(d["weather_code"][0], "—"), "source": "Open-Meteo"})
    path = os.path.join(ASSETS, "data.json")
    data = load_json("data.json")
    data["markets"], data["weather"] = rows, weather
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    print(f"refreshed {len(rows)} market rows and {len(weather)} weather rows")

# ------------------------------------------------------------------ main
def main():
    if "--fetch" in sys.argv:
        fetch_all()
        return
    data = load_json("data.json")
    check_data(data)
    png = render(data)
    assert len(png) <= 1_048_576, f"image too big: {len(png)} bytes"
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR") or ("/output" if os.path.isdir("/output") else ".")
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "entry.png")
    with open(path, "wb") as f:
        f.write(png)
    print(f"wrote {path}: {len(png)} bytes, {W}x{H}")

if __name__ == "__main__":
    main()
