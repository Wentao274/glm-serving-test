# glm-serving-test

GLM-5.3 供应商自测基线 — **功能兼容性验收 + 缓存基线验收**测试工程（依据《GLM-5.3 供应商自测基线标准》「四、功能兼容性要求」10 个测试点及「三、缓存基线」实现）。

## 目录结构

```
├── run_tests.py            # 主入口（python run_tests.py engineering|cache_ttl）
├── requirements.txt        # httpx + pytest
├── Jenkinsfile             # Jenkins 远程触发流水线（choice 参数 SUITE 选择套件）
├── scripts/                # 触发层辅助（run_suite.sh 参数透传 / gen_stats.py 统计 / gen_compare.py 对比）
├── engineering/            # 功能兼容性验收（10 个测试点）
│   ├── core/               #   框架：配置 / HTTP 客户端 / 用例记录 / HTML 报告（cache_ttl 复用）
│   └── tests/              #   test_00 冒烟 + test_01~test_10（编号 = 需求测试点序号）
├── cache_ttl/              # 缓存基线验收（三、缓存基线：命中率 + TTL，不比对官方）
│   ├── core/               #   prompts（70k prompt 构造/命中率计算）+ 两段式报告渲染
│   └── tests/              #   CACHE-00 冒烟 / CACHE-01 命中率 / CACHE-02 TTL 60s / CACHE-03 TTL 600s(heavy)
└── reports/                # 测试报告输出（gitignore）
```

## 环境准备

```bash
# 安装 uv（已装可跳过）：Windows PowerShell
irm https://astral.sh/uv/install.ps1 | iex
uv venv --python 3.11
.\.venv\Scripts\Activate.ps1        # Linux/Mac: source .venv/bin/activate
uv pip install -r requirements.txt
```

> **虚拟环境自举（无需手动建环境）**：只要系统有 uv，`run_tests.py` 与 `scripts/run_suite.sh` 会在 .venv 不存在时**自动创建并安装依赖、切换至 venv 解释器运行**——手动执行与 Jenkins 执行全周期均在 uv 虚拟环境内，不会落到系统 Python。

通用配置：CLI 参数或环境变量 `KST_BASE_URL` / `KST_API_KEY` / `KST_MODEL`。

## 快速开始

```bash
python run_tests.py engineering \
    --base-url https://vendor.example.com/v1 \
    --api-key sk-xxx \
    --model glm-5.3
```

报告自动生成于 `reports/engineering_<时间戳>/`：`<model>_report_<时间戳>.html`（如 `glm-5.3_report_20261118102035.html`，汇总 + 每用例请求/响应/断言/curl 复现命令，可过滤搜索）+ `report_data.json`。

缓存基线验收：

```bash
python run_tests.py cache_ttl \
    --base-url https://vendor.example.com/v1 \
    --api-key sk-xxx \
    --model glm-5.3
```

报告生成于 `reports/cache_ttl_<时间戳>/`：`<model>_cache_ttl_report_<时间戳>.html`（**第一部分：测试结果汇总**——用例编号/标题/基线值/达标线/实测值/结果/是否满足基线；**第二部分：测试详情**——warm/probe usage、命中率计算、TTL 时间线等证据；70k tokens prompt 原文不入报告，截断展示）+ `report_data.json`。

**官方双跑对比报告**：开启 `COMPARE_OFFICIAL` 后，`scripts/gen_compare.py` 生成 `<model>_compare_<时间戳>.html`——左右双通道布局（左栏供应商用例状态/请求响应详情，右栏官方同例详情），顶部含「供应商 vs 官方 对比汇总」统计（通过率、双边均通过/仅供应商失败/仅官方失败/双边均失败），支持"仅看不一致"过滤。

## 验收覆盖项（对齐《GLM-5.3 供应商自测基线标准》四、功能兼容性要求）

