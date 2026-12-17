#!/usr/bin/env python
"""按原始记录（report_data.json + evidence/requests.jsonl）重新生成 stress 报告。

用于修正历史报告的档位归属（64k 归 32k-64k）与请求数显示（按传入值），
保持现有 render_stress_html 报告格式不变。

用法：
    python scripts/regen_stress_report.py <build_out_dir 或 性能基线根目录>
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# 以脚本路径运行时（python scripts/regen_stress_report.py），把仓库根目录加入 sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from glm53stresscheck1.core.report import build_summary, render_stress_html
from glm53stresscheck1.core.stress import ReqResult
from glm53stresscheck1.tests.test_stress_ttft_tpot import (
    _BASELINE_BY_INTERVAL, _interval_for,
)


def _load_results(evidence_file: Path) -> dict[str, list[ReqResult]]:
    by_tier: dict[str, list[ReqResult]] = {}
    if not evidence_file.exists():
        return by_tier
    for line in evidence_file.read_text(encoding="utf-8").splitlines():
        rec = json.loads(line)
        if rec.get("warmup"):
            continue  # 正式统计与明细只用正式请求（预热不计入）
        usage = rec.get("usage") or {}
        r = ReqResult(
            index=rec["index"],
            ok=rec["ok"],
            status=rec.get("http_status"),
            ttft_s=rec.get("ttft_s"),
            latency_s=rec.get("latency_s", 0.0),
            completion_tokens=usage.get("completion_tokens", 0) or 0,
            prompt_tokens=usage.get("prompt_tokens", 0) or 0,
            cached_tokens=rec.get("cached_tokens", 0) or 0,
            finish_reason=rec.get("finish_reason"),
            error=rec.get("error"),
            tpot_ms=rec.get("tpot_ms"),
            raw_usage=usage,
        )
        by_tier.setdefault(rec["tier"], []).append(r)
    return by_tier


def regen(out_dir: Path) -> None:
    data_path = out_dir / "report_data.json"
    data = json.loads(data_path.read_text(encoding="utf-8"))
    ev = _load_results(out_dir / "evidence" / "requests.jsonl")

    tiers = []
    for t in data["stress_tiers"]:
        target = t["target"]
        interval = _interval_for(target)
        baseline = _BASELINE_BY_INTERVAL[interval]
        stats = t["stats"]
        ttft_pass = (stats["failed"] == 0
                     and stats["ttft_avg_ms"] is not None and stats["ttft_p90_ms"] is not None
                     and stats["ttft_avg_ms"] <= baseline["threshold_avg"]
                     and stats["ttft_p90_ms"] <= baseline["threshold_p90"])
        tpot_pass = (stats["failed"] == 0
                     and stats["tpot_avg_ms"] is not None and stats["tpot_p50_ms"] is not None
                     and stats["tpot_p90_ms"] is not None
                     and stats["tpot_avg_ms"] <= 13.0 and stats["tpot_p50_ms"] <= 16.0
                     and stats["tpot_p90_ms"] <= 18.0)
        tiers.append({**t, "interval": interval, "baseline": baseline,
                      "results": ev.get(t["label"], []),
                      "ttft_pass": ttft_pass, "tpot_pass": tpot_pass})

    meta = data.get("meta", {})
    safe_model = "".join(c if (c.isalnum() or c in "._-") else "_" for c in (meta.get("模型") or "model"))
    file_stamp = data_path.parent.name.replace("glm53stresscheck1_", "").replace("_", "")
    html_path = out_dir / f"{safe_model}_stress_report_regen_{file_stamp}.html"
    html_path.write_text(render_stress_html(tiers, meta), encoding="utf-8")
    (out_dir / "summary.json").write_text(
        json.dumps(build_summary(tiers), ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[regen] {html_path}")
    for t in tiers:
        s = t["stats"]
        print(f"  {t['label']}（{t['interval']}）请求 {s['succeeded']}/{s['total']} | "
              f"TTFT avg={s['ttft_avg_ms']} p90={s['ttft_p90_ms']} 达标线 "
              f"{t['baseline']['threshold_avg']}/{t['baseline']['threshold_p90']} | "
              f"TTFT {'达标' if t['ttft_pass'] else '不达标'} | TPOT {'达标' if t['tpot_pass'] else '不达标'}")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1])
    if (root / "report_data.json").exists():
        regen(root)
    else:
        for p in sorted(root.rglob("report_data.json")):
            regen(p.parent)
    return 0


if __name__ == "__main__":
    sys.exit(main())
