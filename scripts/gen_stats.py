#!/usr/bin/env python
"""从报告产物生成 stats.properties（供 Jenkins 邮件统计）。

用法：
    python scripts/gen_stats.py <out_dir> <suite> <exit_code>

- engineering：读取 <out_dir>/engineering_*/report_data.json（取最新）的 summary；
- glm53selfcheck1：读取 <out_dir>/glm53selfcheck1_*/report_data.json（取最新）的 summary；
- cache_ttl：读取 <out_dir>/cache_ttl_*/report_data.json（取最新）的 summary，
  另统计基线满足项数（baselinemet/baselinetotal，键名不含下划线以兼容 Jenkins 解析）；
- stress：读取 <out_dir>/stress_*/summary.json（取最新）的判定结果；
- RESULT 以测试进程退出码为准（0=PASS，非 0=FAIL）。
"""

from __future__ import annotations

import glob
import json
import os
import sys


def latest(pattern: str) -> str | None:
    files = glob.glob(pattern)
    if not files:
        return None
    return max(files, key=os.path.getmtime)


def stats_engineering(out_dir: str, suite: str = "engineering") -> dict:
    path = latest(os.path.join(out_dir, f"{suite}_*", "report_data.json"))
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        summary = json.load(f)["summary"]
    total = summary.get("total", 0)
    passed = summary.get("passed", 0)
    rate = round(passed / total * 100, 2) if total else 0.0
    return {
        "total": total,
        "passed": passed,
        "failed": summary.get("failed", 0),
        "skipped": summary.get("skipped", 0),
        "errors": summary.get("error", 0),
        "rate": rate,
    }


def stats_cache_ttl(out_dir: str) -> dict:
    path = latest(os.path.join(out_dir, "cache_ttl_*", "report_data.json"))
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    summary = data["summary"]
    total = summary.get("total", 0)
    passed = summary.get("passed", 0)
    rate = round(passed / total * 100, 2) if total else 0.0
    # 基线满足统计：仅计入实际执行的用例（skipped 不算，如 heavy 未开启的 CACHE-03）
    judged = [
        r for r in data.get("records", [])
        if r.get("outcome") != "skipped" and (r.get("extra") or {}).get("baseline_judgment")
    ]
    met = sum(1 for r in judged if r["extra"]["baseline_judgment"].get("met"))
    return {
        "total": total,
        "passed": passed,
        "failed": summary.get("failed", 0),
        "skipped": summary.get("skipped", 0),
        "errors": summary.get("error", 0),
        "rate": rate,
        "baselinemet": met,
        "baselinetotal": len(judged),
    }


def stats_stress(out_dir: str, suite: str = "stress") -> dict:
    path = latest(os.path.join(out_dir, f"{suite}_*", "summary.json"))
    if not path:
        return {}
    with open(path, encoding="utf-8") as f:
        summary = json.load(f)
    judged = [j for items in summary.get("judgments", {}).values() for j in items]
    failed = sum(1 for j in judged if j.get("passed") is False)
    passed = sum(1 for j in judged if j.get("passed") is True)
    total_j = len(judged)
    rate = round(passed / total_j * 100, 2) if total_j else 0.0
    # TTFT/TPOT 达标档数（glm53stresscheck1 邮件汇总行；键名不含下划线）
    ttft_j = summary.get("judgments", {}).get("ttft", [])
    tpot_j = summary.get("judgments", {}).get("tpot", [])
    return {
        "total": summary.get("total_requests", 0),
        "passed": passed,
        "failed": failed,
        "skipped": 0,
        "errors": summary.get("quality_incident_count", 0),
        "rate": rate,
        "ttftmet": f"{sum(1 for j in ttft_j if j.get('passed') is True)}/{len(ttft_j)}",
        "tpotmet": f"{sum(1 for j in tpot_j if j.get('passed') is True)}/{len(tpot_j)}",
    }


def main() -> int:
    out_dir, suite, exit_code = sys.argv[1], sys.argv[2], int(sys.argv[3])
    if suite in ("engineering", "glm53selfcheck1"):
        stats = stats_engineering(out_dir, suite)
    elif suite == "cache_ttl":
        stats = stats_cache_ttl(out_dir)
    else:
        stats = stats_stress(out_dir, suite)
    stats["result"] = "PASS" if exit_code == 0 else "FAIL"
    stats["suite"] = suite

    props = os.path.join(out_dir, "stats.properties")
    with open(props, "w", encoding="utf-8") as f:
        for k, v in stats.items():
            f.write(f"{k}={v}\n")
    print(f"[gen_stats] {props}: {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
