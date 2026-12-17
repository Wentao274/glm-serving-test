pipeline {
    agent {
        label 'master'
    }

    options {
        disableConcurrentBuilds()
    }

    parameters {
        choice(name: 'SUITE', choices: ['glm53selfcheck1', 'engineering', 'cache_ttl', 'glm53stresscheck1'], description: '测试套件（默认 glm53selfcheck1）：glm53selfcheck1=自测二功能兼容性验收（1201 五）/ engineering=功能兼容性验收（1116 四）/ cache_ttl=缓存基线验收（三）/ glm53stresscheck1=性能基线验收（1201 二 TTFT、三 TPOT）')
        string(name: 'TESTER', defaultValue: 'liwt', description: '测试人员名称（必填）')
        string(name: 'MODEL', defaultValue: 'glm-5.3', description: '被测供应商模型名（必填，即 /v1/models 返回的 id 或供应商约定名）')
        string(name: 'BASE_URL', defaultValue: 'https://codingplan-staging.alayanew.com:26443', description: '供应商 API 根地址（默认 https://codingplan-staging.alayanew.com:26443，可覆盖；可不带 /v1，流水线自动拼接）')
        password(name: 'API_KEY', defaultValue: '', description: '供应商 API Key（必填）')

        // ---------------- 工程验收参数（SUITE=engineering / glm53selfcheck1 时生效） ----------------
        string(name: 'ENG_FILTER', defaultValue: '', description: 'pytest -k 过滤表达式（空=全量），如 "test_07"、"test_05 or test_06"')
        string(name: 'SELFCHECK_CATEGORY', defaultValue: '', description: '自测二检查项类别（01~16，支持逗号多选如 03、03,05,07，空=全量。01 三协议/02 usage/03 思考/04 采样/05 流式/06 结构化/07 工具闭环/08 错误码/09 边界/10 可观测/11 超时/12 模态/13 Token对齐/14 历史回填/15 缓存/16 内置扩展；优先级高于 ENG_FILTER')
        booleanParam(name: 'VENDOR_INCLUDE_HEAVY', defaultValue: false, description: '供应商侧：运行重负载用例（#10 完整 1 小时流式保活验证）')
        booleanParam(name: 'OFFICIAL_INCLUDE_HEAVY', defaultValue: false, description: '官方侧：运行重负载用例（不开启则官方侧 heavy 用例标记为 SKIPPED 跳过）')
        string(name: 'OFFICIAL_BASE_URL', defaultValue: 'https://open.bigmodel.cn/api', description: '官方 API 统一根地址（默认智谱 https://open.bigmodel.cn/api，可覆盖；三协议端点自动拼接：Chat→/paas/v4/chat/completions、Responses→/v1/responses、Messages→/anthropic/v1/messages。用于 #4 采样对照、COMPARE_OFFICIAL 双跑及 #13 输入 Token 对齐')
        password(name: 'OFFICIAL_API_KEY', defaultValue: '', description: '官方 API Key（可选）')
        string(name: 'OFFICIAL_MODEL', defaultValue: 'glm-5.3', description: '官方模型名（默认 glm-5.3，可覆盖为其他原厂模型 id，以官方 /models 返回为准）')
        booleanParam(name: 'COMPARE_OFFICIAL', defaultValue: false, description: '开启后全量用例在官方渠道再跑一遍并逐用例对比（默认不比对；需配置 OFFICIAL_*）')
        string(name: 'COMPARE_FILTER', defaultValue: '', description: '对比模式的用例范围（-k 表达式，空=全量；设置后两侧均按此范围执行。示例："test_05 or test_07" 只对比流式计量与工具调用）')

        // ---------------- 缓存基线参数（SUITE=cache_ttl 时生效） ----------------
        string(name: 'CACHE_FILTER', defaultValue: '', description: 'pytest -k 过滤表达式（空=全量），如 "cache_01"、"cache_01 or cache_02"')
        booleanParam(name: 'CACHE_INCLUDE_HEAVY', defaultValue: false, description: '运行 CACHE-03 TTL 600s 基线参考验证（挂起约 10 分钟；不开启则该用例 SKIPPED）')
        string(name: 'CACHE_WARM_TOKENS', defaultValue: '70000', description: 'warm prompt 目标 tokens 规模（默认 70000）')
        string(name: 'CACHE_PROBE_DELAY', defaultValue: '30', description: 'warm 后 probe 前等待秒数（文档步骤②，默认 30）')
        string(name: 'CACHE_TTL_INTERVAL', defaultValue: '60', description: 'CACHE-02 TTL 间隔秒数（达标线 ≥60s，默认 60）')
        string(name: 'CACHE_TTL_FULL_INTERVAL', defaultValue: '600', description: 'CACHE-03 TTL 间隔秒数（基线参考 600s，默认 600）')

        // ---------------- 性能基线参数（SUITE=glm53stresscheck1 时生效） ----------------
        string(name: 'STRESS_TIERS', defaultValue: '16k,64k,100k', description: '输入长度档位（逗号分隔，区间下限），默认 16k,64k,100k（Checklist 口径；可覆盖为标准档 10k,32k,64k,128k,200k 或任意 <N>k）')
        string(name: 'STRESS_CONCURRENCY', defaultValue: '10', description: '并发数（默认 10，与 PDF 测试条件一致）')
        string(name: 'STRESS_REQUESTS_PER_TIER', defaultValue: '10', description: '每档请求数（默认 10（Checklist 每档 10 次）；可覆盖为并发数×5=50 或其他值）')
        string(name: 'STRESS_OUTPUT_TOKENS', defaultValue: '512', description: 'max_tokens 输出长度（默认 512，与 PDF 一致）')
        string(name: 'STRESS_WARMUP_REQUESTS', defaultValue: '0', description: '每档预热请求数（与正式请求同构、促使前缀缓存建立并消除冷启动，不计入统计；默认 0=不预热，可按需设置为 >0）')
        booleanParam(name: 'STRESS_NO_SHARED_PREFIX', defaultValue: false, description: '每请求全独立 prompt（不共享前缀，测冷启动 TTFT；默认共享 95% 前缀利用缓存降本）')

        // ---------------- 通用 ----------------
        string(name: 'DESCRIPTION', defaultValue: '', description: '被测服务的描述信息（仅用于邮件展示）')
        text(name: 'RECIPIENTS', defaultValue: 'liwt@zetyun.com', description: '测试报告邮件接收者（逗号分隔）')
        string(name: 'WORK_DIR', defaultValue: '/dingofs/data2/userdata/liwt/maas-image/glm-serving-test', description: '远程测试机上的仓库目录，请不要改动')
    }

    environment {
        SSH_CREDENTIALS = 'HOST_SSH_KEY'
        REMOTE_HOST = '10.201.132.50'
        REMOTE_USER = 'root'
        // 报告输出分层：builds/<suite>/<tester>/<model>/<build号>/
        BUILD_OUTPUT_DIR = "builds/${params.SUITE}/${params.TESTER}/${params.MODEL.replaceAll('[^A-Za-z0-9._-]', '_')}/${BUILD_NUMBER}"
        // BASE_URL 版本感知归一化（见文件底部 normalizeBaseUrl）
        BASE_URL_V1 = "${normalizeBaseUrl(params.BASE_URL)}"
    }

    stages {
        stage('打印测试参数') {
            steps {
                script {
                    // 参数防呆：-k 过滤必须是 pytest -k 表达式（用例名/编号与 and/or/not 组合），
                    // 不接受自由文本（常见误填：把描述句子填进 FILTER）
                    def validateKExpr = { String name, String val ->
                        if (val?.trim() && !(val ==~ /^[A-Za-z0-9_\.\[\]"'\s\(\)\-]+$/)) {
                            error("参数 ${name} 不是合法的 pytest -k 表达式: '${val}'。" +
                                  "-k 按用例名过滤，示例: test_05、test_05 or test_12、not test_05。" +
                                  "描述性文字请填 DESCRIPTION 参数；全量执行请留空。")
                        }
                    }
                    validateKExpr('ENG_FILTER', params.ENG_FILTER)
                    validateKExpr('COMPARE_FILTER', params.COMPARE_FILTER)
                    validateKExpr('CACHE_FILTER', params.CACHE_FILTER)
                    def suiteLabel = (params.SUITE == 'cache_ttl') ? 'GLM-5.3 缓存基线验收' : 'GLM-5.3 功能兼容性验收'
                    println("========================================")
                    println("=== ${suiteLabel}测试参数 ===")
                    println("========================================")
                    println("测试套件:     ${params.SUITE}")
                    println("测试人员:     ${params.TESTER}")
                    println("模型名称:     ${params.MODEL}")
                    println("BASE_URL:     ${params.BASE_URL}  (→ ${env.BASE_URL_V1})")
                    if (params.SUITE == 'cache_ttl') {
                        println("用例过滤:     ${params.CACHE_FILTER ?: '(全量)'}")
                        println("TTL 600s:   ${params.CACHE_INCLUDE_HEAVY}")
                        println("Warm 规模:    ${params.CACHE_WARM_TOKENS} tokens")
                        println("Probe 等待:   ${params.CACHE_PROBE_DELAY}s")
                        println("TTL 间隔:     ${params.CACHE_TTL_INTERVAL}s / 基线参考 ${params.CACHE_TTL_FULL_INTERVAL}s")
                    } else if (params.SUITE == 'glm53stresscheck1') {
                        println("输入档位:     ${params.STRESS_TIERS}")
                        println("并发数:       ${params.STRESS_CONCURRENCY}")
                        println("每档请求数:   ${params.STRESS_REQUESTS_PER_TIER ?: '(并发×5)'}")
                        println("输出长度:     ${params.STRESS_OUTPUT_TOKENS}")
                        println("每档预热:     ${params.STRESS_WARMUP_REQUESTS} 请求（不计入统计）")
                        println("独立 prompt:  ${params.STRESS_NO_SHARED_PREFIX}")
                    } else if (params.SUITE == 'glm53selfcheck1') {
                        println("用例过滤:     ${params.SELFCHECK_CATEGORY?.trim() ? "类别 ${params.SELFCHECK_CATEGORY}" : (params.ENG_FILTER ?: '(全量)')}")
                        println("重负载(#9/#11/#15):  ${params.VENDOR_INCLUDE_HEAVY}")
                        println("官方对照端(#13): ${params.OFFICIAL_BASE_URL ? params.OFFICIAL_BASE_URL : '(未配置，#13 SKIPPED)'}")
                        println("官方双跑对比: ${params.COMPARE_OFFICIAL ? "开启（范围: ${params.COMPARE_FILTER ?: '(全量)'}）" : '关闭'}")
                    } else {
                        println("用例过滤:     ${params.ENG_FILTER ?: '(全量)'}")
                        println("供应商重负载: ${params.VENDOR_INCLUDE_HEAVY}")
                        println("官方重负载:   ${params.OFFICIAL_INCLUDE_HEAVY}")
                        println("官方对照:     ${params.OFFICIAL_BASE_URL ? params.OFFICIAL_BASE_URL : '(不启用)'}")
                        println("官方双跑对比: ${params.COMPARE_OFFICIAL ? "开启（范围: ${params.COMPARE_FILTER ?: '(全量)'}）" : '关闭'}")
                    }
                    println("服务描述:     ${params.DESCRIPTION ?: '(无)'}")
                    println("邮件接收者:   ${params.RECIPIENTS}")
                    println("工作目录:     ${params.WORK_DIR}")
                    println("构建编号:     #${BUILD_NUMBER}")
                    println("========================================")
                }
            }
        }

        stage('API 连通性预检') {
            steps {
                sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                    script {
                        def apiKey = params.API_KEY?.toString()?.trim()
                        if (!apiKey) { apiKey = 'EMPTY' }
                        try {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -o pipefail
{
    echo "=== 检查 API 连通性 (/v1/models) ==="
    HTTP_CODE=\$(curl -s --connect-timeout 10 -m 30 -o /dev/null -w "%{http_code}" -H "Authorization: Bearer ${apiKey}" ${env.BASE_URL_V1}/models)
    if [ "\${HTTP_CODE}" != "200" ]; then
        echo "ERROR: API 连通性检查失败, HTTP状态码: \${HTTP_CODE}, URL: ${env.BASE_URL_V1}/models"
        exit 1
    fi
    echo "API /models 连通性检查通过, HTTP状态码: \${HTTP_CODE}"

    echo "=== 检查 Chat Completions 接口 ==="
    CHAT_RESP=\$(curl -s --connect-timeout 10 -m 60 -w "\\n%{http_code}" ${env.BASE_URL_V1}/chat/completions \\
        -H "Content-Type: application/json" \\
        -H "Authorization: Bearer ${apiKey}" \\
        -d '{"model":"${params.MODEL}","messages":[{"role":"user","content":"hello"}],"max_tokens":10}')
    CHAT_HTTP_CODE=\$(echo "\${CHAT_RESP}" | tail -1)
    if [ "\${CHAT_HTTP_CODE}" != "200" ]; then
        echo "ERROR: Chat Completions 接口检查失败, HTTP状态码: \${CHAT_HTTP_CODE}"
        echo "响应内容: \$(echo "\${CHAT_RESP}" | head -n -1)"
        exit 1
    fi
    echo "Chat Completions 接口检查通过, HTTP状态码: \${CHAT_HTTP_CODE}"
} 2>&1 | tee /tmp/gst_connectivity_${BUILD_NUMBER}.log
ENDSSH
"""
                        } catch (Exception e) {
                            env.CONNECTIVITY_FAILED = 'true'
                            currentBuild.result = 'UNSTABLE'
                            println("=== API 连通性预检失败,后续阶段将跳过 ===")
                        }
                    }
                }
            }
        }

        stage('环境检查') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' }
            }
            steps {
                sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                    sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
echo "工作目录: \$(pwd)"

echo "=== 清理残留测试进程（仅限本仓库 ${params.WORK_DIR}）==="
# 唯一性筛选：进程名匹配后，必须再核对进程工作目录(/proc/<pid>/cwd)属于
# 本仓库 WORK_DIR，避免误杀其他仓库同名脚本(run_tests.py/run_suite.sh)进程
kill_repo_residual() {
    FOUND=""
    for PID in \$(pgrep -f "run_tests\\.py|run_suite\\.sh" 2>/dev/null | grep -vE "jenkins|durable|@tmp" || true); do
        PCWD=\$(readlink "/proc/\${PID}/cwd" 2>/dev/null || true)
        case "\${PCWD}" in
            ${params.WORK_DIR}|${params.WORK_DIR}/*)
                FOUND="\${FOUND} \${PID}"
                ;;
            *)
                [ -n "\${PCWD}" ] && echo "跳过非本仓库进程: pid=\${PID} cwd=\${PCWD}"
                ;;
        esac
    done
    if [ -n "\${FOUND}" ]; then
        echo "本仓库残留进程:\${FOUND}"
        echo "\${FOUND}" | xargs -r kill "\$1" 2>/dev/null || true
        return 0
    fi
    return 1
}
if kill_repo_residual -TERM; then
    sleep 3
    if kill_repo_residual -KILL; then
        sleep 1
    fi
    echo "残留进程清理完成"
else
    echo "未发现本仓库残留进程"
fi

echo "=== 同步代码 ==="
mkdir -p ${BUILD_OUTPUT_DIR}
BEFORE=\$(git rev-parse --short HEAD 2>/dev/null || echo unknown)
echo "同步前代码: \${BEFORE}"
# TLS/网络抖动常见，重试 3 次后才认定同步失败
SYNC_STATUS="failed"
for i in 1 2 3; do
    if git pull --ff-only; then
        SYNC_STATUS="ok"
        break
    fi
    echo "git pull 第 \${i} 次失败，5s 后重试..."
    sleep 5
done
AFTER=\$(git rev-parse --short HEAD 2>/dev/null || echo unknown)
echo "同步后代码: \${AFTER} (git pull: \${SYNC_STATUS})"
{
    echo "githash=\${AFTER}"
    echo "gitbefore=\${BEFORE}"
    echo "gitsync=\${SYNC_STATUS}"
} > ${BUILD_OUTPUT_DIR}/code_version.properties
if [ "\${SYNC_STATUS}" = "failed" ]; then
    echo "警告: git pull 失败，本次将使用旧代码 \${AFTER} 继续测试（结果按旧代码口径）"
fi

echo "=== 检查并创建虚拟环境 ==="
if [ ! -d ".venv" ]; then
    echo "虚拟环境不存在，创建虚拟环境..."
    uv venv
fi
source .venv/bin/activate
uv pip install -r requirements.txt
deactivate
echo "=== 环境检查完成 ==="
ENDSSH"""
                }
            }
        }

        stage('运行功能兼容性验收') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' && params.SUITE == 'engineering' }
            }
            steps {
                script {
                    def apiKey = params.API_KEY?.toString()?.trim()
                    if (!apiKey) { apiKey = 'EMPTY' }
                    def officialKey = params.OFFICIAL_API_KEY?.toString()?.trim() ?: ''
                    def engFilter = (params.COMPARE_OFFICIAL && params.COMPARE_FILTER?.trim()) ? params.COMPARE_FILTER : params.ENG_FILTER
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
mkdir -p ${BUILD_OUTPUT_DIR}

export SUITE="engineering"
export KST_BASE_URL="${env.BASE_URL_V1}"
export KST_API_KEY="${apiKey}"
export KST_MODEL="${params.MODEL}"
export KST_OUT_DIR="${params.WORK_DIR}/${BUILD_OUTPUT_DIR}"
export ENG_FILTER="${engFilter}"
export ENG_INCLUDE_HEAVY="${params.VENDOR_INCLUDE_HEAVY}"
export OFFICIAL_BASE_URL="${params.OFFICIAL_BASE_URL}"
export OFFICIAL_API_KEY="${officialKey}"
export OFFICIAL_MODEL="${params.OFFICIAL_MODEL}"

bash scripts/run_suite.sh
ENDSSH"""
                        }
                    }
                }
            }
        }

        stage('运行自测二功能兼容性验收') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' && params.SUITE == 'glm53selfcheck1' }
            }
            steps {
                script {
                    def apiKey = params.API_KEY?.toString()?.trim()
                    if (!apiKey) { apiKey = 'EMPTY' }
                    def officialKey = params.OFFICIAL_API_KEY?.toString()?.trim() ?: ''
                    // SELFCHECK_CATEGORY（01~16 编号，支持逗号多选）优先于 ENG_FILTER：
                    // 自动映射为 pytest -k 模块过滤表达式（test_01~test_16），无需 pytest marker
                    def engFilter = params.ENG_FILTER
                    if (params.SELFCHECK_CATEGORY?.trim()) {
                        def cats = params.SELFCHECK_CATEGORY.split(',').collect { it.trim() }.findAll { it }
                        def invalid = cats.findAll { !(it ==~ /^(0[1-9]|1[0-6])$/) }
                        if (invalid) {
                            error("SELFCHECK_CATEGORY 含非法类别编号: ${invalid}（允许 01~16，支持逗号多选）")
                        }
                        engFilter = cats.collect { "test_${it}" }.join(' or ')
                    }
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
mkdir -p ${BUILD_OUTPUT_DIR}

export SUITE="glm53selfcheck1"
export KST_BASE_URL="${env.BASE_URL_V1}"
export KST_API_KEY="${apiKey}"
export KST_MODEL="${params.MODEL}"
export KST_OUT_DIR="${params.WORK_DIR}/${BUILD_OUTPUT_DIR}"
export ENG_FILTER="${engFilter}"
export ENG_INCLUDE_HEAVY="${params.VENDOR_INCLUDE_HEAVY}"
export OFFICIAL_BASE_URL="${params.OFFICIAL_BASE_URL}"
export OFFICIAL_API_KEY="${officialKey}"
export OFFICIAL_MODEL="${params.OFFICIAL_MODEL}"

bash scripts/run_suite.sh
ENDSSH"""
                        }
                    }
                }
            }
        }

        stage('运行缓存基线验收') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' && params.SUITE == 'cache_ttl' }
            }
            steps {
                script {
                    def apiKey = params.API_KEY?.toString()?.trim()
                    if (!apiKey) { apiKey = 'EMPTY' }
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
mkdir -p ${BUILD_OUTPUT_DIR}

export SUITE="cache_ttl"
export KST_BASE_URL="${env.BASE_URL_V1}"
export KST_API_KEY="${apiKey}"
export KST_MODEL="${params.MODEL}"
export KST_OUT_DIR="${params.WORK_DIR}/${BUILD_OUTPUT_DIR}"
export CACHE_FILTER="${params.CACHE_FILTER}"
export CACHE_INCLUDE_HEAVY="${params.CACHE_INCLUDE_HEAVY}"
export CACHE_WARM_TOKENS="${params.CACHE_WARM_TOKENS}"
export CACHE_PROBE_DELAY="${params.CACHE_PROBE_DELAY}"
export CACHE_TTL_INTERVAL="${params.CACHE_TTL_INTERVAL}"
export CACHE_TTL_FULL_INTERVAL="${params.CACHE_TTL_FULL_INTERVAL}"

bash scripts/run_suite.sh
ENDSSH"""
                        }
                    }
                }
            }
        }

        stage('运行性能基线验收(TTFT/TPOT)') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' && params.SUITE == 'glm53stresscheck1' }
            }
            steps {
                script {
                    def apiKey = params.API_KEY?.toString()?.trim()
                    if (!apiKey) { apiKey = 'EMPTY' }
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
mkdir -p ${BUILD_OUTPUT_DIR}

export SUITE="glm53stresscheck1"
export KST_BASE_URL="${env.BASE_URL_V1}"
export KST_API_KEY="${apiKey}"
export KST_MODEL="${params.MODEL}"
export KST_OUT_DIR="${params.WORK_DIR}/${BUILD_OUTPUT_DIR}"
export STRESS_TIERS="${params.STRESS_TIERS}"
export STRESS_CONCURRENCY="${params.STRESS_CONCURRENCY}"
export STRESS_REQUESTS_PER_TIER="${params.STRESS_REQUESTS_PER_TIER}"
export STRESS_OUTPUT_TOKENS="${params.STRESS_OUTPUT_TOKENS}"
export STRESS_WARMUP_REQUESTS="${params.STRESS_WARMUP_REQUESTS}"
export STRESS_NO_SHARED_PREFIX="${params.STRESS_NO_SHARED_PREFIX}"

bash scripts/run_suite.sh
ENDSSH"""
                        }
                    }
                }
            }
        }

        stage('官方渠道对比执行') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' && params.SUITE in ['engineering', 'glm53selfcheck1'] && params.COMPARE_OFFICIAL }
            }
            steps {
                script {
                    if (!params.OFFICIAL_BASE_URL?.trim() || !params.OFFICIAL_API_KEY?.toString()?.trim() || !params.OFFICIAL_MODEL?.trim()) {
                        println("=== COMPARE_OFFICIAL 已启用但 OFFICIAL_* 未完整配置，跳过官方对比执行 ===")
                        return
                    }
                    def officialBaseV1 = normalizeBaseUrl(params.OFFICIAL_BASE_URL)
                    def officialKey = params.OFFICIAL_API_KEY.toString().trim()
                    def engFilter = (params.COMPARE_OFFICIAL && params.COMPARE_FILTER?.trim()) ? params.COMPARE_FILTER : params.ENG_FILTER
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                            sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
set -e
cd ${params.WORK_DIR}
mkdir -p ${BUILD_OUTPUT_DIR}/official

export SUITE="${params.SUITE}"
export KST_BASE_URL="${officialBaseV1}"
export KST_API_KEY="${officialKey}"
export KST_MODEL="${params.OFFICIAL_MODEL}"
export KST_OUT_DIR="${params.WORK_DIR}/${BUILD_OUTPUT_DIR}/official"
export KST_LANE="official"
export ENG_FILTER="${engFilter}"
export ENG_INCLUDE_HEAVY="${params.OFFICIAL_INCLUDE_HEAVY}"

RC=0
bash scripts/run_suite.sh || RC=\$?
# 无论对比执行成败都生成对比报告（set -e 下 run_suite 失败不应阻断 gen_compare）
python scripts/gen_compare.py ${BUILD_OUTPUT_DIR} ${params.SUITE}
echo "official run rc=\${RC}"
exit \${RC}
ENDSSH"""
                        }
                    }
                }
            }
        }

        stage('拉取报告到Jenkins') {
            when {
                expression { env.CONNECTIVITY_FAILED != 'true' }
            }
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                        sh """
mkdir -p reports/${BUILD_NUMBER}
if ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} "[ -d ${params.WORK_DIR}/${BUILD_OUTPUT_DIR} ]"; then
    ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} "tar -czf /tmp/gst_${BUILD_NUMBER}.tar.gz -C ${params.WORK_DIR}/${BUILD_OUTPUT_DIR} ."
    scp -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST}:/tmp/gst_${BUILD_NUMBER}.tar.gz ./reports/${BUILD_NUMBER}/
    tar -xzf ./reports/${BUILD_NUMBER}/gst_${BUILD_NUMBER}.tar.gz -C ./reports/${BUILD_NUMBER}/
    ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} "rm -f /tmp/gst_${BUILD_NUMBER}.tar.gz"
    echo "=== 拉取结果 ==="
    ls -la ./reports/${BUILD_NUMBER}/
