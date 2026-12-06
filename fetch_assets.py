#!/usr/bin/env python3
"""Build-time asset builder (runs on the dev machine, WITH network + PIL).

Produces in assets/:
  map.json     simplified world coastline rings [[lon,lat,...], ...]
  photo_*.zraw zlib-compressed raw RGB photos (header in data.json: pw/ph)
  fonts.zraw + fonts.json  glyph atlas (grayscale coverage) + metrics
and fills data.json's markets / weather / photo dims.

solution.py itself never runs this; it renders offline from these assets.
"""
import io, json, math, os, sys, urllib.request, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
A = os.path.join(HERE, "assets")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) news-image-builder/1.0"}

def get(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()

# ---------------------------------------------------------------- map
def build_map():
    url = "https://raw.githubusercontent.com/johan/world.geo.json/master/countries.geo.json"
    raw = get(url)
    gj = json.loads(raw)
    rings = []
    def add_ring(ring):
        # ring: [[lon,lat],...]; simplify by min angular step, keep shape
        pts = [(float(x), float(y)) for x, y in ring]
        if len(pts) < 3:
            return
        out = [pts[0]]
        for p in pts[1:]:
            if abs(p[0] - out[-1][0]) + abs(p[1] - out[-1][1]) >= 0.55:
                out.append(p)
        if out[-1] != pts[-1]:
            out.append(pts[-1])
        if len(out) >= 3:
            flat = []
            for x, y in out:
                flat += [round(x, 2), round(y, 2)]
            rings.append(flat)
    for feat in gj["features"]:
        if feat.get("properties", {}).get("name") == "Antarctica":
            continue
        g = feat["geometry"]
        polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
        for poly in polys:
            add_ring(poly[0])  # outer ring only
    with open(os.path.join(A, "map.json"), "w") as f:
        json.dump(rings, f, separators=(",", ":"))
    print(f"map: {len(rings)} rings")

# ---------------------------------------------------------------- photos
def build_photos(data):
    from PIL import Image
    PW, PH = 636, 300  # stored at 2x the drawn size
    for lead in data["leads"]:
        raw = get(lead["photo_url"])
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        # center-crop to PW:PH aspect
        tw, th = PW / PH, im.width / im.height
        if th > tw:
            nw = int(im.height * tw); x0 = (im.width - nw) // 2
            im = im.crop((x0, 0, x0 + nw, im.height))
        else:
            nh = int(im.width / tw); y0 = max(0, (im.height - nh) // 3)
            im = im.crop((0, y0, im.width, y0 + nh))
        im = im.resize((PW, PH), Image.LANCZOS)
        # mild posterize to 5 bits/channel: keeps PNG small, looks clean
        im = im.point(lambda v: (v & 0xF8) | (v >> 5))
        blob = zlib.compress(im.tobytes(), 9)
        with open(os.path.join(A, lead["photo"]), "wb") as f:
            f.write(blob)
        lead["pw"], lead["ph"] = PW, PH
        print(f"photo {lead['photo']}: {len(blob)} bytes")

# ---------------------------------------------------------------- markets
# Stooq's CSV endpoint now answers a JavaScript anti-bot challenge to plain
# HTTP clients, so markets come from three other free, keyless sources:
# Yahoo Finance chart API (indices/commodities), Frankfurter (ECB FX rates),
# CoinGecko (bitcoin). Each row keeps its own as-of date.
def build_markets(data):
    from datetime import datetime, timezone
    def yahoo(sym, name, fmt):
        d = json.loads(get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"))
        r = d["chart"]["result"][0]
        pairs = [(t, c) for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
        (t1, c1), (t0, c0) = pairs[-2], pairs[-1]
        chg = (c0 - c1) / c1 * 100.0
        return {"name": name, "value": fmt.format(c0), "chg": f"{chg:+.2f}%",
                "up": chg >= 0, "asof": datetime.fromtimestamp(t0, timezone.utc).strftime("%Y-%m-%d"),
                "source": "Yahoo Finance"}
    rows = []
    for sym, name, fmt in [("%5EGSPC", "S&P 500", "{:,.0f}"), ("%5ENDX", "Nasdaq 100", "{:,.0f}"),
                           ("%5EN225", "Nikkei 225", "{:,.0f}"), ("GC%3DF", "Gold", "{:,.0f}"),
                           ("CL%3DF", "Oil WTI", "{:.2f}")]:
        try:
            rows.append(yahoo(sym, name, fmt)); print("market", rows[-1])
        except Exception as e:
            print(f"market {name} FAILED: {e}", file=sys.stderr)
    try:
        fx = json.loads(get("https://api.frankfurter.app/latest?from=USD&to=EUR,JPY"))
        rows.append({"name": "EUR / USD", "value": f"{1 / fx['rates']['EUR']:.4f}", "chg": "",
                     "up": True, "asof": fx["date"], "source": "ECB via Frankfurter"})
        rows.append({"name": "USD / JPY", "value": f"{fx['rates']['JPY']:.2f}", "chg": "",
                     "up": True, "asof": fx["date"], "source": "ECB via Frankfurter"})
    except Exception as e:
        print(f"market FX FAILED: {e}", file=sys.stderr)
    try:
        cg = json.loads(get("https://api.coingecko.com/api/v3/simple/price?ids=bitcoin&vs_currencies=usd&include_24hr_change=true"))["bitcoin"]
        rows.append({"name": "Bitcoin", "value": f"{cg['usd']:,.0f}",
                     "chg": f"{cg['usd_24h_change']:+.1f}% 24h", "up": cg["usd_24h_change"] >= 0,
                     "asof": "2026-12-05", "source": "CoinGecko"})
    except Exception as e:
        print(f"market BTC FAILED: {e}", file=sys.stderr)
    data["markets"] = rows

# ---------------------------------------------------------------- weather
CITIES = [
    ("Tokyo", 35.68, 139.69), ("Delhi", 28.61, 77.21), ("London", 51.51, -0.13),
    ("New York", 40.71, -74.01), ("Cairo", 30.04, 31.24), ("Sydney", -33.87, 151.21),
]
WC = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
      45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle", 55: "Drizzle",
      61: "Rain", 63: "Rain", 65: "Heavy rain", 71: "Snow", 73: "Snow",
      75: "Heavy snow", 80: "Showers", 81: "Showers", 82: "Showers",
      95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}
def build_weather(data):
    rows = []
    for name, la, lo in CITIES:
        try:
            u = (f"https://api.open-meteo.com/v1/forecast?latitude={la}&longitude={lo}"
                 "&daily=temperature_2m_max,temperature_2m_min,weather_code"
                 "&timezone=auto&start_date=2026-12-05&end_date=2026-12-05")
            d = json.loads(get(u))["daily"]
            rows.append({"city": name,
                         "hi": round(d["temperature_2m_max"][0]),
                         "lo": round(d["temperature_2m_min"][0]),
                         "cond": WC.get(d["weather_code"][0], "—"),
                         "source": "Open-Meteo"})
            print(f"weather {name}: {rows[-1]}")
        except Exception as e:
            print(f"weather {name} FAILED: {e}", file=sys.stderr)
    data["weather"] = rows

# ---------------------------------------------------------------- fonts
def build_fonts():
    from PIL import Image, ImageDraw, ImageFont
    import subprocess
    def font_path(spec):
        out = subprocess.run(["fc-match", "-f", "%{file}", spec],
                             capture_output=True, text=True).stdout.strip()
        return out
    paths = {
        "reg": font_path("DejaVu Sans"),
        "bold": font_path("DejaVu Sans:bold"),
    }
    print("fonts:", paths)
    sizes = [11, 12, 13, 15, 17, 20, 24, 30, 44, 60]
    chars = [chr(c) for c in range(32, 127)] + list("–—''""•·°↑↓£€×→…")
    cells = {}   # key -> {char: [x,y,w,h,adv]}
    atlas_w = 2048
    x = y = 0; row_h = 0
    placements = []  # (key, char, px, py, font, adv, lh)
    fonts = {}
    for weight, path in paths.items():
        for size in sizes:
            f = ImageFont.truetype(path, size)
            fonts[(weight, size)] = f
            asc, desc = f.getmetrics()
            lh = asc + desc
            for ch in chars:
                adv = int(math.ceil(f.getlength(ch))) or 1
                w = adv + 2
                if x + w > atlas_w:
                    x = 0; y += row_h; row_h = 0
                placements.append((f"{weight}{size}", ch, x, y, f, adv, lh))
                row_h = max(row_h, lh)
                x += w
    atlas_h = y + row_h
    from PIL import Image as PImage
    atlas = PImage.new("L", (atlas_w, atlas_h), 0)
    dr = ImageDraw.Draw(atlas)
    meta = {}
    for key, ch, px, py, f, adv, lh in placements:
        dr.text((px + 1, py), ch, font=f, fill=255)
        meta.setdefault(key, {})[ch] = [px, py, adv + 2, lh, adv]
    blob = zlib.compress(atlas.tobytes(), 9)
    with open(os.path.join(A, "fonts.zraw"), "wb") as fo:
        fo.write(blob)
    with open(os.path.join(A, "fonts.json"), "w") as fo:
        json.dump({"w": atlas_w, "h": atlas_h, "glyphs": meta}, fo, separators=(",", ":"))
    print(f"fonts: atlas {atlas_w}x{atlas_h}, zraw {len(blob)} bytes, {len(meta)} styles")

def main():
    with open(os.path.join(A, "data.json"), encoding="utf-8") as f:
        data = json.load(f)
    build_map()
    build_photos(data)
    build_markets(data)
    build_weather(data)
    build_fonts()
    with open(os.path.join(A, "data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)
    print("data.json updated")

if __name__ == "__main__":
    main()
