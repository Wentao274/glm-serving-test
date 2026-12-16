"""TTFT / TPOT 性能基线压测（二、三）：5 个输入长度档位，全部 stream=true。

测试条件与 PDF 一致：max_tokens=512、并发=10、每档请求数=并发×5（默认 50）。
判定：TTFT avg≤达标线avg 且 p90≤达标线P90；TPOT avg≤13ms/P50≤16ms/P90≤18ms；
该档存在失败请求即不达标（红色）。
"""

from __future__ import annotations

import pytest

from glm53stresscheck1.conftest import STRESS_TIERS, StressConfig
from glm53stresscheck1.core.metrics import summarize
from glm53stresscheck1.core.prompts import build_tier_prompts
from glm53stresscheck1.core.stress import run_tier

TIER_SPECS = [
    {"label": "10k", "interval": "10k - 32k", "target": 10000,
     "baseline": {"ttft_avg": 2100, "ttft_p90": 3800, "threshold_avg": 2730, "threshold_p90": 5700}},
    {"label": "32k", "interval": "32k - 64k", "target": 32000,
     "baseline": {"ttft_avg": 2500, "ttft_p90": 4500, "threshold_avg": 3250, "threshold_p90": 6750}},
    {"label": "64k", "interval": "64k - 128k", "target": 64000,
     "baseline": {"ttft_avg": 2200, "ttft_p90": 4000, "threshold_avg": 2860, "threshold_p90": 6000}},
    {"label": "128k", "interval": "128k - 200k", "target": 128000,
     "baseline": {"ttft_avg": 4200, "ttft_p90": 6500, "threshold_avg": 5460, "threshold_p90": 9750}},
    {"label": "200k", "interval": "200k+", "target": 200000,
     "baseline": {"ttft_avg": 6500, "ttft_p90": 10000, "threshold_avg": 8450, "threshold_p90": 15000}},
]

_TPOT_LIMIT = {"avg": 13.0, "p50": 16.0, "p90": 18.0}


def _selected_specs(cfg: StressConfig) -> list[dict]:
    wanted = [s.strip() for s in cfg.tiers.split(",") if s.strip()]
    specs = [s for s in TIER_SPECS if s["label"] in wanted]
    if not specs:
        pytest.fail(f"--stress-tiers 无有效档位：{cfg.tiers}（可选 {[s['label'] for s in TIER_SPECS]}）")
    return specs


@pytest.mark.parametrize("spec", TIER_SPECS, ids=lambda s: s["label"])
def test_stress_ttft_tpot(client, rec, settings, stress_cfg, spec):
    """TTFT/TPOT 基线压测（stream=true，max_tokens=512，并发 10，每档 50 请求）"""
    if spec["label"] not in [s["label"] for s in _selected_specs(stress_cfg)]:
        pytest.skip(f"档位 {spec['label']} 未在 --stress-tiers 中选择")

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