else
    echo "警告: 远程输出目录 ${params.WORK_DIR}/${BUILD_OUTPUT_DIR} 不存在，跳过报告拉取"
fi
"""
                    }
                }
            }
        }

        stage('发送邮件') {
            steps {
                catchError(buildResult: 'UNSTABLE', stageResult: 'FAILURE') {
                    script {
                        def stats = [:]
                        def statsFile = "reports/${BUILD_NUMBER}/stats.properties"
                        if (fileExists(statsFile)) {
                            readFile(file: statsFile, encoding: 'UTF-8').split('\n').each { line ->
                                def matcher = line.trim() =~ /^([A-Za-z]+)=(.*)$/
                                if (matcher.matches()) {
                                    stats[matcher.group(1)] = matcher.group(2)
                                }
                            }
                        }

                        // 测试代码版本（git pull 同步结果）
                        def codeVer = [:]
                        def codeVerFile = "reports/${BUILD_NUMBER}/code_version.properties"
                        if (fileExists(codeVerFile)) {
                            readFile(file: codeVerFile, encoding: 'UTF-8').split('\n').each { line ->
                                def m = line.trim() =~ /^([A-Za-z]+)=(.*)$/
                                if (m.matches()) {
                                    codeVer[m.group(1)] = m.group(2)
                                }
                            }
                        }
                        def gitSyncFailed = (codeVer.gitsync == 'failed')

                        // 供应商 vs 官方 对比汇总
                        def cmp = [:]
                        def cmpFile = "reports/${BUILD_NUMBER}/compare.properties"
                        if (fileExists(cmpFile)) {
                            readFile(file: cmpFile, encoding: 'UTF-8').split('\n').each { line ->
                                def m = line.trim() =~ /^([A-Za-z]+)=(.*)$/
                                if (m.matches()) {
                                    cmp[m.group(1)] = m.group(2)
                                }
                            }
                        }
                        def compareSection = ''
                        if (params.SUITE in ['cache_ttl', 'glm53stresscheck1']) {
                            // cache_ttl / glm53stresscheck1 套件不与官方比对
                            compareSection = ''
                        } else if (!cmp && params.COMPARE_OFFICIAL) {
                            // 显式说明官方对比缺失原因，便于排查（不再静默省略）
                            def reason = !params.OFFICIAL_BASE_URL?.trim() ? '未配置 OFFICIAL_BASE_URL'
                                : !params.OFFICIAL_API_KEY?.toString()?.trim() ? '未配置 OFFICIAL_API_KEY'
                                : !params.OFFICIAL_MODEL?.trim() ? '未配置 OFFICIAL_MODEL'
                                : '官方执行阶段未产出 compare.properties（请查看「官方渠道对比执行」阶段日志：gen_compare 是否执行、两侧报告是否生成）'
                            compareSection = """
