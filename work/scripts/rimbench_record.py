#!/usr/bin/env python3
"""Record the collar work-order decision into the running RimBench workstation
via its HTTP API: card-basis calibration (+-0.3% scale), provenance notes, and
archived 核验记录 (clearance audits + ordinary round fit).

Run after `python3 app.py` is serving RIMBENCH_DATA=/workspace/.rimbench.
Writes full archived records under /workspace/work/out/audit_records/.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18946"
WORK = Path("/workspace")
OUT = WORK / "work/out"
AUD_DIR = OUT / "audit_records"
AUD_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_ID = json.loads((OUT / "import-response.json").read_text())["id"]


def call(method: str, path: str, body: dict | None = None, timeout: int = 300):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise SystemExit(f"HTTP {exc.code} {method} {path}: {detail}") from None


def project():
    _, d = call("GET", f"/api/projects/{PROJECT_ID}")
    return d


def main():
    p = project()
    rev = p["revision"]
    print(f"project {PROJECT_ID} rev={rev} title={p['title']!r}")

    # 1) Card-mandated common profile scale error +-0.3% on the original 20 mm
    #    ruler span -> ruler_uncertainty = 0.3% * 20 = 0.06 mm. The ruler itself
    #    (110 px = 20 mm) and the axis/camera direction are untouched.
    if abs(p["calibration"]["ruler_uncertainty"] - 0.06) > 1e-12:
        status, p = call("PATCH", f"/api/projects/{PROJECT_ID}/calibration",
                         {"revision": rev, "ruler_uncertainty": 0.06})
        rev = p["revision"]
        print(f"calibration patched -> HTTP {status} rev={rev} cal={p['calibration']}")
    else:
        print("calibration already at card basis 0.06")

    # 2) Provenance / decision notes (structured detail lives in work/out JSON + MD)
    notes = [
        {
            "author": "两层导圈工卡43-19",
            "kind": "observation",
            "text": (
                "工卡：两层导圈首件（z=12 下圈 X=-1.10 紧R13.95/开R16.20；"
                "z=33 上圈 X=+1.15 紧R20.29/开R23.70；z=22 原座横移±3mm，"
                "倾偏±0.015mm/mm；公共比例误差±0.3%；每圈保守余量≥0.18）。"
                "本项目由 taper-caliper-project.zip 原样导入，原影像/原标尺"
                "(110px=20mm)/原轴方向/原配方保留；仅把标尺误差参数设为0.06mm"
                "以落实工卡±0.3%。"
            ),
        },
        {
            "author": "两层导圈工卡43-19",
            "kind": "review",
            "text": (
                "采用设置：同一架子横移 s=-1.10mm（z=22 座面）、倾斜 t=0.000mm/mm；"
                "下圈用紧档 R13.95 作下端正式导向，z=12 原廓外包络在±0.3%下保守余量"
                "0.345mm（RimBench 套环包络 fits）；上圈用实开档 R23.70 让行，保守余量"
                "1.473mm（fits，不刮）。两圈同紧不可行：对中需求差需 t≈+0.107 超±0.015"
                "限值，穷举最优两紧最坏余量约-0.59mm（干涉）。保下优于保上的对照："
                "s=+1.15,t=0 保上紧时上紧余量0.261、下开余量0.486，绑定余量更薄。"
                "详见 /workspace/work/工单-两层导圈首件.md 与 work/out/envelope_decision.json。"
            ),
        },
        {
            "author": "两层导圈工卡43-19",
            "kind": "hold",
            "text": (
                "膜检回件（按工卡读膜协议，定向标 y=8 深点+7格中灰对周向，实尺 y=5 "
                "两深刻80原格=20mm 即0.25mm/格，带 y=18，阈值深20码，限1.30mm）："
                "lower-T71 对齐后窗内最长新擦印1.00mm 合格；lower-T72 为4.50mm 超限退；"
                "lower-T73 已读1.00mm但物理x35-44共10格支持0缺证（2.50mm可能改变结论）待补。"
                "upper-T71 经Δ=+20对齐后窗内1.00mm合格（原生x67-84的18格块对齐后落在"
                "物理x47-64签用窗外，勿误判）；upper-T72 4.50mm退（物理x70-87，含绕接映射）；"
                "upper-T73 1.00mm+物理x77-86缺证待补。明细 work/out/film_verdicts.json，"
                "复验脚本 work/scripts/analyze_films.py 可对独立回件/换件重跑。"
            ),
        },
    ]
    for n in notes:
        p = project()
        body = {"revision": p["revision"], **n}
        status, resp = call("POST", f"/api/projects/{PROJECT_ID}/notes", body)
        rev = resp["revision"]
        print(f"note added ({n['kind']}) -> HTTP {status} rev={rev}")

    # 3) Archived inspection records (RimBench 核验记录)
    audits = [
        {
            "kind": "clearance",
            "title": "工卡43-19 采用-下圈z12紧档 s-1.10 t0 卡尺±0.3%",
            "parameters": {"lower": 11.9, "upper": 12.1, "count": 3,
                           "center_x": 0.0, "center_y": 0.0,
                           "bore": 27.90, "minimum_gap": 0.18},
            "expect": "lower tight adopted: center encodes s=-1.10,t=0 -> cx=Xc-s-t(z-22)=0",
        },
        {
            "kind": "clearance",
            "title": "工卡43-19 采用-上圈z33开档让行 s-1.10 t0",
            "parameters": {"lower": 32.9, "upper": 33.1, "count": 3,
                           "center_x": 2.25, "center_y": 0.0,
                           "bore": 47.40, "minimum_gap": 0.18},
            "expect": "upper open adopted: cx=1.15-(-1.10)=2.25",
        },
        {
            "kind": "clearance",
            "title": "工卡43-19 两紧不可行证据-下圈z12紧档 共享最优s0.105t0.015",
            "parameters": {"lower": 11.9, "upper": 12.1, "count": 3,
                           "center_x": -1.055, "center_y": 0.0,
                           "bore": 27.90, "minimum_gap": 0.18},
            "expect": "tight/tight grid-best shared point lower side -> interference",
        },
        {
            "kind": "clearance",
            "title": "工卡43-19 两紧不可行证据-上圈z33紧档 共享最优s0.105t0.015",
            "parameters": {"lower": 32.9, "upper": 33.1, "count": 3,
                           "center_x": 0.88, "center_y": 0.0,
                           "bore": 40.58, "minimum_gap": 0.18},
            "expect": "tight/tight grid-best shared point upper side -> interference",
        },
        {
            "kind": "clearance",
            "title": "工卡43-19 备选保上端-上圈z33紧档 s+1.15 t0",
            "parameters": {"lower": 32.9, "upper": 33.1, "count": 3,
                           "center_x": 0.0, "center_y": 0.0,
                           "bore": 40.58, "minimum_gap": 0.18},
            "expect": "alternative upper-tight clean centering -> fits ~0.261",
        },
        {
            "kind": "clearance",
            "title": "工卡43-19 备选保上端-下圈z12开档 s+1.15 t0",
            "parameters": {"lower": 11.9, "upper": 12.1, "count": 3,
                           "center_x": -2.25, "center_y": 0.0,
                           "bore": 32.40, "minimum_gap": 0.18},
            "expect": "alternative lower-open -> fits ~0.486",
        },
        {
            "kind": "round",
            "title": "工卡43-19 原项目普通截面圆拟合 z22方向0 照常复核",
            "parameters": {"z": 22.0, "datum_x": 0.0, "datum_y": 0.0},
            "expect": "ordinary round-fit check remains usable on original project",
        },
    ]

    manifest = {"project_id": PROJECT_ID, "base": BASE, "records": []}
    for spec in audits:
        p = project()
        body = {"revision": p["revision"], "kind": spec["kind"],
                "title": spec["title"], "parameters": spec["parameters"]}
        status, summary = call("POST", f"/api/projects/{PROJECT_ID}/inspection/records", body)
        rid = summary["id"]
        print(f"\nAUDIT {spec['kind']:9s} HTTP {status} id={rid} state={summary['state']} "
              f"rev={summary['revision']} title={spec['title']}")
        # fetch full archived record and save
        _, full = call("GET", f"/api/projects/{PROJECT_ID}/inspection/records/{rid}")
        slug = "".join(ch if ch.isalnum() else "-" for ch in spec["title"])[:60].rstrip("-")
        path = AUD_DIR / f"{spec['kind']}-{rid[:8]}-{slug}.json"
        path.write_text(json.dumps(full, ensure_ascii=False, indent=2, allow_nan=False),
                        encoding="utf-8")
        # concise verification of the exact-height row
        result = full["result"]
        if spec["kind"] == "clearance":
            row = next(r for r in result["rows"]
                       if abs(r["z"] - (12.0 if spec["parameters"]["lower"] < 20 else 33.0)) < 1e-9)
            print(f"    scale_e={result['relative_scale_error']:.4f} summary={result['summary']['state']} "
                  f"exact z={row['z']} state={row['state']} gap_lower={row['gap_lower']:.4f} "
                  f"nominal={row['nominal_gap']:.4f} required={row['required_gap']}")
        else:
            print(f"    round state={result.get('state')} keys={list(result)[:6]}")
        manifest["records"].append({
            "id": rid, "kind": spec["kind"], "title": spec["title"],
            "summary_state": summary["state"], "record_file": str(path.relative_to(WORK)),
            "parameters": spec["parameters"], "expectation": spec["expect"],
        })

    _, records = call("GET", f"/api/projects/{PROJECT_ID}/inspection/records")
    (OUT / "rimbench_records_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "rimbench_records_list.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(manifest['records'])} records archived; manifest written.")
    print("records list states:", [(i['kind'], i['state']) for i in records['items']])


if __name__ == "__main__":
    main()
