#!/usr/bin/env python3
"""Split film_verdicts.json into per-package records + CSV and render aligned
strip evidence PNGs (orientation rows and the y=18 band after circumferential
alignment, plus the remapped support map)."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

OUT = Path("/workspace/work/out")
VERDICTS = json.loads((OUT / "film_verdicts.json").read_text(encoding="utf-8"))
PKG_DIR = OUT / "film_verdicts"
STRIP_DIR = OUT / "aligned_strips"
PKG_DIR.mkdir(exist_ok=True)
STRIP_DIR.mkdir(exist_ok=True)
RET = Path("/workspace/work/extracted/returns")

# per-package JSON
for r in VERDICTS["packages"]:
    (PKG_DIR / f"{r['package']}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")

# CSV summary
csv_path = OUT / "film_verdicts.csv"
with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["回件包", "实关紧圈", "批次", "定向偏移Δ(原格)", "实尺跨度(原格)",
                "mm/原格", "签用前图x窗(含端)", "有证最长擦印(mm)",
                "可能最长(mm)", "限值(mm)", "判定", "判据"])
    for r in VERDICTS["packages"]:
        o, ru, b = r["orientation"], r["ruler"], r["band"]
        w.writerow([r["package"], r["certified_collar"], r["fixture_return"],
                    o["delta_cells"], ru["span_cells"], round(ru["mm_per_cell"], 4),
                    f"{b['card_region_inclusive_x'][0]}-{b['card_region_inclusive_x'][1]}",
                    r["longest_certified_scrape_mm"], r["longest_possible_scrape_mm"],
                    b["limit_mm"], r["verdict"], r["verdict_reason"]])
print("wrote", csv_path)

# aligned strip images
SCALE = 8
ROW_H = 40 * SCALE  # each source row is 1 px tall -> render as 1 source row? use rows of height SCALE
for r in VERDICTS["packages"]:
    pkg = RET / r["package"]
    before = np.asarray(Image.open(pkg / "before-load.png").convert("L"), dtype=np.uint8)
    after = np.asarray(Image.open(pkg / "after-load.png").convert("L"), dtype=np.uint8)
    supp = np.asarray(Image.open(pkg / "after-load-support.png").convert("L"), dtype=np.uint8)
    w = before.shape[1]
    delta = r["orientation"]["delta_cells"]
    y8, y18 = 8, 18

    aligned_after_band = np.array([after[y18, (pb + delta) % w] for pb in range(w)],
                                  dtype=np.uint8)
    aligned_support_band = np.array([supp[y18, (pb + delta) % w] for pb in range(w)],
                                    dtype=np.uint8)

    rows_img = [
        ("before y=8 orient", before[y8]),
        ("after  y=8 orient", after[y8]),
        ("before y=18 band", before[y18]),
        ("after  y=18 ALIGNED to before physical x", aligned_after_band),
        ("support y=18 ALIGNED (255 ok/0 missing)", aligned_support_band),
    ]
    label_h = 18
    canvas_w = w * SCALE + 230
    canvas_h = len(rows_img) * (SCALE + label_h + 6) + 10
    canvas = Image.new("RGB", (canvas_w, canvas_h), (245, 247, 246))
    draw = ImageDraw.Draw(canvas)
    y = 6
    for label, row in rows_img:
        draw.text((6, y + 2), f"{r['package']} | {r['verdict']} | {label}",
                  fill=(20, 40, 40))
        y += label_h
        strip = Image.fromarray(np.repeat(row[None, :], SCALE, axis=0), mode="L")
        strip = strip.resize((w * SCALE, SCALE), Image.NEAREST).convert("RGB")
        canvas.paste(strip, (230, y))
        # draw the signed window brackets on every band row
        lo, hi = r["band"]["card_region_inclusive_x"]
        draw.rectangle([230 + lo * SCALE, y - 1, 230 + (hi + 1) * SCALE - 1, y + SCALE],
                       outline=(0, 120, 200), width=1)
        y += SCALE + 6
    # mark scrape runs (red) and missing runs (orange) on the aligned after band row
    band_index = 3
    y0 = 6 + sum(label_h + SCALE + 6 for _ in range(band_index)) + label_h
    for sr in r["scrape_runs"]:
        draw.rectangle([230 + sr["start_pb"] * SCALE, y0 - 1,
                        230 + (sr["end_pb"] + 1) * SCALE - 1, y0 + SCALE],
                       outline=(220, 30, 30), width=2)
    for mr in r["certification"]["missing_runs"]:
        draw.rectangle([230 + mr["start_pb"] * SCALE, y0 - 1,
                        230 + (mr["end_pb"] + 1) * SCALE - 1, y0 + SCALE],
                       outline=(230, 150, 0), width=2)
    # mark orientation keys on y=8 rows
    for ri, key in ((0, r["orientation"]["before"]), (1, r["orientation"]["after"])):
        yy = 6 + sum(label_h + SCALE + 6 for _ in range(ri)) + label_h
        for x, col in ((key["deep_x"], (255, 0, 255)), (key["mid_x"], (0, 200, 255))):
            draw.rectangle([230 + x * SCALE, yy, 230 + (x + 1) * SCALE - 1, yy + SCALE - 1],
                           outline=col, width=2)
    out = STRIP_DIR / f"{r['package']}-aligned.png"
    canvas.save(out)
    print("wrote", out)
print("per-package JSON in", PKG_DIR)