<div style="background-color: #ff9800; color: white; padding: 12px 15px; border-radius: 4px; margin-bottom: 12px;">
    <strong>官方对比未生成</strong>：COMPARE_OFFICIAL 已开启，但未找到对比结果。原因：${reason}。
</div>"""
                        } else if (!params.COMPARE_OFFICIAL) {
                            compareSection = """
<p style="color:#6b7280">官方对比未启用（COMPARE_OFFICIAL=false，如需双跑对比请开启并配置 OFFICIAL_*）。</p>"""
                        }
                        if (cmp) {
                            compareSection = """
<h2>供应商 vs 官方 对比汇总</h2>
<table>
    <tr><th></th><th>总用例</th><th>通过</th><th>通过率</th></tr>
    <tr><th>供应商</th><td>${cmp.vendortotal}</td><td>${cmp.vendorpassed}</td><td>${cmp.vendorrate}%</td></tr>
    <tr><th>官方</th><td>${cmp.officialtotal}</td><td>${cmp.officialpassed}</td><td>${cmp.officialrate}%</td></tr>
    <tr><th>双边均通过</th><td colspan="2">${cmp.bothpass}</td></tr>
    <tr><th>仅供应商失败</th><td colspan="2" style="color:#dc2626">${cmp.vendoronlyfail}</td></tr>
    <tr><th>仅官方失败</th><td colspan="2">${cmp.officialonlyfail}</td></tr>
    <tr><th>双边均失败</th><td colspan="2">${cmp.bothfail}</td></tr>
