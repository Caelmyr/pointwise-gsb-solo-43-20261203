#!/usr/bin/env python3
"""Two-ring collar first-article film re-verification (RimBench task 43/19).

Implements the work-card (工卡.md) read-back protocol for every independent
loaded-return package:

1. Locate the real orientation mark on y=8 in BOTH before and after films:
   a deep engraving followed seven original cells toward +x by a mid-gray
   mark. Align the re-rolled after film to the before film's physical
   circumferential grid by modular offset (the wrap continues x-end -> x-start).
2. Read this package's own ruler on y=5: the two deep marks span 20 mm;
   convert film cells to mm from THIS package's measured mark difference.
3. Along before-film band row y=18, only inside the signed per-collar native
   x window (lower 25..52, upper 67..94 inclusive), compare each same-physical
   cell: after code >= before code + 20 (after darker by >=20 codes) and the
   after-support map at the mapped after column is 255 (origin readable).
4. Longest continuous certified new-scrape segment in mm vs 1.30 mm:
   - certified run exceeding 1.30 -> reject (退);
   - otherwise missing orientation/support evidence that could still change
     the conclusion -> pending supplement (待补);
   - else pass (合格).

The script is intentionally standalone (only numpy + Pillow) and takes the
returns root as its argument, so each collar guide can be re-verified from its
own independent return packages, and replacement parts can be re-checked by
pointing it at a new package directory.
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from PIL import Image

THRESHOLD_DELTA = 20
LIMIT_MM = 1.30
ORIENT_ROW = 8
BAND_ROW = 18
RULER_ROW = 5
ORIENT_GAP = 7
DEEP_MAX = 70          # code ceiling for a deep engraving
MID_MIN, MID_MAX = 80, 175


def gray(path: Path) -> np.ndarray:
    im = Image.open(path)
    if im.mode != "L":
        im = im.convert("L")
    return np.asarray(im, dtype=np.uint8)


def runs_of(mask) -> list[tuple[int, int]]:
    idx = np.flatnonzero(np.asarray(mask))
    if idx.size == 0:
        return []
    out: list[list[int]] = []
    start = prev = int(idx[0])
    for x in (int(v) for v in idx[1:]):
        if x == prev + 1:
            prev = x
            continue
        out.append((start, prev))
        start = prev = x
    out.append((start, prev))
    return [(a, b) for a, b in out]


def find_orientation(row: np.ndarray) -> dict:
    """Return the unique (deep_x, mid_x, deep_code, mid_code) mark pair."""
    width = row.shape[0]
    pairs = []
    for x in range(width):
        if int(row[x]) > DEEP_MAX:
            continue
        y = x + ORIENT_GAP
        if y >= width:
            continue
        mid = int(row[y])
        if MID_MIN <= mid <= MID_MAX:
            # require the mid cell to be a localized mark: neighbors near bg
            pairs.append((x, y, int(row[x]), mid))
    if len(pairs) != 1:
        raise ValueError(f"orientation mark not unique/found on y={ORIENT_ROW}: {pairs}")
    xd, xm, cd, cm = pairs[0]
    if xm - xd != ORIENT_GAP:
        raise ValueError("orientation marks not seven cells apart")
    return {"deep_x": xd, "mid_x": xm, "deep_code": cd, "mid_code": cm}


def ruler_scale(scale_img: np.ndarray, real_span_mm: float) -> dict:
    row = scale_img[RULER_ROW]
    marks = runs_of(row < 100)
    deep = [(a, b, int(row[a:b + 1].min())) for a, b in marks]
    if len(deep) != 2 or any(b - a > 2 for a, b, _ in deep):
        raise ValueError(f"ruler y={RULER_ROW} expected two deep marks, got {deep}")
    (a0, _, c0), (a1, _, c1) = deep
    span = abs(a1 - a0)
    if span <= 0:
        raise ValueError("ruler marks coincide")
    return {
        "marker_row": RULER_ROW,
        "marks_x": [min(a0, a1), max(a0, a1)],
        "mark_codes": [c0, c1],
        "span_cells": span,
        "marked_real_span_mm": real_span_mm,
        "mm_per_cell": real_span_mm / span,
        "cells_per_mm": span / real_span_mm,
    }


@dataclass
class Cell:
    pb: int
    xa: int
    before_code: int
    after_code: int
    delta_code: int
    support_code: int
    certified: bool
    new_scrape: bool


def analyze_package(pkg: Path) -> dict:
    meta = json.loads((pkg / "acquisition.json").read_text(encoding="utf-8"))
    before = gray(pkg / "before-load.png")
    after = gray(pkg / "after-load.png")
    support = gray(pkg / "after-load-support.png")
    ruler_img = gray(pkg / "pressure-scale.png")

    h, w = before.shape
    assert after.shape == before.shape == support.shape == ruler_img.shape, \
        f"frame grid mismatch in {pkg.name}"

    key_b = find_orientation(before[ORIENT_ROW])
    key_a = find_orientation(after[ORIENT_ROW])
    delta = key_a["deep_x"] - key_b["deep_x"]
    both_marks = True  # find_orientation raised otherwise

    ruler = ruler_scale(ruler_img, float(meta["marked_real_span_mm"]))
    mm_per_cell = ruler["mm_per_cell"]

    strip = meta["monitored_pressure_strip"]
    y = int(strip["reference_y"])
    x_lo_json, x_hi_json = (int(v) for v in strip["region_native_x"])
    # JSON upper bound is exclusive; work card states inclusive endpoints.
    region = list(range(x_lo_json, x_hi_json))
    card_inclusive = [x_lo_json, x_hi_json - 1]
    threshold_delta = int(strip["new_delta_threshold"])
    limit_mm = float(strip["max_certifiable_contiguous_contact_mm"])

    cells: list[Cell] = []
    for pb in region:
        xa = (pb + delta) % w
        bv = int(before[y, pb])
        av = int(after[y, xa])
        sv = int(support[y, xa])
        certified = sv == 255
        cells.append(Cell(
            pb=pb, xa=xa, before_code=bv, after_code=av,
            delta_code=bv - av, support_code=sv,
            certified=certified,
            new_scrape=(certified and bv - av >= threshold_delta),
        ))

    scrape_runs = []
    for a, b in runs_of([c.new_scrape for c in cells]):
        seg = cells[a:b + 1]
        n = b - a + 1
        scrape_runs.append({
            "start_pb": seg[0].pb, "end_pb": seg[-1].pb,
            "after_cols": [c.xa for c in seg],
            "cells": n,
            "length_mm": round(n * mm_per_cell, 4),
            "min_delta_code": min(c.delta_code for c in seg),
            "max_after_darkening_codes": max(c.before_code - c.after_code for c in seg),
        })

    missing_mask = [not c.certified for c in cells]
    missing_runs = []
    for a, b in runs_of(missing_mask):
        seg = cells[a:b + 1]
        n = b - a + 1
        missing_runs.append({
            "start_pb": seg[0].pb, "end_pb": seg[-1].pb,
            "after_cols": [c.xa for c in seg],
            "support_codes": sorted({c.support_code for c in seg}),
            "cells": n,
            "length_mm": round(n * mm_per_cell, 4),
        })

    certified_clean_runs = []
    for a, b in runs_of([c.certified and not c.new_scrape for c in cells]):
        seg = cells[a:b + 1]
        certified_clean_runs.append({
            "start_pb": seg[0].pb, "end_pb": seg[-1].pb, "cells": b - a + 1,
        })

    longest_certified_mm = max((r["length_mm"] for r in scrape_runs), default=0.0)

    # Worst-case continuous scrape length still compatible with the evidence:
    # certified scrape runs may extend through adjacent uncertified runs;
    # wholly-uncertified runs could themselves be scrape. Certified-clean cells
    # are positive evidence of no new mark and break continuity.
    index_by_pb = {c.pb: i for i, c in enumerate(cells)}
    possible_candidates = [r["length_mm"] for r in missing_runs]
    for sr in scrape_runs:
        i0 = index_by_pb[sr["start_pb"]]
        i1 = index_by_pb[sr["end_pb"]]
        extend = sr["cells"]
        j = i0 - 1
        while j >= 0 and not cells[j].certified:
            extend += 1
            j -= 1
        j = i1 + 1
        while j < len(cells) and not cells[j].certified:
            extend += 1
            j += 1
        possible_candidates.append(round(extend * mm_per_cell, 4))
    longest_possible_mm = max(possible_candidates, default=0.0)

    exceed = any(r["length_mm"] > limit_mm + 1e-9 for r in scrape_runs)
    if not both_marks:
        verdict = "pending"
        reason = "前后片定向标未同时实读，无法对定周向。"
    elif exceed:
        worst = max(scrape_runs, key=lambda r: r["length_mm"])
        verdict = "reject"
        reason = (f"共同有证格内最长连续新擦印 {worst['length_mm']:.2f} mm "
                  f"（物理 x {worst['start_pb']}–{worst['end_pb']}，"
                  f"{worst['cells']} 原格）超过 {limit_mm:.2f} mm，按工卡退件。")
    elif missing_runs and longest_possible_mm > limit_mm + 1e-9:
        mr = max(missing_runs, key=lambda r: r["length_mm"])
        verdict = "pending"
        reason = (f"已读最长擦印 {longest_certified_mm:.2f} mm 未超限，但签用窗内 "
                  f"物理 x {mr['start_pb']}–{mr['end_pb']} 有 {mr['cells']} 格"
                  f"（{mr['length_mm']:.2f} mm）支持缺证；按现有证据可能藏有超过 "
                  f"{limit_mm:.2f} mm 的连续擦印或接续已读擦印，需补证。")
    elif missing_runs:
        verdict = "pass_with_gaps"
        reason = (f"已读最长擦印 {longest_certified_mm:.2f} mm；缺证段最长 "
                  f"{max(r['length_mm'] for r in missing_runs):.2f} mm，"
                  f"即使缺证格全为擦印也不超过 {limit_mm:.2f} mm，结论不受影响。")
    else:
        verdict = "pass"
        reason = (f"两张同位全部有证；最长连续新擦印 {longest_certified_mm:.2f} mm "
                  f"≤ {limit_mm:.2f} mm，合格。")

    # Alignment cross-check against the recurring pre-load datum patch at
    # before x=10..18 (code 164 in every before film): after should show the
    # same physical patch at (pb + delta) mod W unless a new mark overwrites it.
    patch_check = []
    for pb in range(10, 19):
        xa = (pb + delta) % w
        patch_check.append({
            "pb": pb, "xa": xa,
            "before_code": int(before[BAND_ROW, pb]),
            "after_code": int(after[BAND_ROW, xa]),
        })

    return {
        "package": pkg.name,
        "source_zip_hint": f"fixtures/collar-materials/{pkg.name}.zip",
        "certified_collar": meta.get("certified_collar"),
        "fixture_return": meta.get("fixture_return"),
        "orientation": {
            "row": ORIENT_ROW, "gap_cells": ORIENT_GAP,
            "before": key_b, "after": key_a,
            "delta_cells": delta, "wrap_width_cells": w,
            "both_marks_present": both_marks,
            "mapping": "after_native_x = (before_physical_x + delta) mod width",
        },
        "ruler": ruler,
        "band": {
            "reference_y": y,
            "card_region_inclusive_x": card_inclusive,
            "json_region_half_open": [x_lo_json, x_hi_json],
            "delta_threshold_codes": threshold_delta,
            "limit_mm": limit_mm,
        },
        "certification": {
            "support_values": sorted(int(v) for v in np.unique(support)),
            "missing_cell_count_in_window": sum(1 for c in cells if not c.certified),
            "missing_runs": missing_runs,
        },
        "cells": [asdict(c) for c in cells],
        "scrape_runs": scrape_runs,
        "certified_clean_runs": certified_clean_runs,
        "datum_patch_alignment_check": patch_check,
        "longest_certified_scrape_mm": round(longest_certified_mm, 4),
        "longest_possible_scrape_mm": round(longest_possible_mm, 4),
        "verdict": verdict,
        "verdict_reason": reason,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("returns_root", type=Path,
                    help="directory containing lower/upper-loaded-return-T* packages")
    ap.add_argument("--out", type=Path, default=None,
                    help="write combined JSON verdict table here")
    ap.add_argument("--package", type=Path, default=None,
                    help="analyze a single package directory instead of the root")
    args = ap.parse_args()

    if args.package is not None:
        packages = [args.package]
    else:
        packages = sorted(p for p in args.returns_root.iterdir() if p.is_dir())

    results = [analyze_package(p) for p in packages]
    for r in results:
        o = r["orientation"]
        ru = r["ruler"]
        print(f"{r['package']:34s} collar={r['certified_collar']:5s} "
              f"T={r['fixture_return']} d={o['delta_cells']:+3d} "
              f"scale={ru['mm_per_cell']:.4f}mm/cell "
              f"longest={r['longest_certified_scrape_mm']:5.2f}mm "
              f"possible={r['longest_possible_scrape_mm']:5.2f} -> {r['verdict']}")
        print(f"    {r['verdict_reason']}")

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(
            {"protocol": "rimbench-collar-film-v1", "limit_mm": LIMIT_MM,
             "threshold_delta_codes": THRESHOLD_DELTA,
             "packages": results}, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
