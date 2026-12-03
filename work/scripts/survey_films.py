#!/usr/bin/env python3
"""Survey all collar return packages: orientation keys, ruler spans, support."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

RET = Path("/workspace/work/extracted/returns")


def gray(p: Path) -> np.ndarray:
    return np.asarray(Image.open(p).convert("L"), dtype=np.uint8)


def find_key(row: np.ndarray):
    """Find (deep_x, mid_x) orientation pair: darkest cell + mid cell +7."""
    h = row.shape[0]
    candidates = []
    for x in range(h):
        if row[x] < 60:  # deep engraving
            y = x + 7
            if y < h and 80 <= row[y] <= 170:  # mid-gray mark seven cells on
                candidates.append((x, y, int(row[x]), int(row[y])))
    return candidates


def deep_marks(row: np.ndarray, thresh=80):
    idx = np.where(row < thresh)[0]
    runs = []
    for x in idx:
        if runs and x <= runs[-1][1] + 1:
            runs[-1][1] = x
        else:
            runs.append([int(x), int(x)])
    return [(a, b, int(row[a:b + 1].min())) for a, b in runs]


for pkg in sorted(RET.iterdir()):
    if not pkg.is_dir():
        continue
    meta = json.loads((pkg / "acquisition.json").read_text())
    print(f"\n######## {pkg.name}  certified={meta['certified_collar']} "
          f"ret={meta['fixture_return']}")
    before = gray(pkg / "before-load.png")
    after = gray(pkg / "after-load.png")
    supp = gray(pkg / "after-load-support.png")
    scale = gray(pkg / "pressure-scale.png")
    print(f"  shapes before={before.shape} after={after.shape} "
          f"support={supp.shape} scale={scale.shape}")
    for label, a in (("before", before), ("after", after)):
        y8 = a[8]
        print(f"  {label} y8 key candidates: {find_key(y8)}")
        # all distinct levels on y=8
        print(f"  {label} y8 levels: " + " ".join(
            f"x{x}:{int(y8[x])}" for x in range(a.shape[1]) if y8[x] != 216 and y8[x] != 226))
    print(f"  scale y5 deep marks: {deep_marks(scale[5])}")
    print(f"  scale y5 full non-bg: " + " ".join(
        f"x{x}:{int(scale[5][x])}" for x in range(scale.shape[1])
        if scale[5][x] != 226))
    z = np.where(supp == 0)
    if len(z[0]):
        ys = sorted(set(int(v) for v in z[0]))
        xs = sorted(set(int(v) for v in z[1]))
        print(f"  support ZERO cells: n={len(z[0])} rows={ys} cols={xs}")
        for y in ys:
            rowx = [int(x) for x in np.where(supp[y] == 0)[0]]
            # runs
            runs = []
            for x in rowx:
                if runs and x <= runs[-1][1] + 1:
                    runs[-1][1] = x
                else:
                    runs.append([x, x])
            print(f"    support y={y} zero runs: {runs}")
    else:
        print("  support: all 255 (full certification)")
    print("  before y18 non-bg: " + " ".join(
        f"x{x}:{int(before[18][x])}" for x in range(before.shape[1])
        if before[18][x] != 216))
    print("  after  y18 non-bg: " + " ".join(
        f"x{x}:{int(after[18][x])}" for x in range(after.shape[1])
        if after[18][x] != 216))