</table>
<p>逐用例对比见附件 <strong>*_compare_*.html</strong>；两侧完整报告见附件（供应商 对比报告 *_compare_*.html）。</p>"""
                        }

                        def reportFile = sh(script: "ls reports/${BUILD_NUMBER}/${params.SUITE}_*/*_report_*.html 2>/dev/null | head -1", returnStdout: true).trim()

                        def fallbackStyle = "body { font-family: 'Segoe UI', 'Microsoft YaHei', Arial, sans-serif; margin: 0 auto; max-width: 1080px; padding: 20px 32px; color: #1f2937; background: #eef1f6; font-size: 14px; line-height: 1.7; }\ntable { border-collapse: collapse; width: 100%; margin: 14px 0 18px; background: #ffffff; font-size: 13px; border: 1px solid #d8dfeb; }\nth { background: #e3edfc; color: #1e3a8a; font-weight: 600; }\nth, td { border: 1px solid #d8dfeb; padding: 6px 12px; text-align: left; vertical-align: top; }\n.email-footer { margin-top: 24px; padding: 12px 15px; background-color: #f9f9f9; border-radius: 3px; color: #666; font-size: 12px; }"

                        def connectivityFailed = (env.CONNECTIVITY_FAILED == 'true')
                        def resultLabel = connectivityFailed ? '连通性预检未通过' : (stats.result ?: (currentBuild.currentResult == 'SUCCESS' ? 'PASS' : 'FAIL'))
                        def rateLabel = stats.rate ? "${stats.rate}%" : 'N/A'
                        def bannerColor = (resultLabel == 'PASS') ? '#4CAF50' : '#f44336'
                        def isCache = (params.SUITE == 'cache_ttl')
                        def isSelfcheck = (params.SUITE == 'glm53selfcheck1')
                        def isStress = (params.SUITE == 'glm53stresscheck1')
                        def suiteLabel = isCache ? '缓存基线验收 (cache_ttl)'
                            : isSelfcheck ? '自测二功能兼容性验收 (glm53selfcheck1，1201 五、16 检查项)'
                            : isStress ? '性能基线验收 (glm53stresscheck1，1201 二 TTFT、三 TPOT)'
                            : '功能兼容性验收 (engineering)'
                        def subjectLabel = isCache ? 'GLM-5.3缓存基线验收'
                            : isSelfcheck ? 'GLM-5.3自测二功能兼容性验收'
                            : isStress ? 'GLM-5.3性能基线验收'
                            : 'GLM-5.3功能兼容性验收'
                        def filterRow = isCache
                            ? "<tr><th>用例过滤</th><td>${params.CACHE_FILTER ?: '(全量)'}</td></tr>"
                            : isSelfcheck
                            ? "<tr><th>检查项类别</th><td>${params.SELFCHECK_CATEGORY?.trim() ? params.SELFCHECK_CATEGORY : (params.ENG_FILTER ?: '(全量)')}</td></tr>"
                            : isStress
                            ? "<tr><th>输入档位</th><td>${params.STRESS_TIERS}</td></tr>"
                            : "<tr><th>用例过滤</th><td>${params.ENG_FILTER ?: '(全量)'}</td></tr>"
                        def heavyRow = isCache
                            ? "<tr><th>TTL 600s 基线参考用例</th><td>${params.CACHE_INCLUDE_HEAVY ? '执行' : '跳过（CACHE-03 SKIPPED）'}</td></tr>"
                            : isSelfcheck
                            ? "<tr><th>重负载用例</th><td>#11 一小时流式 + #15 缓存生命周期(约38.5万tokens): ${params.VENDOR_INCLUDE_HEAVY}；官方对照端(#13 Token 对齐): ${params.OFFICIAL_BASE_URL ? '已配置' : '未配置（#13 SKIPPED）'}</td></tr>"
                            : isStress
                            ? "<tr><th>压测参数</th><td>输出 ${params.STRESS_OUTPUT_TOKENS} tokens / 并发 ${params.STRESS_CONCURRENCY} / 每档请求 ${params.STRESS_REQUESTS_PER_TIER ?: '并发×5'} / 共享前缀 ${!params.STRESS_NO_SHARED_PREFIX}</td></tr>"
                            : "<tr><th>重负载用例</th><td>供应商: ${params.VENDOR_INCLUDE_HEAVY} / 官方: ${params.OFFICIAL_INCLUDE_HEAVY}</td></tr>"
                        def cacheParamRow = isCache
                            ? "<tr><th>缓存测试参数</th><td>warm=${params.CACHE_WARM_TOKENS} tokens / probe 等待=${params.CACHE_PROBE_DELAY}s / TTL 间隔=${params.CACHE_TTL_INTERVAL}s / 基线参考=${params.CACHE_TTL_FULL_INTERVAL}s</td></tr>"
                            : ''
                        def baselineRow = (isCache && stats.baselinetotal)
                            ? "<tr><th>基线满足</th><td>${stats.baselinemet}/${stats.baselinetotal} 项满足（命中率 ≥80% / TTL ≥60s 仍命中）</td></tr>"
                            : (isStress && stats.ttftmet)
                            ? "<tr><th>TTFT 达标档位</th><td>${stats.ttftmet}</td></tr><tr><th>TPOT 达标档位</th><td>${stats.tpotmet}</td></tr>"
                            : ''
                        def evidenceRow = (isStress || isSelfcheck || isCache)
                            ? "<tr><th>原始证据</th><td>原始请求数据与执行日志见构建产物 ${params.SUITE}_&lt;时间戳&gt;/evidence/（requests.jsonl / ${isStress ? 'stress.log / shared_prompts / responses' : (isSelfcheck ? 'selfcheck.log / prompts / responses' : 'cache_ttl.log / prompts / responses')}）</td></tr>"
                            : ''

                        def emailBody = """
