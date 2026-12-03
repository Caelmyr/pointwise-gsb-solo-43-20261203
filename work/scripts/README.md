# RimBench 工卡 43-19 分析脚本（与 RimBench 程序分离，只读夹具数据、只写 work/out）

这些脚本是本次「两层导圈首件」任务的可复算工具，不修改 `/workspace/rimbench`
与 `/workspace/static` 任何程序文件。运行环境用系统 `python3`（numpy/Pillow/
scipy/flask 已在 `PYTHONPATH=/opt/pointwise-env/site-packages`）。

| 脚本 | 作用 | 输入 | 输出 |
| --- | --- | --- | --- |
| `inspect_films.py` | 单包 PNG 原网格/行段诊断 | 回件包目录 |  stdout；可选放大图 |
| `survey_films.py` | 六个回件定向标/实尺/支持图普查 | `work/extracted/returns/` | stdout |
| `analyze_films.py` | **工卡读膜协议完整实现**：定向对齐、本包实尺换算、码差阈值、连续擦印、缺证判级 | 回件根目录或 `--package` 单包 | `film_verdicts.json` + 终端表 |
| `make_film_artifacts.py` | 分包 JSON、CSV、对齐条带证据图 | `out/film_verdicts.json` | `out/film_verdicts/`、`out/film_verdicts.csv`、`out/aligned_strips/` |
| `solve_envelope.py` | 早期网格探索（保留） | 夹具项目 zip | stdout |
| `envelope_decision.py` | **共用 (s,t) 决策精算**，并用 RimBench 原生 `sleeve_report`（±0.3%）交叉复核 | `fixtures/.../taper-caliper-project.zip` | `out/envelope_decision.json` |
| `rimbench_record.py` | 经 RimBench HTTP API 写入标定依据/笔记/7 份核验记录并镜像存档 | 运行中的服务 + `out/import-response.json` | `out/audit_records/`、`out/rimbench_records_manifest.json` |
| `build_work_order.py` | 汇总来源哈希、决策、膜检、记录 ID 为机器工单 | 上述 JSON | `out/work_order.json` |
| `reverify_returns.sh` | 复验入口包装 | 回件根或 `--package` | 同上 |

## 标准复跑顺序

```sh
# 1) 几何决策（约 1–2 分钟，含 RimBench 原生交叉复核）
python3 /workspace/work/scripts/envelope_decision.py
# 2) 膜检（六包）与报告产物
bash /workspace/work/scripts/reverify_returns.sh
# 3) 机器工单汇总
python3 /workspace/work/scripts/build_work_order.py
# 4) （RimBench 记录已写入 /workspace/.rimbench；如需重放 API 记录：
#    先启动 RIMBENCH_DATA=/workspace/.rimbench python3 /workspace/app.py，
#    重新导入 zip 得到新 project id 并更新 out/import-response.json 后再跑 rimbench_record.py）
```

## 换件重核

新回件 zip 按不可信数据处理：解压到**各自新建的空目录**（脚本目录与数据目录分离，
脚本只把路径作为参数、不从数据目录 import），然后：

```sh
bash /workspace/work/scripts/reverify_returns.sh --package /path/to/new-return-dir
```

判定口径完全来自工卡与包内 `acquisition.json`，与批次号 T71/T72/T73 无关。
