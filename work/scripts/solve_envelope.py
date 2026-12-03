#!/usr/bin/env python3
"""Explore collar envelope geometry for the two-ring work card.

Uses the RimBench package's own exchange loader + section reconstruction so the
contours come from the original angle photos / ruler / recipe exactly as the
workbench would compute them. Adds the work-card mandated +-0.3% common scale
error and the shared (shift, tilt) frame transform.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

WORK = Path("/workspace")
sys.path.insert(0, str(WORK))
sys.path.insert(0, "/opt/pointwise-env/site-packages")

from rimbench.exchange import open_bundle  # noqa: E402
from rimbench.meter import ImageCache, Meter, shape_section  # noqa: E402
from rimbench.domain import Project  # noqa: E402

Z_LOW = 12.0
Z_HIGH = 33.0
RING = {
    "lower": {"z": Z_LOW, "xc": -1.10, "y": 0.0, "tight": 13.95, "open": 16.2},
    "upper": {"z": Z_HIGH, "xc": 1.15, "y": 0.0, "tight": 20.29, "open": 23.7},
}
Z_PIVOT = 22.0
S_RANGE = (-3.0, 3.0)
T_RANGE = (-0.015, 0.015)
SCALE_E = 0.003
MIN_MARGIN = 0.18


def load_project(zip_path: Path):
    payload = zip_path.read_bytes()
    project, assets = open_bundle(payload)
    by_sha = {meta.sha256: (meta, raw) for meta, raw in assets}

    def load(asset_id):
        return by_sha[asset_id]

    meter = Meter(project, load, ImageCache())
    return project, meter


def section_at(meter: Meter, z: float):
    obs = meter.observe_grid((z,))[0]
    return shape_section(meter.project, z, 0.0, obs, detailed=True)


def worst_outer_radius(polygon, center_xy, e=SCALE_E):
    """Max distance from ring center to scale-error-expanded outer contour.

    Scale is applied about the calibration/origin frame exactly like
    rimbench.clearance.farthest_vertex, evaluated at both error endpoints for
    every outer vertex (convex in scale -> endpoint max).
    """
    pts = np.asarray(polygon, dtype=float)
    c = np.asarray(center_xy, dtype=float)
    worst = -np.inf
    worst_pt = None
    worst_k = None
    for k in (1.0 - e, 1.0 + e):
        scaled = pts * k
        d = np.linalg.norm(scaled - c, axis=1)
        i = int(np.argmax(d))
        if d[i] > worst:
            worst = float(d[i])
            worst_pt = scaled[i].tolist()
            worst_k = k
    return worst, worst_pt, worst_k


def margin_for(section, ring_key, s, t, radius):
    ring = RING[ring_key]
    z = ring["z"]
    dx = s + t * (z - Z_PIVOT)          # object displacement in project x
    cx_eff = ring["xc"] - dx            # ring center in project frame
    cy = ring["y"]
    r_out, pt, k = worst_outer_radius(section["polygons"]["outer"], (cx_eff, cy))
    return radius - r_out, r_out, (cx_eff, cy), pt, k


def main():
    zip_path = Path("/workspace/fixtures/collar-materials/taper-caliper-project.zip")
    project, meter = load_project(zip_path)
    print(f"project id={project.id} title={project.title!r} rev={project.revision} "
          f"frame={project.width}x{project.height} views={len(project.views)} "
          f"included={sum(v.included for v in project.views)}")
    cal = project.calibration
    print(f"calibration scale_px={cal.scale_px} scale_mm={cal.scale_mm} "
          f"ruler_unc={cal.ruler_uncertainty} -> app rel e={cal.ruler_uncertainty/cal.scale_mm:.5f}")

    sections = {}
    for key in ("lower", "upper"):
        z = RING[key]["z"]
        sec = section_at(meter, z)
        sections[key] = sec
        print(f"\n=== {key} z={z} state={sec['state']} usable={sec['usable_views']} "
              f"coverage_gap={sec['normal_coverage']['gap']:.2f} deg ===")
        m = sec["metrics"]
        print(f"  nominal metrics: width={m['width']:.4f} maxFeret={m['max_feret']:.4f} "
              f"minFeret={m['min_feret']:.4f} eqD={m['equivalent_diameter']:.4f} "
              f"area={m['area']:.2f}")
        nom = np.asarray(sec["polygons"]["nominal"])
        out = np.asarray(sec["polygons"]["outer"])
        inn = np.asarray(sec["polygons"]["inner"])
        print(f"  polygon vertices nominal={len(nom)} outer={len(out)} inner={len(inn)}")
        print(f"  nominal x range [{nom[:,0].min():.3f},{nom[:,0].max():.3f}] "
              f"y [{nom[:,1].min():.3f},{nom[:,1].max():.3f}]")
        print(f"  outer   x range [{out[:,0].min():.3f},{out[:,0].max():.3f}] "
              f"y [{out[:,1].min():.3f},{out[:,1].max():.3f}]")
        # radii about frame origin and about card ring centers at s=t=0
        for label, c in (("origin", (0, 0)),
                          (f"ring {key} card center", (RING[key]['xc'], 0))):
            for name, poly in (("nom", nom), ("out", out)):
                r = np.linalg.norm(poly - np.asarray(c), axis=1)
                print(f"  max {name} radius about {label} {c}: {r.max():.4f}")

    # Quick grid search over (s,t) for all four state combos
    print("\n=== grid search: worst min margin across two rings ===")
    ss = np.linspace(*S_RANGE, 601)
    ts = np.linspace(*T_RANGE, 121)
    for lstate in ("tight", "open"):
        for ustate in ("tight", "open"):
            best = (-1e9, None)
            for s in ss:
                for t in ts:
                    ml = margin_for(sections["lower"], "lower", s, t, RING["lower"][lstate])[0]
                    mu = margin_for(sections["upper"], "upper", s, t, RING["upper"][ustate])[0]
                    worst = min(ml, mu)
                    if worst > best[0]:
                        best = (worst, (s, t, ml, mu))
            s, t, ml, mu = best[1]
            print(f"lower={lstate:5s} upper={ustate:5s}: best worst-margin={best[0]:.4f} "
                  f"at s={s:.4f} t={t:.5f} | lower m={ml:.4f} upper m={mu:.4f}")

    # Can both be tight with >=0.18? find feasible region and best balanced
    print("\n=== tight/tight feasibility (margin>=0.18 both) ===")
    feasible = []
    for s in ss:
        for t in ts:
            ml = margin_for(sections["lower"], "lower", s, t, RING["lower"]["tight"])[0]
            mu = margin_for(sections["upper"], "upper", s, t, RING["upper"]["tight"])[0]
            if ml >= MIN_MARGIN - 1e-9 and mu >= MIN_MARGIN - 1e-9:
                feasible.append((min(ml, mu), s, t, ml, mu))
    print(f"feasible grid points: {len(feasible)}")
    if feasible:
        feasible.sort(reverse=True)
        for row in feasible[:10]:
            print(f"  worst={row[0]:.4f} s={row[1]:.4f} t={row[2]:.5f} ml={row[3]:.4f} mu={row[4]:.4f}")

    # Best for lower-tight + upper-open and upper-tight + lower-open
    for tight_key, open_key in (("lower", "upper"), ("upper", "lower")):
        print(f"\n=== keep {tight_key} TIGHT, {open_key} OPEN ===")
        best = (-1e9, None)
        for s in ss:
            for t in ts:
                mt = margin_for(sections[tight_key], tight_key, s, t,
                                 RING[tight_key]["tight"])[0]
                mo = margin_for(sections[open_key], open_key, s, t,
                                RING[open_key]["open"])[0]
                # require open ring also >=0.18; objective worst of the two
                worst = min(mt, mo)
                if worst > best[0]:
                    best = (worst, (s, t, mt, mo))
        w, (s, t, mt, mo) = best
        print(f"best worst={w:.4f} s={s:.4f} t={t:.5f} tight-m={mt:.4f} open-m={mo:.4f}")


if __name__ == "__main__":
    main()
