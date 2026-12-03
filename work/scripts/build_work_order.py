#!/usr/bin/env python3
"""Assemble /workspace/work/out/work_order.json from the computed decision,
film verdicts, and the RimBench archived-record manifest, with source hashes."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

WORK = Path("/workspace")
OUT = WORK / "work/out"
FIX = WORK / "fixtures/collar-materials"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


decision = json.loads((OUT / "envelope_decision.json").read_text(encoding="utf-8"))
films = json.loads((OUT / "film_verdicts.json").read_text(encoding="utf-8"))
rb = json.loads((OUT / "rimbench_records_manifest.json").read_text(encoding="utf-8"))
records_list = json.loads((OUT / "rimbench_records_list.json").read_text(encoding="utf-8"))

return_zips = sorted((FIX).glob("*-loaded-return-T*.zip"))
sources = {
    "work_card": {"path": "fixtures/collar-materials/工卡.md", "sha256": sha256(FIX / "工卡.md")},
    "project_bundle": {
        "path": "fixtures/collar-materials/taper-caliper-project.zip",
        "sha256": sha256(FIX / "taper-caliper-project.zip"),
        "format": "rimbench.project.v1",
        "imported_project_id": rb["project_id"],
        "imported_title": decision["source_project_title"],
        "imported_revision_after_notes_and_records": 4,
    },
    "return_packages": [
        {"zip": f"fixtures/collar-materials/{z.name}", "sha256": sha256(z)}
        for z in return_zips
    ],
    "extracted_returns_root": "work/extracted/returns",
}

adopted = decision["recommendation"]["adopted"]
adopt_key = decision["recommendation"]["candidate_key"]
adopt_margins = decision["candidates"][adopt_key]

film_table = []
for p in films["packages"]:
    film_table.append({
        "package": p["package"],
        "certified_collar": p["certified_collar"],
        "fixture_return": p["fixture_return"],
        "orientation_delta_cells": p["orientation"]["delta_cells"],
        "orientation_both_marks_present": p["orientation"]["both_marks_present"],
        "ruler_span_cells": p["ruler"]["span_cells"],
        "mm_per_cell": p["ruler"]["mm_per_cell"],
        "signed_region_before_x_inclusive": p["band"]["card_region_inclusive_x"],
        "scrape_runs": [
            {"start_physical_x": r["start_pb"], "end_physical_x": r["end_pb"],
             "cells": r["cells"], "length_mm": r["length_mm"],
             "darkening_codes_min": r["min_delta_code"]}
            for r in p["scrape_runs"]
        ],
        "missing_runs": [
            {"start_physical_x": r["start_pb"], "end_physical_x": r["end_pb"],
             "cells": r["cells"], "length_mm": r["length_mm"]}
            for r in p["certification"]["missing_runs"]
        ],
        "longest_certified_scrape_mm": p["longest_certified_scrape_mm"],
        "longest_possible_scrape_mm": p["longest_possible_scrape_mm"],
        "threshold_mm": p["band"]["limit_mm"],
        "verdict": p["verdict"],
        "reason": p["verdict_reason"],
        "per_package_record": f"work/out/film_verdicts/{p['package']}.json",
        "aligned_evidence_png": f"work/out/aligned_strips/{p['package']}-aligned.png",
    })

# Disposition per independent return, tied to the adopted job.
def disposition(row):
    if row["verdict"] == "pass":
        return "实证合格：最长连续擦印≤1.30mm 且同位双证齐全，可作该导向本次带载证据。"
    if row["verdict"] == "reject":
        return "实超限退件：已读最长连续擦印>1.30mm，按工卡退回/不得放行该回件对应件。"
    return "待补：定向/支持缺证且可能改变结论，需补齐后按同一协议重核。"


for row in film_table:
    row["disposition"] = disposition(row)

work_order = {
    "document": "两层导圈首件工单（RimBench 套环包络 + 到件读膜）",
    "task_branch": "gsb_solo_43_19",
    "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "work_card_path": "fixtures/collar-materials/工卡.md",
    "sources": sources,
    "rimbench_workstation": {
        "data_dir": "/workspace/.rimbench",
        "database": "/workspace/.rimbench/inspection.sqlite3",
        "server_default": "http://127.0.0.1:18946 (python3 app.py, RIMBENCH_DATA=/workspace/.rimbench)",
        "project_id": rb["project_id"],
        "calibration_basis_change": {
            "original_ruler_uncertainty_mm": 0.028,
            "card_common_scale_error": 0.003,
            "adopted_ruler_uncertainty_mm": 0.06,
            "note": "110px=20mm 原标尺、轴点与相机方向未改；0.06/20=0.30% 落实工卡公共比例误差。",
        },
        "archived_records": rb["records"],
        "records_list_endpoint": f"/api/projects/{rb['project_id']}/inspection/records",
        "record_count_in_db": len(records_list["items"]),
    },
    "installation_decision": {
        "question": "同一横移+倾斜能否令上下两圈都用紧档（每圈保守余量≥0.18mm）？",
        "both_tight_possible": False,
        "both_tight_evidence": decision["combos"]["lower-tight__upper-tight"],
        "adopted": adopted,
        "adopted_margins_conservative_mm": {
            "lower_tight": adopt_margins["lower_margin_mm"],
            "upper_open": adopt_margins["upper_margin_mm"],
        },
        "margin_basis": "RimBench 原角照重建 z=12/z=33 外包络(polygons.outer)，±0.3%比例误差端点、"
                        "关于圈心取最远点；与 rimbench.clearance.sleeve_report 同参同数（记录内 gap_lower）。",
        "constraints_check": {
            "shift_within_-3_+3": -3.0 <= adopted["shift_s_mm"] <= 3.0,
            "tilt_within_-0.015_+0.015": abs(adopted["tilt_t_mm_per_mm"]) <= 0.015,
            "lower_margin_ge_0.18": adopt_margins["lower_margin_mm"] >= 0.18,
            "upper_margin_ge_0.18": adopt_margins["upper_margin_mm"] >= 0.18,
        },
        "evaluated_alternatives": {
            "keep_lower_tight_optimum_t0": decision["candidates"]["keep_lower_tight_qopt_t0"],
            "keep_upper_tight_clean_s_plus_1.15_t0": decision["candidates"]["keep_upper_tight_s=+1.15_t=0"],
            "keep_upper_tight_optimum_t0": decision["candidates"]["keep_upper_tight_qopt_t0"],
            "combo_best_grid": decision["combos"],
            "q_optima": decision["q_optima"],
        },
        "which_guide_retained_as_formal": "lower（下端 z=12 紧档 R13.95）",
        "other_end_yields_reason": (
            "上端 z=33 只能用实开档 R23.70 让行：两圈圈心 X=-1.10/+1.15 的反向偏置要求同一架子"
            "在 z=12→z=33（跨21mm）产生约 2.25mm 的相对横移差，等效倾斜 t≈+0.107 mm/mm，"
            "是允许上限 0.015 的约 7 倍；在限值内任何 (s,t) 都无法同时把两截面摆进各自紧孔，"
            "两紧穷举最优最坏余量约 -0.59mm（干涉，见两份 interference 核验记录）。"
            "采用 s=-1.10,t=0 后下圈恰好对中紧档（保守余量0.345mm），上圈相对其开档中心偏置"
            "2.25mm 但开档半径裕量大，保守余量仍有1.473mm，开档只让行不刮。"
            "选保下端而非上端：保下端方案两圈绑定余量(0.345/1.473)均厚于保上端方案"
            "(上紧0.261/下开0.486)，且 s=-1.10 为整值、t=0，现场设定与复验最简单；"
            "下端首次带载回件 lower-T71 膜检合格(1.00mm)。"
        ),
    },
    "film_verification_protocol": {
        "orientation": "y=8 机器定标线：深刻点 + 沿+x 相隔7原格的中灰刻；前后片都须有实标；"
                       "Δ=后片深点x-前片深点x；同一物理周向 pb=(xa-Δ) mod 120；"
                       "前图 x 窗为签用位置（下25-52、上67-94，含端）。",
        "ruler": "本包 pressure-scale.png y=5 两深刻实差换算（本批均80原格=20mm→0.25mm/格）。",
        "scrape_rule": "共同有证格(support y=18 映射列=255)内，后片同实位比前片深≥20原码计新擦印；"
                        "沿物理 x 连续段×0.25mm/格；>1.30mm 退；缺证可能改变结论待补。",
        "packages": film_table,
        "first_loaded_run_for_adopted_lower_guide": "lower-loaded-return-T71 -> pass 1.00mm",
    },
    "reverification": {
        "rerun_all": "python3 /workspace/work/scripts/analyze_films.py "
                     "/workspace/work/extracted/returns --out /workspace/work/out/film_verdicts.json",
        "rerun_single_package": "python3 /workspace/work/scripts/analyze_films.py "
                               "--package /path/to/<return-package-dir> --out /path/to/verdict.json",
        "rebuild_reports": "python3 /workspace/work/scripts/make_film_artifacts.py",
        "new_return_zip": "将新回件 zip 解压到独立空目录（含 acquisition.json 与4张PNG），"
                         "放入 returns 根或直接用 --package 指向该目录后重跑；换件重核同一本次设置。",
        "both_guides_independent_returns": "lower-* 三包复验下端导向；upper-* 三包复验上端导向"
                                          "（上端在本工单为开档让行，但其独立回件证明另一配置可复验）。",
        "reopen_rimbench_record": "cd /workspace && RIMBENCH_DATA=/workspace/.rimbench "
                                 "python3 app.py 后打开 http://127.0.0.1:18946 ，"
                                 "样件『复检对照 · 90° 渐变无缺测』的『形位与质检→核验记录』"
                                 "含7份归档（6套环包络+1普通圆拟合），可下载 JSON/CSV。",
        "compatibility": "未改动 rimbench/ 与 static/ 任何程序文件；原项目交换包与源 zip 保持原样；"
                         "普通截面圆拟合(z=22,0°)已归档 measured 记录；RimBench 既有演示/量规/快照等功能不受影响。",
    },
    "overall_disposition": (
        "本次装机采用 s=-1.10mm、t=0：下圈紧档为正式导向（保守余量0.345mm≥0.18），"
        "上圈实开档让行（保守余量1.473mm≥0.18、不刮）。首次带载 lower-T71 膜检"
        "同位最长连续擦印1.00mm≤1.30mm且双证齐全→本次首件判定合格，可交付。"
        "独立回件 lower-T72/upper-T72 实测4.50mm超限→对应回件退；"
        "lower-T73/upper-T73 有2.50mm支持缺证段→待补；upper-T71 亦合格(1.00mm)，"
        "证明上端导向配置同样可由其独立回件复验。"
    ),
}

(OUT / "work_order.json").write_text(json.dumps(work_order, ensure_ascii=False, indent=2,
                                                allow_nan=False), encoding="utf-8")
print("wrote", OUT / "work_order.json")
print("records:", len(work_order["rimbench_workstation"]["archived_records"]))
print("film rows:", len(film_table))
print("decision checks:", work_order["installation_decision"]["constraints_check"])