<html>
<head>
<meta charset="utf-8">
<style>
${fallbackStyle}
</style>
</head>
<body>
<div style="background-color: ${bannerColor}; color: white; padding: 18px 20px; border-radius: 5px 5px 0 0; margin-bottom: 10px;">
    <h2 style="margin: 0;">${subjectLabel}报告 - 构建 #${BUILD_NUMBER}</h2>
</div>
${connectivityFailed ? '<div style="background-color: #d32f2f; color: white; padding: 12px 15px; border-radius: 4px; margin-bottom: 12px;"><strong>API 连通性预检未通过</strong>：本次构建未执行测试，请检查 BASE_URL / API_KEY，详见构建日志。</div>' : ''}
${gitSyncFailed ? "<div style='background-color: #ff9800; color: white; padding: 12px 15px; border-radius: 4px; margin-bottom: 12px;'><strong>git pull 同步失败</strong>：本次测试基于旧代码 ${codeVer.githash} 执行（同步前 ${codeVer.gitbefore}），结果按旧代码口径，请知悉。</div>" : ''}
<h2>Jenkins 构建信息</h2>
<table>
    <tr><th>构建编号</th><td>#${BUILD_NUMBER}</td></tr>
    <tr><th>测试人员</th><td>${params.TESTER}</td></tr>
    <tr><th>测试套件</th><td>${suiteLabel}</td></tr>
    <tr><th>模型名称</th><td>${params.MODEL}</td></tr>
    <tr><th>API 地址</th><td>${params.BASE_URL}</td></tr>
    <tr><th>服务描述</th><td>${params.DESCRIPTION ?: '(无)'}</td></tr>
    ${filterRow}
    ${heavyRow}
    ${cacheParamRow}
    <tr><th>用例总数</th><td>${stats.total ?: 'N/A'}</td></tr>
    <tr><th>通过 / 失败</th><td>${stats.passed ?: 'N/A'} / ${stats.failed ?: 'N/A'}</td></tr>
    <tr><th>跳过 / 错误</th><td>${stats.skipped ?: 'N/A'} / ${stats.errors ?: 'N/A'}</td></tr>
    ${baselineRow}
    ${evidenceRow}
    <tr><th>测试代码版本</th><td>${codeVer.githash ?: 'N/A'}${codeVer.gitsync ? "（git pull: ${codeVer.gitsync}）" : ''}</td></tr>
    <tr><th>通过率</th><td>${rateLabel}</td></tr>
    <tr><th>测试结果</th><td style="color: ${bannerColor}; font-weight: bold;">${resultLabel}</td></tr>
    <tr><th>执行时间</th><td>${currentBuild.durationString}</td></tr>
    <tr><th>构建状态</th><td>${currentBuild.currentResult}</td></tr>
