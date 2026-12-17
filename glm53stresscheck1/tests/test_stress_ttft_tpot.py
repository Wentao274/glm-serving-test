"""TTFT / TPOT 性能基线压测（二、三）：输入长度档位可配，全部 stream=true。

测试条件与 PDF 一致：max_tokens=512、并发=10、每档请求数=并发×5（默认 50）。
判定：TTFT avg≤达标线avg 且 p90≤达标线P90；TPOT avg≤13ms/P50≤16ms/P90≤18ms；
该档存在失败请求即不达标（红色）。
档位由 pytest_generate_tests 按 --stress-tiers 动态生成，支持内置 5 档与任意 <N>k
自定义档（如 Checklist 的 16k/64k/100k），自动映射基线区间。
"""

from __future__ import annotations

import os

import pytest

from glm53stresscheck1.conftest import STRESS_TIERS, StressConfig
from glm53stresscheck1.core.metrics import summarize
from glm53stresscheck1.core.prompts import build_tier_prompts
from glm53stresscheck1.core.stress import run_tier

TIER_SPECS = [
    {"label": "10k", "interval": "10k - 32k", "target": 10000,
     "baseline": {"ttft_avg": 2100, "ttft_p90": 3800, "threshold_avg": 2730, "threshold_p90": 5700}},
    {"label": "32k", "interval": "10k - 32k", "target": 32000,
     "baseline": {"ttft_avg": 2100, "ttft_p90": 3800, "threshold_avg": 2730, "threshold_p90": 5700}},
    {"label": "64k", "interval": "32k - 64k", "target": 64000,
     "baseline": {"ttft_avg": 2500, "ttft_p90": 4500, "threshold_avg": 3250, "threshold_p90": 6750}},
    {"label": "128k", "interval": "64k - 128k", "target": 128000,
     "baseline": {"ttft_avg": 2200, "ttft_p90": 4000, "threshold_avg": 2860, "threshold_p90": 6000}},
    {"label": "200k", "interval": "128k - 200k", "target": 200000,
     "baseline": {"ttft_avg": 4200, "ttft_p90": 6500, "threshold_avg": 5460, "threshold_p90": 9750}},
]

_TPOT_LIMIT = {"avg": 13.0, "p50": 16.0, "p90": 18.0}

# 基线区间（与 PDF 第二章一致），用于任意自定义档位映射
_BASELINE_BY_INTERVAL = {
    "10k - 32k": {"ttft_avg": 2100, "ttft_p90": 3800, "threshold_avg": 2730, "threshold_p90": 5700},
    "32k - 64k": {"ttft_avg": 2500, "ttft_p90": 4500, "threshold_avg": 3250, "threshold_p90": 6750},
    "64k - 128k": {"ttft_avg": 2200, "ttft_p90": 4000, "threshold_avg": 2860, "threshold_p90": 6000},
    "128k - 200k": {"ttft_avg": 4200, "ttft_p90": 6500, "threshold_avg": 5460, "threshold_p90": 9750},
    "200k+": {"ttft_avg": 6500, "ttft_p90": 10000, "threshold_avg": 8450, "threshold_p90": 15000},
}


def _interval_for(target: int) -> str:
    # 区间边界值归"以该值为上限的区间"（区间上限含）：
    # 32k→10k-32k、64k→32k-64k、128k→64k-128k、200k→128k-200k、>200k→200k+
    if target <= 32000:
        return "10k - 32k"
    if target <= 64000:
        return "32k - 64k"
    if target <= 128000:
        return "64k - 128k"
    if target <= 200000:
        return "128k - 200k"
    return "200k+"


def _spec_for_label(label: str) -> dict:
    """内置标签直接返回；任意 Nk 自定义标签按目标 tokens 自动映射基线区间。

    支持 Checklist 口径（如 16k/64k/100k）及任意其他档位（如 256k）。
    """
    for spec in TIER_SPECS:
        if spec["label"] == label:
            return spec
    import re
    m = re.fullmatch(r"(\d+(?:\.\d+)?)k", label)
    if not m:
        pytest.fail(f"无效档位标签 '{label}'（内置 {[s['label'] for s in TIER_SPECS]} 或 <N>k 形式）")
    target = int(float(m.group(1)) * 1000)
    interval = _interval_for(target)
    return {"label": label, "interval": interval, "target": target,
            "baseline": _BASELINE_BY_INTERVAL[interval]}


