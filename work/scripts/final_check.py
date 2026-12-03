#!/usr/bin/env python3
"""Final acceptance check for the collar work-order package.

Cross-validates:
- work_order.json vs envelope_decision.json / film_verdicts.json / source hashes;
- the persisted RimBench SQLite store (project calibration basis, 7 audit records,
  3 notes) and the real Flask web layer via its test client (records + CSV export);
- every artifact path referenced by work_order.json exists.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

WORK = Path("/workspace")
sys.path.insert(0, str(WORK))
sys.path.insert(0, "/opt/pointwise-env/site-packages")

from rimbench.web import create_app  # noqa: E402

OUT = WORK / "work/out"
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = ""):
    checks.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name} {detail}")


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


wo = json.loads((OUT / "work_order.json").read_text(encoding="utf-8"))
dec = json.loads((OUT / "envelope_decision.json").read_text(encoding="utf-8"))
films = json.loads((OUT / "film_verdicts.json").read_text(encoding="utf-8"))
manifest = json.loads((OUT / "rimbench_records_manifest.json").read_text(encoding="utf-8"))

# --- decision consistency ---
ad = wo["installation_decision"]["adopted"]
check("adopted shift/tilt in limits",
      ad == {"shift_s_mm": -1.1, "tilt_t_mm_per_mm": 0.0,
             "lower_state": "tight", "upper_state": "open"}, str(ad))
cand = dec["candidates"]["keep_lower_tight_s=-1.10_t=0"]
check("adopted margins >=0.18 and match decision JSON",
      abs(wo["installation_decision"]["adopted_margins_conservative_mm"]["lower_tight"]
          - cand["lower_margin_mm"]) < 1e-9
      and abs(wo["installation_decision"]["adopted_margins_conservative_mm"]["upper_open"]
              - cand["upper_margin_mm"]) < 1e-9
      and cand["lower_margin_mm"] > 0.18 and cand["upper_margin_mm"] > 0.18,
      f"lower={cand['lower_margin_mm']} upper={cand['upper_margin_mm']}")
check("both-tight marked impossible with interference evidence",
      wo["installation_decision"]["both_tight_possible"] is False
      and dec["combos"]["lower-tight__upper-tight"]["grid_best_worst_margin_mm"] < 0)

# --- film expectations (ground-truth pattern encoded by the fixture generator) ---
expected = {
    "lower-loaded-return-T71": ("pass", 1.00, 20, 25, 52),
    "lower-loaded-return-T72": ("reject", 4.50, 32, 25, 52),
    "lower-loaded-return-T73": ("pending", 1.00, 15, 25, 52),
    "upper-loaded-return-T71": ("pass", 1.00, 20, 67, 94),
    "upper-loaded-return-T72": ("reject", 4.50, 32, 67, 94),
    "upper-loaded-return-T73": ("pending", 1.00, 15, 67, 94),
}
by_pkg = {p["package"]: p for p in films["packages"]}
for name, (verdict, longest, delta, x0, x1) in expected.items():
    p = by_pkg[name]
    ok = (p["verdict"] == verdict
          and abs(p["longest_certified_scrape_mm"] - longest) < 1e-9
          and p["orientation"]["delta_cells"] == delta
          and p["ruler"]["mm_per_cell"] == 0.25
          and p["band"]["card_region_inclusive_x"] == [x0, x1])
    check(f"film {name}", ok,
          f"verdict={p['verdict']} longest={p['longest_certified_scrape_mm']} d={p['orientation']['delta_cells']}")

# --- source hashes ---
for rel, recorded in [
    ("fixtures/collar-materials/工卡.md", wo["sources"]["work_card"]["sha256"]),
    ("fixtures/collar-materials/taper-caliper-project.zip",
     wo["sources"]["project_bundle"]["sha256"]),
]:
    check(f"hash {rel}", sha256(WORK / rel) == recorded)

# --- referenced artifact paths exist ---
missing = []
def walk_paths(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("record_file", "per_package_record", "aligned_evidence_png") and isinstance(v, str):
                if not (WORK / v).exists():
                    missing.append(v)
            else:
                walk_paths(v)
    elif isinstance(obj, list):
        for v in obj:
            walk_paths(v)
walk_paths(wo)
for extra in ["work/工单-两层导圈首件.md", "两层导圈首件工单.md",
              "work/out/膜检读膜记录.md", "work/out/film_verdicts.csv",
              "work/scripts/analyze_films.py", "work/scripts/reverify_returns.sh",
              "work/out/rimbench_records_list.json"]:
    if not (WORK / extra).exists():
        missing.append(extra)
check("all referenced artifact paths exist", not missing, f"missing={missing}")

# --- persisted SQLite store + real web layer ---
app = create_app(directory=str(WORK / ".rimbench"))
client = app.test_client()
r = client.get("/api/health")
check("health via app", r.status_code == 200 and r.get_json()["projects"] == 1, str(r.get_json()))

pid = manifest["project_id"]
r = client.get(f"/api/projects/{pid}")
proj = r.get_json()
note_authors = [n.get("author") for n in proj["notes"]]
check("imported project stored with card calibration and notes preserved+added",
      r.status_code == 200 and proj["calibration"]["ruler_uncertainty"] == 0.06
      and proj["calibration"]["scale_px"] == 110 and proj["calibration"]["scale_mm"] == 20
      and proj["revision"] == 4 and len(proj["notes"]) == 4
      and "样件资料" in note_authors
      and sum(a == "两层导圈工卡43-19" for a in note_authors) == 3,
      f"rev={proj['revision']} unc={proj['calibration']['ruler_uncertainty']} notes={note_authors}")

r = client.get(f"/api/projects/{pid}/inspection/records")
items = r.get_json()["items"]
check("seven audit records listed", r.status_code == 200 and len(items) == 7,
      f"n={len(items)} states={[i['state'] for i in items]}")

expected_ids = {rec["id"]: (rec["kind"], rec["summary_state"]) for rec in manifest["records"]}
got = {i["id"]: (i["kind"], i["state"]) for i in items}
check("manifest record ids/kinds/states match DB", got == expected_ids, "")

# adopted lower record full JSON + CSV export through the web layer
adopted_lower = "907e7dc3ec884082bb81082617060e7c"
r = client.get(f"/api/projects/{pid}/inspection/records/{adopted_lower}")
full = r.get_json()
row12 = next(x for x in full["result"]["rows"] if abs(x["z"] - 12.0) < 1e-9)
check("adopted lower record gap 0.3453 fits at e=0.003",
      r.status_code == 200 and full["result"]["relative_scale_error"] == 0.003
      and abs(row12["gap_lower"] - 0.3453) < 1e-3 and row12["state"] == "fits",
      f"gap={row12['gap_lower']:.4f}")
r = client.get(f"/api/projects/{pid}/inspection/records/{adopted_lower}/data.csv")
body = r.data.decode("utf-8-sig")
check("CSV export works with clearance sheet header",
      r.status_code == 200 and "高度 (mm)" in body and "余量下界 (mm)" in body,
      f"bytes={len(r.data)}")
r = client.get("/")
check("static workbench index served", r.status_code == 200 and b"RimBench" in r.data[:8000],
      f"bytes={len(r.data)}")

# interference records present with negative gaps
for rid, tag in [("0a7e3e0801474e3da3d2797607a5c385", "lower-tight-interf"),
                 ("05275105acf64a5c897a1df043849ddd", "upper-tight-interf")]:
    r = client.get(f"/api/projects/{pid}/inspection/records/{rid}")
    full = r.get_json()
    z = 12.0 if tag.startswith("lower") else 33.0
    row = next(x for x in full["result"]["rows"] if abs(x["z"] - z) < 1e-9)
    check(f"interference record {tag}", row["state"] == "interference" and row["gap_lower"] < 0,
          f"gap={row['gap_lower']:.4f}")

failed = [c for c in checks if not c[1]]
print(f"\n{len(checks)-len(failed)}/{len(checks)} checks passed")
if failed:
    print("FAILED:", [c[0] for c in failed])
    sys.exit(1)
print("ALL ACCEPTANCE CHECKS PASSED")