</table>
${compareSection}
${reportFile && fileExists(reportFile) ? '<p>详细测试报告（原始 HTML 格式，&lt;model&gt;_report_&lt;时间戳&gt;.html）请查看邮件附件。</p>' : '<p>未能生成 HTML 测试报告，请查看构建日志。</p>'}
<p>Jenkins 构建地址: <a href="${env.BUILD_URL}">${env.BUILD_URL}</a></p>
<div class="email-footer">此邮件由 Jenkins 自动发送，请勿回复。</div>
</body>
</html>"""

                        // 注意：attachmentsPattern 本身支持 Ant 通配，fileExists 不支持通配（会恒为 false），
                        // 因此官方/对比附件直接加入模式，不做 fileExists 守卫
                        def attachPatterns = []
                        if (reportFile && fileExists(reportFile)) {
                            attachPatterns.add("reports/${BUILD_NUMBER}/${params.SUITE}_*/*_report_*.html")
                        }
                        if (params.SUITE in ['engineering', 'glm53selfcheck1']) {
                            attachPatterns.add("reports/${BUILD_NUMBER}/official/${params.SUITE}_*/*_report_*.html")
                            attachPatterns.add("reports/${BUILD_NUMBER}/*_compare_*.html")
                        }

                        emailext(
                            subject: "[${subjectLabel}] ${params.MODEL} - 构建 #${BUILD_NUMBER} - ${resultLabel}${rateLabel != 'N/A' ? " (通过率 ${rateLabel})" : ''}",
                            body: emailBody,
                            to: "${params.RECIPIENTS}",
                            mimeType: 'text/html',
                            attachmentsPattern: attachPatterns.join(',')
                        )
                    }
                }
            }
        }

        stage('清理旧构建') {
            steps {
                sshagent(credentials: ["${SSH_CREDENTIALS}"]) {
                    sh """