def pytest_generate_tests(metafunc):
    """按 --stress-tiers 动态生成档位用例（内置档与任意 <N>k 自定义档均可）。"""
    if metafunc.function is test_stress_ttft_tpot:
        tiers = (metafunc.config.getoption("--stress-tiers")
                 or os.environ.get("KST_STRESS_TIERS", "10k,32k,64k,128k,200k"))
        specs = [_spec_for_label(w.strip()) for w in tiers.split(",") if w.strip()]
        if not specs:
            pytest.fail(f"--stress-tiers 无有效档位：{tiers}")
        metafunc.parametrize("spec", specs, ids=lambda s: s["label"])


def test_stress_ttft_tpot(client, rec, settings, stress_cfg, spec):
    """TTFT/TPOT 基线压测（stream=true，max_tokens=512，并发 10，每档 50 请求）"""
    prompt_pack = build_tier_prompts(spec["target"], stress_cfg.effective_requests,
                                     shared_prefix=stress_cfg.shared_prefix)

    # 预热环节：与正式请求同构的预热请求（共享前缀促使缓存建立、消除冷启动），不计入统计
    warmup_results = []
    if stress_cfg.warmup_requests > 0:
        warmup_results = run_tier(settings, prompt_pack["items"][:stress_cfg.warmup_requests],
                                  stress_cfg.concurrency, stress_cfg.output_tokens, settings.timeout)

    results = run_tier(settings, prompt_pack["items"], stress_cfg.concurrency,
                       stress_cfg.output_tokens, settings.timeout)
    stats = summarize(results)

    b = spec["baseline"]
    ttft_pass = (stats["failed"] == 0
                 and stats["ttft_avg_ms"] is not None and stats["ttft_p90_ms"] is not None
                 and stats["ttft_avg_ms"] <= b["threshold_avg"]
                 and stats["ttft_p90_ms"] <= b["threshold_p90"])
    tpot_pass = (stats["failed"] == 0
                 and stats["tpot_avg_ms"] is not None and stats["tpot_p50_ms"] is not None
                 and stats["tpot_p90_ms"] is not None
                 and stats["tpot_avg_ms"] <= _TPOT_LIMIT["avg"]
                 and stats["tpot_p50_ms"] <= _TPOT_LIMIT["p50"]
                 and stats["tpot_p90_ms"] <= _TPOT_LIMIT["p90"])

    tier = {**spec,
            "output_tokens": stress_cfg.output_tokens,
            "concurrency": stress_cfg.concurrency,
            "requests": stress_cfg.effective_requests,
            "warmup": {"requests": len(warmup_results),
                       "succeeded": sum(1 for r in warmup_results if r.ok)},
            "shared_body": prompt_pack["shared_body"],
            "warmup_results": warmup_results,
            "stats": stats, "results": results,
            "ttft_pass": ttft_pass, "tpot_pass": tpot_pass}
    STRESS_TIERS.append(tier)
    rec.extra["stress"] = {k: tier[k] for k in ("label", "interval", "stats", "ttft_pass", "tpot_pass")}

    rec.expect(f"[{spec['label']}] TTFT 达标（avg≤{b['threshold_avg']}ms 且 p90≤{b['threshold_p90']}ms，无失败请求）",
               ttft_pass,
               f"avg={stats['ttft_avg_ms']}ms p90={stats['ttft_p90_ms']}ms "
               f"（基线 {b['ttft_avg']}/{b['ttft_p90']}ms），失败={stats['failed']}")
    rec.expect(f"[{spec['label']}] TPOT 达标（avg≤13ms P50≤16ms P90≤18ms，无失败请求）",
               tpot_pass,
               f"avg={stats['tpot_avg_ms']}ms p50={stats['tpot_p50_ms']}ms p90={stats['tpot_p90_ms']}ms，"
               f"失败={stats['failed']}")
