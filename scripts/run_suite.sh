#!/usr/bin/env bash
# 测试套件执行入口（Jenkins 与本地共用，支持 engineering / cache_ttl / glm53selfcheck1）。
#
# 必需环境变量：SUITE / KST_BASE_URL / KST_API_KEY / KST_MODEL / KST_OUT_DIR
# engineering 可选：ENG_FILTER / ENG_INCLUDE_HEAVY / OFFICIAL_BASE_URL / OFFICIAL_API_KEY / OFFICIAL_MODEL
# cache_ttl  可选：CACHE_FILTER / CACHE_INCLUDE_HEAVY / CACHE_WARM_TOKENS / CACHE_PROBE_DELAY
#                   / CACHE_TTL_INTERVAL / CACHE_TTL_FULL_INTERVAL
# glm53selfcheck1 可选：与 engineering 相同的 ENG_* / OFFICIAL_* 环境变量
#                   （OFFICIAL_* 用于 #13 输入 Token 专项对齐对照端，未配置则 #13 SKIPPED）
# glm53stresscheck1 可选：STRESS_TIERS / STRESS_CONCURRENCY / STRESS_REQUESTS_PER_TIER
#                   / STRESS_OUTPUT_TOKENS / STRESS_NO_SHARED_PREFIX / STRESS_WARMUP_REQUESTS
set -u
cd "$(dirname "$0")/.."

# .venv 不存在且 uv 可用时自动创建并安装依赖，保证全周期在虚拟环境内运行
if [ ! -d ".venv" ]; then
    if command -v uv >/dev/null 2>&1; then
        echo "[run_suite] .venv 不存在，使用 uv 自动创建虚拟环境..."
        uv venv
        uv pip install -r requirements.txt
    else
        echo "[run_suite] 警告: .venv 不存在且未找到 uv，将使用系统 python 运行" >&2
    fi
fi
if [ -d ".venv" ]; then
    # shellcheck disable=SC1091
    source .venv/bin/activate
fi

: "${SUITE:?missing SUITE}"
: "${KST_BASE_URL:?missing KST_BASE_URL}"
: "${KST_API_KEY:?missing KST_API_KEY}"
: "${KST_MODEL:?missing KST_MODEL}"
: "${KST_OUT_DIR:?missing KST_OUT_DIR}"
mkdir -p "${KST_OUT_DIR}"

if [ "${SUITE}" != "engineering" ] && [ "${SUITE}" != "cache_ttl" ] && [ "${SUITE}" != "glm53selfcheck1" ] && [ "${SUITE}" != "glm53stresscheck1" ]; then
    echo "未知 SUITE: ${SUITE}（本仓库支持 engineering / cache_ttl / glm53selfcheck1 / glm53stresscheck1）" >&2
    exit 2
fi

ARGS=(--base-url "${KST_BASE_URL}" --api-key "${KST_API_KEY}" --model "${KST_MODEL}"
      --report-dir "${KST_OUT_DIR}")

if [ "${SUITE}" = "engineering" ] || [ "${SUITE}" = "glm53selfcheck1" ]; then
    # glm53selfcheck1 复用同一组 ENG_*/OFFICIAL_* 参数（OFFICIAL_* 供 #13 Token 对齐）
    if [ -n "${ENG_FILTER:-}" ]; then
        ARGS=(-k "${ENG_FILTER}" "${ARGS[@]}")
    fi
    if [ "${ENG_INCLUDE_HEAVY:-false}" = "true" ]; then
        ARGS+=(--include-heavy)
    fi
    if [ -n "${OFFICIAL_BASE_URL:-}" ]; then
        ARGS+=(--official-base-url "${OFFICIAL_BASE_URL}")
    fi
    if [ -n "${OFFICIAL_API_KEY:-}" ]; then
        ARGS+=(--official-api-key "${OFFICIAL_API_KEY}")
    fi
    if [ -n "${OFFICIAL_MODEL:-}" ]; then
        ARGS+=(--official-model "${OFFICIAL_MODEL}")
    fi
elif [ "${SUITE}" = "cache_ttl" ]; then
    if [ -n "${CACHE_FILTER:-}" ]; then
        ARGS=(-k "${CACHE_FILTER}" "${ARGS[@]}")
    fi
    if [ "${CACHE_INCLUDE_HEAVY:-false}" = "true" ]; then
        ARGS+=(--include-heavy)
    fi
    if [ -n "${CACHE_WARM_TOKENS:-}" ]; then
        ARGS+=(--warm-tokens "${CACHE_WARM_TOKENS}")
    fi
    if [ -n "${CACHE_PROBE_DELAY:-}" ]; then
        ARGS+=(--probe-delay "${CACHE_PROBE_DELAY}")
    fi
    if [ -n "${CACHE_TTL_INTERVAL:-}" ]; then
        ARGS+=(--ttl-interval "${CACHE_TTL_INTERVAL}")
    fi
    if [ -n "${CACHE_TTL_FULL_INTERVAL:-}" ]; then
        ARGS+=(--ttl-full-interval "${CACHE_TTL_FULL_INTERVAL}")
    fi
elif [ "${SUITE}" = "glm53stresscheck1" ]; then
    if [ -n "${STRESS_TIERS:-}" ]; then
        ARGS+=(--stress-tiers "${STRESS_TIERS}")
    fi
    if [ -n "${STRESS_CONCURRENCY:-}" ]; then
        ARGS+=(--stress-concurrency "${STRESS_CONCURRENCY}")
    fi
    if [ -n "${STRESS_REQUESTS_PER_TIER:-}" ]; then
        ARGS+=(--stress-requests-per-tier "${STRESS_REQUESTS_PER_TIER}")
    fi
    if [ -n "${STRESS_OUTPUT_TOKENS:-}" ]; then
        ARGS+=(--stress-output-tokens "${STRESS_OUTPUT_TOKENS}")
    fi
    if [ -n "${STRESS_WARMUP_REQUESTS:-}" ]; then
        ARGS+=(--stress-warmup-requests "${STRESS_WARMUP_REQUESTS}")
    fi
    if [ "${STRESS_NO_SHARED_PREFIX:-false}" = "true" ]; then
        ARGS+=(--stress-no-shared-prefix)
    fi
fi

# 打印执行命令时脱敏 API key（避免完整 key 写入 Jenkins 控制台日志）
echo "[run_suite] python run_tests.py ${SUITE} ${ARGS[*]}" | sed -E 's/(--api-key|--official-api-key) [^ ]+/\1 ****/g'
RC=0
python run_tests.py "${SUITE}" "${ARGS[@]}" || RC=$?

python scripts/gen_stats.py "${KST_OUT_DIR}" "${SUITE}" "${RC}"
echo "[run_suite] suite=${SUITE} exit_code=${RC}"
exit "${RC}"
