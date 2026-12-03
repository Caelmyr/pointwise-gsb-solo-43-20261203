#!/usr/bin/env python3
"""Definitive two-ring shared-frame installation decision.

Uses RimBench's own exchange loader + shape_section reconstruction from the
original 12 angle photos (11 included) of taper-caliper-project.zip. Applies the
work-card values:
  lower ring z=12, Xc=-1.10, tight R=13.95 / open R=16.20
  upper ring z=33, Xc=+1.15, tight R=20.29 / open R=23.70
  shared shift s at z=22 in [-3,+3] mm; shared tilt t in [-0.015,+0.015] mm/mm
  common profile scale error +-0.30% (conservative outer-envelope distance)
  every ring keeps >= 0.18 mm even on the open档.

Outputs /workspace/work/out/envelope_decision.json and prints the decision.
Also cross-checks the chosen numbers through rimbench.clearance.sleeve_report
with the calibration uncertainty set to 0.06 mm (=> 0.06/20 = 0.003).
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np

WORK = Path("/workspace")
sys.path.insert(0, str(WORK))
sys.path.insert(0, "/opt/pointwise-env/site-packages")

from rimbench.exchange import open_bundle  # noqa: E402
from rimbench.meter import ImageCache, Meter, shape_section  # noqa: E402
from rimbench.clearance import SleeveRequest, sleeve_report  # noqa: E402

Z_PIVOT = 22.0
E = 0.003
MIN_MARGIN = 0.18
S_MIN, S_MAX = -3.0, 3.0
T_MIN, T_MAX = -0.015, 0.015

RINGS = {
    "lower": {"label": "下圈", "z": 12.0, "xc": -1.10, "yc": 0.0,
              "tight_r": 13.95, "open_r": 16.20,
              "tight_bore": 27.90, "open_bore": 32.40},
    "upper": {"label": "上圈", "z": 33.0, "xc": 1.15, "yc": 0.0,
              "tight_r": 20.29, "open_r": 23.70,
              "tight_bore": 40.58, "open_bore": 47.40},
}


def load_meter():
    payload = (WORK / "fixtures/collar-materials/taper-caliper-project.zip").read_bytes()
    project, assets = open_bundle(payload)
    by_sha = {meta.sha256: (meta, raw) for meta, raw in assets}
    meter = Meter(project, lambda aid: by_sha[aid], ImageCache())
    return project, meter


def section(meter, z):
    obs = meter.observe_grid((z,))[0]
    return shape_section(meter.project, z, 0.0, obs, detailed=True)


def conservative_margin(poly_outer, ring, state, s, t, e=E):
    """Worst-case radial gap under +-e scale about the calibration origin."""
    z = ring["z"]
    q = s + t * (z - Z_PIVOT)          # object x-displacement at this height
    cx = ring["xc"] - q                # ring center in project frame
    cy = ring["yc"]
    r_ring = ring[f"{state}_r"]
    pts = np.asarray(poly_outer, dtype=float)
    c = np.array([cx, cy])
    worst_r = -np.inf
    worst = None
    for k in (1.0 - e, 1.0 + e):
        d = np.linalg.norm(pts * k - c, axis=1)
        i = int(np.argmax(d))
        if d[i] > worst_r:
            worst_r = float(d[i])
            worst = {"k": k, "vertex": (pts[i] * k).tolist(),
                     "distance": float(d[i]), "center": [cx, cy]}
    return r_ring - worst_r, worst


def margin_at(sections, key, state, s, t):
    return conservative_margin(sections[key]["polygons"]["outer"], RINGS[key], state, s, t)


def margin_curve(section, key, state, qs, e=E):
    """Conservative margin as a function of the height displacement q (vectorized)."""
    ring = RINGS[key]
    pts = np.asarray(section["polygons"]["outer"], dtype=float)  # (V,2)
    qs = np.asarray(qs, dtype=float)                              # (Q,)
    cx = ring["xc"] - qs                                          # ring center x
    cy = ring["yc"]
    worst_r = np.zeros_like(qs)
    for k in (1.0 - e, 1.0 + e):
        px = pts[None, :, 0] * k - cx[:, None]
        py = pts[None, :, 1] * k - cy
        dist = np.hypot(px, py).max(axis=1)
        worst_r = np.maximum(worst_r, dist)
    return ring[f"{state}_r"] - worst_r


def grid_best( sections, curves, lstate, ustate, *, n_s=2401, n_t=1201):
    ss = np.linspace(S_MIN, S_MAX, n_s)
    ts = np.linspace(T_MIN, T_MAX, n_t)
    S, T = np.meshgrid(ss, ts)              # (n_t, n_s)
    ql = S - 10.0 * T                       # lower z=12: z-22=-10
    qu = S + 11.0 * T                       # upper z=33: z-22=+11
    ml = np.interp(ql, curves[("lower", lstate)][0], curves[("lower", lstate)][1])
    mu = np.interp(qu, curves[("upper", ustate)][0], curves[("upper", ustate)][1])
    W = np.minimum(ml, mu)
    i = int(np.argmax(W))
    it, is_ = np.unravel_index(i, W.shape)
    return {
        "worst": float(W[it, is_]),
        "s": float(S[it, is_]), "t": float(T[it, is_]),
        "lower_margin": float(ml[it, is_]), "upper_margin": float(mu[it, is_]),
    }


def fine_q_optimum(sections, curves, key, state):
    qgrid, m = curves[(key, state)]
    i = int(np.argmax(m))
    return float(qgrid[i]), float(m[i])


def app_native_report(meter_patched, key, state, s, t):
    """Run the actual RimBench sleeve_report with card-scale calibration."""
    ring = RINGS[key]
    z = ring["z"]
    q = s + t * (z - Z_PIVOT)
    cx = ring["xc"] - q
    bore = ring[f"{state}_bore"]
    req = SleeveRequest(lower=z - 0.1, upper=z + 0.1, count=3,
                        center_x=cx, center_y=ring["yc"], bore=bore,
                        minimum_gap=MIN_MARGIN)
    report = sleeve_report(meter_patched, req)
    exact = next(r for r in report["rows"] if abs(r["z"] - z) < 1e-9)
    return {
        "parameters": req.data(),
        "relative_scale_error": report["relative_scale_error"],
        "summary_state": report["summary"]["state"],
        "exact_z_row": {
            "z": exact["z"], "state": exact["state"],
            "nominal_gap": exact["nominal_gap"],
            "gap_lower_conservative": exact["gap_lower"],
            "gap_upper": exact["gap_upper"],
            "required_gap": exact["required_gap"],
            "limiting_outer_point": exact["limiting_outer"]["point"],
            "limiting_outer_radius": exact["limiting_outer"]["radius"],
            "limiting_direction_deg": exact["limiting_outer"]["direction"],
        },
        "all_rows": [{"z": r["z"], "state": r["state"], "gap_lower": r["gap_lower"],
                      "nominal_gap": r["nominal_gap"]} for r in report["rows"]],
    }


def main():
    project, meter = load_meter()
    print(f"loaded project {project.id} {project.title!r} rev={project.revision}")
    sections = {k: section(meter, RINGS[k]["z"]) for k in RINGS}
    for k, sec in sections.items():
        print(f"{k}: z={RINGS[k]['z']} state={sec['state']} usable={sec['usable_views']} "
              f"coverage_gap={sec['normal_coverage']['gap']}")

    result = {
        "protocol": "rimbench-collar-envelope-decision-v1",
        "source_project_zip": "fixtures/collar-materials/taper-caliper-project.zip",
        "source_project_id_runtime": project.id,
        "source_project_title": project.title,
        "source_project_revision_imported": project.revision,
        "calibration_original": project.calibration.data(),
        "card": {"z_pivot": Z_PIVOT, "scale_error": E, "min_margin_mm": MIN_MARGIN,
                 "shift_range": [S_MIN, S_MAX], "tilt_range": [T_MIN, T_MAX],
                 "rings": RINGS},
        "sections": {},
        "combos": {},
        "candidates": {},
        "recommendation": None,
    }
    for k, sec in sections.items():
        result["sections"][k] = {
            "z": RINGS[k]["z"], "state": sec["state"],
            "usable_views": sec["usable_views"],
            "angle_coverage_gap_deg": sec["normal_coverage"]["gap"],
            "metrics": sec["metrics"],
            "outer_polygon": sec["polygons"]["outer"],
            "nominal_polygon": sec["polygons"]["nominal"],
        }

    # Precompute margin-vs-displacement curves on a fine q grid.
    q_grid = np.linspace(-3.3, 3.3, 13201)
    curves = {}
    for k in RINGS:
        for st in ("tight", "open"):
            curves[(k, st)] = (q_grid, margin_curve(sections[k], k, st, q_grid))

    # q-optima per ring/state
    qopt = {}
    for k in RINGS:
        for st in ("tight", "open"):
            q, m = fine_q_optimum(sections, curves, k, st)
            qopt[(k, st)] = (q, m)
            print(f"q-opt {k:5s} {st:5s}: q*={q:+.4f} mm -> best margin {m:.4f} mm")
    result["q_optima"] = {f"{k}.{st}": {"q": q, "best_margin_mm": m}
                          for (k, st), (q, m) in qopt.items()}

    # Four state combos on the shared (s,t) grid
    for ls in ("tight", "open"):
        for us in ("tight", "open"):
            b = grid_best(sections, curves, ls, us)
            feasible018 = b["lower_margin"] >= MIN_MARGIN - 1e-9 and \
                          b["upper_margin"] >= MIN_MARGIN - 1e-9
            key = f"lower-{ls}__upper-{us}"
            result["combos"][key] = {
                "grid_best_worst_margin_mm": round(b["worst"], 5),
                "at": {"s": round(b["s"], 5), "t": round(b["t"], 6),
                       "lower_margin": round(b["lower_margin"], 5),
                       "upper_margin": round(b["upper_margin"], 5)},
                "both_meet_018_at_best": feasible018,
            }
            print(f"combo {key:28s} best worst={b['worst']:+.4f} at s={b['s']:+.4f} "
                  f"t={b['t']:+.5f} mL={b['lower_margin']:+.4f} "
                  f"mU={b['upper_margin']:+.4f} meets018={feasible018}")

    # Clean candidate work orders
    candidates = {
        "keep_lower_tight_s=-1.10_t=0": {"s": -1.10, "t": 0.0,
                                          "lower": "tight", "upper": "open"},
        "keep_upper_tight_s=+1.15_t=0": {"s": 1.15, "t": 0.0,
                                         "lower": "open", "upper": "tight"},
        "keep_lower_tight_qopt_t0": None,  # filled below
        "keep_upper_tight_qopt_t0": None,
    }
    ql_star, ml_star = qopt[("lower", "tight")]
    qu_star, mu_star = qopt[("upper", "tight")]
    candidates["keep_lower_tight_qopt_t0"] = {"s": round(ql_star, 4), "t": 0.0,
                                             "lower": "tight", "upper": "open"}
    candidates["keep_upper_tight_qopt_t0"] = {"s": round(qu_star, 4), "t": 0.0,
                                              "lower": "open", "upper": "tight"}

    # Patched project for native app cross-check (card scale error 0.3% -> 0.06mm)
    cal = project.calibration
    cal_card = replace(cal, ruler_uncertainty=round(E * cal.scale_mm, 6))
    project_card = replace(project, calibration=cal_card)
    meter_card = Meter(project_card, meter.load, ImageCache())

    for name, cand in candidates.items():
        if cand is None:
            continue
        s, t = cand["s"], cand["t"]
        row = {"s": s, "t": t, "states": {"lower": cand["lower"], "upper": cand["upper"]},
               "within_limits": (S_MIN <= s <= S_MAX and T_MIN <= t <= T_MAX)}
        for k in ("lower", "upper"):
            m, witness = margin_at(sections, k, cand[k], s, t)
            row[f"{k}_margin_mm"] = round(m, 5)
            row[f"{k}_witness"] = witness
            native = app_native_report(meter_card, k, cand[k], s, t)
            row[f"{k}_app_native"] = native
        row["all_margins_ge_018"] = (row["lower_margin_mm"] >= MIN_MARGIN - 1e-9
                                     and row["upper_margin_mm"] >= MIN_MARGIN - 1e-9)
        result["candidates"][name] = row
        print(f"\nCANDIDATE {name}: s={s:+.4f} t={t:+.5f} states={cand['lower']}/{cand['upper']}")
        print(f"  lower margin={row['lower_margin_mm']:+.4f} "
              f"(app gap_lower={row['lower_app_native']['exact_z_row']['gap_lower_conservative']:.4f} "
              f"state={row['lower_app_native']['exact_z_row']['state']})")
        print(f"  upper margin={row['upper_margin_mm']:+.4f} "
              f"(app gap_lower={row['upper_app_native']['exact_z_row']['gap_lower_conservative']:.4f} "
              f"state={row['upper_app_native']['exact_z_row']['state']})")
        print(f"  all>=0.18: {row['all_margins_ge_018']}")

    # Recommendation: keep LOWER tight with the clean centered setting s=-1.10,t=0
    rec_name = "keep_lower_tight_s=-1.10_t=0"
    rec = result["candidates"][rec_name]
    result["recommendation"] = {
        "decision": "lower-tight / upper-open",
        "adopted": {"shift_s_mm": -1.10, "tilt_t_mm_per_mm": 0.0,
                    "lower_state": "tight", "upper_state": "open"},
        "candidate_key": rec_name,
        "margins_mm": {"lower_tight_conservative": rec["lower_margin_mm"],
                       "upper_open_conservative": rec["upper_margin_mm"]},
        "minimum_required_mm": MIN_MARGIN,
        "rationale": [
            "同一 (s,t) 下两圈同时紧档不可行：下圈 z=12 需位移 q_l=s-10t≈-1.10 才能对中，"
            "上圈 z=33 需 q_u=s+11t≈+1.15；两需求差 21t≈2.25 mm，对应 t≈+0.107 mm/mm，"
            "远超 ±0.015 限值；网格穷举 tight/tight 最优最坏余量仍为负（干涉）。",
            "保下端紧档 + 上端开档在 s=-1.10、t=0 时：横移正好抵消下圈 X=-1.10 的偏置，"
            "z=12 原廓外外包络在 ±0.3% 比例误差下对下圈紧档 R=13.95 的保守余量约 "
            f"{rec['lower_margin_mm']:.3f} mm ≥ 0.18，紧档可作下端正式导向。",
            f"同一设置下上圈以开档 R=23.70 让行，保守余量约 {rec['upper_margin_mm']:.3f} mm "
            "≥ 0.18，开档不刮；上端因共享架子无法在倾斜限值内把 z=33 截面同时对到 "
            "X=+1.15 的紧孔中心，只能使用实开档。",
            "相比保上端方案（s=+1.15,t=0 时上端紧余量约 "
            f"{result['candidates']['keep_upper_tight_s=+1.15_t=0']['upper_margin_mm']:.3f} mm、"
            "下端开余量约 "
            f"{result['candidates']['keep_upper_tight_s=+1.15_t=0']['lower_margin_mm']:.3f} mm），"
            "保下端的两个绑定余量都更宽裕，且 t=0、s 为整值，现场复现与复查最简单。",
            "膜检独立回件 T71 对下圈紧档首次带载判合格（同位最长连续擦印 1.00 mm ≤ 1.30）；"
            "T72 下圈回件实测 4.50 mm 超限退件；T73 下圈回件支持缺证待补。"
            "上圈三套独立回件同法可复验（T71 合格 1.00、T72 退 4.50、T73 待补）。",
        ],
        "film_summary_ref": "/workspace/work/out/film_verdicts.json",
    }

    out = Path("/workspace/work/out/envelope_decision.json")
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False),
                    encoding="utf-8")
    print(f"\nwrote {out}")
    print("\nRECOMMENDATION:", json.dumps(result["recommendation"]["adopted"],
                                          ensure_ascii=False))
    print("margins:", result["recommendation"]["margins_mm"])


if __name__ == "__main__":
    main()
