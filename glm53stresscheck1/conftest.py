"""glm53stresscheck1 pytest 配置：压测参数、公共 fixtures、报告生成钩子。"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

from engineering.core.client import VendorClient
from engineering.core.config import Settings, from_pytest_config
from engineering.core.recorder import CaseRecord, Collector

from glm53stresscheck1.core.report import build_summary, render_stress_html
from glm53stresscheck1.core.evidence import write_evidence

SETTINGS: Settings | None = None
COLLECTOR: Collector | None = None
# 各档位压测结果（用例执行时追加，报告渲染使用）
STRESS_TIERS: list[dict] = []


@dataclass
class StressConfig:
    tiers: str = "10k,32k,64k,128k,200k"
    concurrency: int = 10
    requests_per_tier: int = 0       # 0 = 并发数×5（默认 50）
    output_tokens: int = 512
    shared_prefix: bool = True
    warmup_requests: int = 5         # 每档预热请求数（不计入统计）

    @property
    def effective_requests(self) -> int:
        return self.requests_per_tier or self.concurrency * 5


def pytest_addoption(parser):
    group = parser.getgroup("gst-stress", "GLM-5.3 TTFT/TPOT 性能基线验收")
    group.addoption("--base-url", default=None, help="供应商 API base url，或 KST_BASE_URL")
    group.addoption("--api-key", default=None, help="供应商 API key，或 KST_API_KEY")
    group.addoption("--model", default=None, help="供应商模型名（GLM-5.3），或 KST_MODEL")
    group.addoption("--timeout", type=float, default=None, help="单请求读超时秒数，默认 600")
    group.addoption("--report-dir", default=None, help="报告输出目录，默认 reports/")
    group.addoption("--stress-tiers", default=None,
                    help="档位标签（逗号分隔），默认 10k,32k,64k,128k,200k，或 KST_STRESS_TIERS")
    group.addoption("--stress-concurrency", type=int, default=None,
                    help="并发数，默认 10，或 KST_STRESS_CONCURRENCY")
    group.addoption("--stress-requests-per-tier", type=int, default=None,
                    help="每档请求数，默认=并发数×5，或 KST_STRESS_REQUESTS_PER_TIER")
    group.addoption("--stress-output-tokens", type=int, default=None,
                    help="max_tokens（输出长度），默认 512，或 KST_STRESS_OUTPUT_TOKENS")
    group.addoption("--stress-no-shared-prefix", action="store_true",
                    help="每请求全独立 prompt（不共享前缀，测冷启动 TTFT）")
    group.addoption("--stress-warmup-requests", type=int, default=None,
                    help="每档预热请求数（与正式请求同构，不计入统计），默认 5，或 KST_STRESS_WARMUP_REQUESTS")


def pytest_configure(config):
    global SETTINGS, COLLECTOR
    SETTINGS = from_pytest_config(config)
    COLLECTOR = Collector()


@pytest.fixture(scope="session")
def settings() -> Settings:
    assert SETTINGS is not None
    return SETTINGS


@pytest.fixture(scope="session")
def client(settings) -> VendorClient:
    problems = settings.validate()
    if problems:
        pytest.fail("配置不完整：\n  - " + "\n  - ".join(problems), pytrace=False)
    return VendorClient(settings.base_url, settings.api_key, settings.model, settings.timeout)


@pytest.fixture(scope="session")
def collector() -> Collector:
    assert COLLECTOR is not None
    return COLLECTOR


@pytest.fixture(scope="session")
def stress_cfg(request) -> StressConfig:
    opt = request.config

    def _opt(name: str, env: str, default):
        val = opt.getoption(name)
        if val is not None:
            return val
        return type(default)(os.environ.get(env, default))

    return StressConfig(
        tiers=opt.getoption("--stress-tiers") or os.environ.get("KST_STRESS_TIERS", "10k,32k,64k,128k,200k"),
        concurrency=_opt("--stress-concurrency", "KST_STRESS_CONCURRENCY", 10),
        requests_per_tier=_opt("--stress-requests-per-tier", "KST_STRESS_REQUESTS_PER_TIER", 0),
        output_tokens=_opt("--stress-output-tokens", "KST_STRESS_OUTPUT_TOKENS", 512),
        shared_prefix=not opt.getoption("--stress-no-shared-prefix"),
        warmup_requests=_opt("--stress-warmup-requests", "KST_STRESS_WARMUP_REQUESTS", 5),
    )


@pytest.fixture
def rec(request, collector) -> CaseRecord:
    node = request.node
    module = node.module.__name__ if node.module else "unknown"
    param_id = node.callspec.id if hasattr(node, "callspec") else ""
    doc = (node.function.__doc__ or "").strip().splitlines()
    title = node.originalname or node.name
    if param_id:
        title = f"{title} [{param_id}]"
    record = CaseRecord(
        suite=module,
        case_id=node.nodeid,
        title=title,
        description=doc[0] if doc else "",
        started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    node._case_record = record
    yield record
    collector.add(record)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    record: CaseRecord | None = getattr(item, "_case_record", None)
    if record is None:
        if report.when == "setup" and report.skipped:
            record = CaseRecord(
                suite=item.module.__name__ if item.module else "unknown",
                case_id=item.nodeid,
                title=item.name,
                outcome="skipped",
                error=str(report.longrepr)[:2000] if report.longrepr else "",
                started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            )
            item._pending_skip_record = record
        return report
    if report.when == "call" or (report.when == "setup" and report.failed):
        if report.failed:
            record.outcome = "error" if report.when == "setup" else "failed"
            record.error = str(report.longrepr)[:8000]
        elif report.skipped:
            record.outcome = "skipped"
            if report.longrepr:
                record.error = str(report.longrepr)[:2000]
    return report


def pytest_sessionfinish(session, exitstatus):
    global COLLECTOR, SETTINGS
    collector, settings = COLLECTOR, SETTINGS
    if collector is None:
        return
    if session.config.option.collectonly or not collector.records:
        return
    for item in getattr(session, "items", []):
        pending = getattr(item, "_pending_skip_record", None)
        if pending is not None and not any(r.case_id == pending.case_id for r in collector.records):
            collector.add(pending)
    collector.finish()
    if not STRESS_TIERS:
        return

    stamp = time.strftime("%Y%m%d_%H%M%S")
    out_dir = Path(settings.report_dir if settings else "reports") / f"glm53stresscheck1_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    safe_model = "".join(c if (c.isalnum() or c in "._-") else "_" for c in (settings.model if settings else "model"))
    file_stamp = stamp.replace("_", "")
    html_path = out_dir / f"{safe_model}_stress_report_{file_stamp}.html"
    data_path = out_dir / "report_data.json"
    summary_path = out_dir / "summary.json"

    meta = {
        "模型": settings.model if settings else "?",
        "Endpoint": settings.base_url if settings else "?",
        "开始时间": collector.started_at,
        "结束时间": collector.finished_at,
    }
    payload = collector.to_dict()
    payload["meta"] = meta
    payload["stress_tiers"] = [
        {k: v for k, v in t.items() if k not in ("results", "warmup_results")}
        for t in STRESS_TIERS
    ]
    data_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    html_path.write_text(render_stress_html(STRESS_TIERS, meta), encoding="utf-8")
    summary_path.write_text(json.dumps(build_summary(STRESS_TIERS), ensure_ascii=False, indent=2),
                            encoding="utf-8")
    # 证据输出：原始请求数据（requests.jsonl）、执行日志（stress.log）、
    # 共享 prompt 全文、每请求原始 SSE（responses/），供客户复核与审计
    write_evidence(out_dir, STRESS_TIERS)

    ttft_ok = sum(1 for t in STRESS_TIERS if t["ttft_pass"])
    tpot_ok = sum(1 for t in STRESS_TIERS if t["tpot_pass"])
    print("\n" + "=" * 70)
    print("TTFT / TPOT 性能基线报告已生成：")
    print(f"  HTML : {html_path}")
    print(f"  JSON : {data_path}")
    print(f"  汇总 : TTFT 达标 {ttft_ok}/{len(STRESS_TIERS)} 档 | TPOT 达标 {tpot_ok}/{len(STRESS_TIERS)} 档")
    print("=" * 70)