| 模块 | 测试点 | 验收内容 |
|---|---|---|
| test_00_smoke_connectivity | （前置冒烟） | /models、最小 chat、错误 key 401/403、未知模型 4xx |
| test_01_protocol_format | #1 协议格式 | 非流式 chat.completion 结构完整；流式 SSE（text/event-stream、chunk 序列、[DONE]） |
| test_02_usage_fields | #2 usage 字段 | 非流式/流式/thinking 三场景 usage 含 prompt_tokens、completion_tokens、cached_tokens 且为整数 |
| test_03_thinking_mode | #3 thinking 模式 | enabled 含 reasoning_content；disabled 不含；流式两类 chunk |
| test_04_sampling_params | #4 采样参数 | temperature/top_p 接受性；max_tokens 小值精确生效；配置 `--official-*` 后 logprobs 分布与截断行为对照原厂 |
| test_05_streaming_metering | #5 流式与计量 | chunk 结构、finish_reason（stop/length）、流式与非流式 prompt_tokens 完全一致 |
| test_06_structured_output | #6 结构化输出 | json_object 输出合法 JSON；json_schema 符合 schema（不支持则 soft 记录） |
| test_07_tool_calls | #7 工具调用 | 单工具指定调用、多工具选择、并行 ≥2 tool_calls、流式分片重组、arguments 合法 JSON |
| test_08_error_codes | #8 错误码 | 401（错误 key）、400（非法参数）语义与结构化 error 体；429 突发观察（未限流则 soft 记录容量） |
| test_09_observability | #9 可观测性 | 响应体含非空 id；响应头 request 标识命中检查（soft） |
| test_10_timeout | #10 超时时间 | 数分钟流式不断流（日常）；完整 1 小时流式保活（`--include-heavy`） |

### 常用选项

```
--timeout 600             单请求读超时（秒）
--include-heavy           运行 #10 完整 1 小时流式保活验证
--official-base-url/--official-api-key/--official-model   #4 采样参数原厂对照（可选）
--report-dir DIR          报告输出目录（默认 reports/）
```

**原厂（智谱官方）对照配置示例**：

```bash
--official-base-url https://open.bigmodel.cn/api/paas/v4 \
--official-api-key <智谱 API Key> \
--official-model <原厂模型 id>
```

> URL 兼容说明：框架自动归一化 base url——已含版本路径（`/v1`、`/v4`）原样保留，否则补 `/v1`；误填完整端点 `.../chat/completions` 也会自动剥到 base（客户端同步兼容）。因此智谱的 `/api/paas/v4` 直接可用，无需手工改造。

## 缓存基线验收覆盖项（对齐《GLM-5.3 供应商自测基线标准》三、缓存基线）

| 用例编号 | 测试项 | 基线值 | 达标线（判定） | 默认执行 |
|---|---|---|---|---|
| CACHE-00 | 前置冒烟：连通性 / cached_tokens 字段 | — | /models 200；chat 200 且 usage 含 cached_tokens | ✅ |
| CACHE-01 | 缓存命中率（90% 前缀重复） | 87–90% | 命中率 = cached_tokens/prompt_tokens ≥ 80%，且 > 0 | ✅ |
| CACHE-02 | TTL（缓存存活时长） | ~10min（600s 仍命中） | warm 后间隔 60s 再请求仍命中（cached_tokens > 0） | ✅ |
| CACHE-03 | TTL 基线参考（600s 仍命中） | ~10min | 600s 后仍命中（cached_tokens > 0） | ❌ `--include-heavy` |

测试方法严格按文档：① Warm 发送 ~70k tokens prompt（开头嵌 nonce 隔离缓存命名空间）→ ② 等待 30s → ③ Probe 发相同前缀（前 90%）+ 不同尾部（10%）→ ④ 命中率 = cached_tokens / prompt_tokens ≥ 80%。冒烟不通过时大 token 用例自动 skip。

### 缓存基线常用选项

