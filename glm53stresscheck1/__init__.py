"""GLM-5.3 自测基线 1201 — 二、TTFT 基线 / 三、TPOT 基线 性能验收套件。

测试条件（与 PDF 一致）：全部 stream=true（SSE 流式），max_tokens=512，并发=10，
每档请求数=并发数×5（默认 50）。档位：10k/32k/64k/128k/200k（区间下限）。
TPOT 口径：per-request (latency−TTFT)/(completion_tokens−1)。
"""
