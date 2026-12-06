[![news-image-20261205 on make.fun](https://make.fun/badge/news-image-20261205.svg)](https://make.fun/bounty/news-image-20261205)
[![rank](https://make.fun/badge/news-image-20261205/cyi122/news-image-20261205/rank.svg)](https://make.fun/bounty/news-image-20261205)
[![reward](https://make.fun/badge/news-image-20261205/cyi122/news-image-20261205/reward.svg)](https://make.fun/bounty/news-image-20261205)

# One Day in One Image — the world news of Saturday 5 December 2026

A Python program that sums up one day of world news in a single 1024×1024
image: 21 dated, sourced stories from 5 December 2026 — three headline
stories with real news photos, 18 briefs across every continent, a hand-drawn
world map with a marker for each story, a markets panel and a six-city
weather strip.

## How it works

- `main.py` (Python 3.13, standard library only) renders the image entirely
  offline from the data files in `assets/` — the day's stories, market figures
  and weather were gathered and verified when the entry was built, then frozen
  into `assets/` so the program itself needs no network.
- Rendering is fully deterministic: run it twice and it writes byte-identical
  output to `/output/entry.png` (or to `$MAKEFUN_OUTPUT_DIR/entry.png`).
- The PNG encoder, the map projection and the text layout are all hand-rolled
  on top of `zlib`/`struct` — no third-party packages, nothing to install.

## Run it

```sh
mkdir -p out && MAKEFUN_OUTPUT_DIR=out python3 main.py
# writes out/entry.png (1024×1024, ~236 KB)
```

Built for the make.fun competition
[“Sum up 5 December's world news in one image”](https://make.fun/bounty/news-image-20261205).
