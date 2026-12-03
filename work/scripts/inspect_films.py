#!/usr/bin/env python3
"""Inspect RimBench collar film return PNGs: dimensions, rows, marks.

Reads only paths passed as arguments / discovered under the extracted returns
tree. Writes textual diagnostics to stdout and optional PNG enlargements.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image


def load_gray(path: Path) -> np.ndarray:
    im = Image.open(path)
    if im.mode != "L":
        im = im.convert("L")
    return np.asarray(im, dtype=np.uint8)


def row_profile(a: np.ndarray) -> None:
    h, w = a.shape
    print(f"  size={w}x{h} mode-gray min={a.min()} max={a.max()} "
          f"unique={len(np.unique(a))}")
    # per-row min/mean to locate feature rows
    for y in range(h):
        row = a[y]
        dark = np.where(row < 200)[0]
        if len(dark):
            runs = runs_of(dark)
            desc = ", ".join(f"x{l}-{r}(n{r-l+1},min{int(row[l:r+1].min())})"
                             for l, r in runs)
            print(f"  y={y:3d} dark(<200): {desc}")


def runs_of(idx) -> list[tuple[int, int]]:
    idx = list(idx)
    if not idx:
        return []
    out = []
    start = prev = idx[0]
    for x in idx[1:]:
        if x == prev + 1:
            prev = x
            continue
        out.append((start, prev))
        start = prev = x
    out.append((start, prev))
    return out


def dump_row(a: np.ndarray, y: int, lo: int = 0, hi: int | None = None) -> None:
    h, w = a.shape
    hi = w if hi is None else hi
    vals = a[y, lo:hi]
    print(f"  row y={y} x={lo}..{hi-1}:")
    # compact run-length encoding of levels
    parts = []
    start = lo
    prev = int(vals[0])
    for i, v in enumerate(vals[1:], start=lo + 1):
        v = int(v)
        if v != prev:
            parts.append(f"[{start}-{i-1}]={prev}")
            start = i
            prev = v
    parts.append(f"[{start}-{hi-1}]={prev}")
    print("   " + " ".join(parts))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("package", type=Path, help="return package directory")
    ap.add_argument("--dump-rows", default="5,8,18", help="comma rows to RLE dump")
    ap.add_argument("--enlarge", type=Path, default=None)
    args = ap.parse_args()

    pkg = args.package
    meta = json.loads((pkg / "acquisition.json").read_text())
    print(f"PACKAGE {pkg.name} certified={meta['certified_collar']} "
          f"return={meta['fixture_return']}")
    for name in ("before-load.png", "after-load.png",
                 "after-load-support.png", "pressure-scale.png"):
        p = pkg / name
        a = load_gray(p)
        print(f"== {name} ==")
        row_profile(a)
        for y in (int(x) for x in args.dump_rows.split(",")):
            if y < a.shape[0]:
                dump_row(a, y)
        if args.enlarge:
            scale = 12
            out = args.enlarge / f"{pkg.name}-{name.replace('.png','')}-x{scale}.png"
            Image.fromarray(a).resize((a.shape[1] * scale, a.shape[0] * scale),
                                      Image.NEAREST).save(out)
            print(f"  enlarged -> {out}")


if __name__ == "__main__":
    main()