```
--warm-tokens 70000       warm prompt 目标 tokens 规模（字符级估算，实测以服务端 usage 为准）
--probe-delay 30          warm 后 probe 前等待秒数（文档步骤②）
--ttl-interval 60         CACHE-02 TTL 间隔秒数（达标线 ≥60s）
--ttl-full-interval 600   CACHE-03 TTL 间隔秒数（基线参考 600s，heavy）
--include-heavy           运行 CACHE-03（挂起约 10 分钟）
--timeout 600             单请求读超时（秒）
```

## Jenkins 远程触发

根目录 `Jenkinsfile` 为声明式流水线（choice 参数 `SUITE` 选择套件）：

- **套件选择**:`SUITE=engineering`（功能兼容性验收，含可选原厂对比）/ `SUITE=cache_ttl`（缓存基线验收，不比对官方）
- **公共参数**:`TESTER`/`MODEL`/`BASE_URL`/`API_KEY`
- **engineering 参数**:`ENG_FILTER`(-k 过滤）/`VENDOR_INCLUDE_HEAVY`/`OFFICIAL_INCLUDE_HEAVY`/`OFFICIAL_*`/`COMPARE_OFFICIAL`/`COMPARE_FILTER`
- **cache_ttl 参数**:`CACHE_FILTER`/`CACHE_INCLUDE_HEAVY`(CACHE-03 600s)/`CACHE_WARM_TOKENS`/`CACHE_PROBE_DELAY`/`CACHE_TTL_INTERVAL`/`CACHE_TTL_FULL_INTERVAL`
- **流程**：打印参数 → API 连通性预检（失败即终止）→ 环境检查（清残留 / git pull 记录代码版本 / uv venv）→ 按 SUITE 运行对应验收（engineering 可选原厂双跑对比）→ 报告拉取 → 按套件生成对应邮件（engineering 含对比汇总；cache_ttl 含基线满足 X/Y）→ 保留最近 20 构建
- **输出**：远程机 `builds/<suite>/<tester>/<model>/<构建号>/`

### Jenkins job 配置（一次性）

1. 新建 **Pipeline** job → **Pipeline script from SCM**：填本仓库地址与凭据，Script Path 填 `Jenkinsfile`；
2. 勾选「**触发远程构建**」并设置 Authentication Token（如 `gst-trigger-token`）。

### 远程触发命令

```bash
curl -X POST "https://<jenkins>/job/<job-name>/buildWithParameters?token=gst-trigger-token" \
    --user "<user>:<api-token>" \
    --data-urlencode "MODEL=glm-5.3" \
    --data-urlencode "BASE_URL=https://vendor.example.com" \
    --data-urlencode "API_KEY=sk-xxx" \
    --data-urlencode "TESTER=liwt"
```

> 本地脚本 `scripts/run_suite.sh` + `scripts/gen_stats.py` 与 Jenkins 解耦，可在任意 Linux 机器手动 `export` 环境变量（`SUITE` / `KST_*` / `ENG_*` 或 `CACHE_*`）后执行同一入口。

## 注意

- #4 采样参数"与原厂一致"类用例需配置 `OFFICIAL_*` 才执行对照，未配置时以 SKIPPED 标注（其余用例不受影响）。
- #8 的 429 语义依赖供应商限流阈值，突发 30 并发未触发限流时以 soft 记录容量信息，不算失败。
- 缓存基线（cache_ttl）单轮默认消耗约 28 万 tokens（2 用例 × warm+probe 各 ~70k，其中 probe 前缀命中）；CACHE-03 另加约 14 万 + 10 分钟挂起。请确认测试账户额度充足。
- 缓存命中率/TTL 实测依赖供应商前缀缓存实现；并发高峰期或缓存容量不足时命中率可能波动，不命中时按不达标判定。
- 本工程覆盖「三、缓存基线」与「四、功能兼容性要求」;TTFT/TPOT 基线、开源评测集不在本工程范围。