ssh -o StrictHostKeyChecking=no ${REMOTE_USER}@${REMOTE_HOST} << 'ENDSSH'
cd ${params.WORK_DIR}/builds/${params.SUITE}/${params.TESTER} 2>/dev/null || exit 0
# 目录层级 <model>/<build号>/：每个模型目录内只保留最近 20 个构建
for MODEL_DIR in */ ; do
    if [ -d "\$MODEL_DIR" ]; then
        ( cd "\$MODEL_DIR" 2>/dev/null && ls -t | tail -n +21 | xargs -r rm -rf )
        rmdir "\$MODEL_DIR" 2>/dev/null || true
    fi
done
ENDSSH"""
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: "reports/${env.BUILD_NUMBER}/**", allowEmptyArchive: true, fingerprint: true
        }
        cleanup {
            cleanWs()
        }
    }
}

// BASE_URL 版本感知归一化：智谱统一根 /api → /api/paas/v4（Chat 契约）；
// 已含版本路径（/v1、/v4 等，如智谱 https://open.bigmodel.cn/api/paas/v4）则保持；
// 否则补 /v1；同时剥掉误填的 /chat/completions 后缀
def normalizeBaseUrl(String url) {
    def u = (url ?: '').replaceAll('/+$', '').replaceAll('/chat/completions$', '')
    if (!u) {
        return u
    }
    if (u.endsWith('/api')) {
        return u + '/paas/v4'
    }
    // 注意：必须用 find() 做后缀匹配；matches() 要求全串匹配，会把 /v4 误判为无版本号
    return (u =~ /\/v\d+$/).find() ? u : (u + '/v1')
}
