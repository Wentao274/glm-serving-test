"""三协议端点推导与 Responses / Messages 客户端（GLM-5.3 自测二）。

协议与端点规则（用户传入 base_url 后自动拼接，无需逐协议配置）：

- 智谱统一根 `https://open.bigmodel.cn/api`：
    Chat      → {base}/paas/v4/chat/completions
    Responses → {base}/v1/responses
    Messages  → {base}/anthropic/v1/messages
- 智谱 Chat 完整 base（含 /paas/v4，向后兼容）：
    Chat 保留；Responses/Messages 先回退到统一根 /api 再按上规则拼接。
- 通用供应商（如 https://vendor.example.com 或 .../v1）：
    Chat      → {base_v1}/chat/completions（含 /vN 保留，否则补 /v1）
    Responses → {base_v1}/responses
    Messages  → {origin}/anthropic/v1/messages（origin = 去掉末尾 /vN 版本段）

客户端返回统一的 engineering.core.client.ChatResult（content/reasoning_content/
tool_calls/finish_reason/usage/response_json/raw_text/latency/ttft/n_chunks），
tool_calls 统一映射为 Chat 风格（id/type/function.name/arguments），便于断言复用。
"""

from __future__ import annotations

import json
import time

import httpx

from engineering.core.client import ChatResult

_MAX_RAW_CHARS = 1_000_000


# ------------------------------------------------------------------ endpoints
def _strip_version_path(base: str) -> str:
    """去掉末尾版本段：/v1、/v4 等 → origin（用于 anthropic 前缀拼接）。"""
    import re
    return re.sub(r"/v\d+$", "", base)


def normalize_chat_base(base_url: str) -> str:
    """Chat base 归一化：智谱统一根 /api → /api/paas/v4；含 /vN 保留；否则补 /v1。"""
    base = (base_url or "").rstrip("/")
    for suffix in ("/chat/completions", "/responses", "/messages"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    if base.endswith("/api"):
        return base + "/paas/v4"
    if base.endswith("/paas/v4"):
        return base
    import re
    return base if re.search(r"/v\d+$", base) else base + "/v1"


def endpoints(base_url: str) -> dict:
    """由统一 base 推导三协议完整端点 {"chat","responses","messages","chat_base"}。"""
    chat_base = normalize_chat_base(base_url)
    if chat_base.endswith("/paas/v4"):
        # 智谱：Responses/Messages 回退到统一根 /api 拼接
        root = chat_base[: -len("/paas/v4")]
        responses = root + "/v1/responses"
        messages = root + "/anthropic/v1/messages"
    else:
        responses = chat_base + "/responses"
        messages = _strip_version_path(chat_base) + "/anthropic/v1/messages"
    return {
        "chat_base": chat_base,
        "chat": chat_base + "/chat/completions",
        "responses": responses,
        "messages": messages,
    }


# ------------------------------------------------------------------ SSE utils
def _iter_sse_events(raw_text: str):
    """把 SSE 原文解析为 (event, data_dict) 序列；event 取 event: 行或 data.type。"""
    event = None
    for line in (raw_text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("event:"):
            event = line[len("event:"):].strip()
            continue
        if not line.startswith("data:"):
            continue
        payload = line[len("data:"):].strip()
        if payload == "[DONE]":
            yield ("[DONE]", {})
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        yield (event or data.get("type") or "message", data)
        event = None


class _BaseProtocolClient:
    """公共：超时、脱敏头、POST/SSE 读取。子类实现 _parse_nonstream/_parse_stream。"""

    def __init__(self, url: str, api_key: str, model: str, timeout: float = 600.0):
        self.url = url
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    @property
    def chat_completions_url(self) -> str:
        # 与 CaseRecord.attach_result 的 url 形参对齐（记录实际协议端点）
        return self.url

    def headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def masked_headers(self) -> dict[str, str]:
        tail = self.api_key[-4:] if len(self.api_key) >= 4 else "****"
        return {
            "Authorization": f"Bearer ***{tail}",
            "x-api-key": f"***{tail}",
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }

    def _client(self, timeout: float) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(connect=30.0, read=timeout, write=60.0, pool=60.0))

    def chat(self, request: dict, timeout: float | None = None,
             extra_headers: dict | None = None) -> ChatResult:
        req = dict(request)
        stream = bool(req.get("stream"))
        timeout = float(timeout or self.timeout)
        headers = {**self.headers(), **(extra_headers or {})}
        started = time.monotonic()
        try:
            with self._client(timeout) as c:
                if stream:
                    return self._do_stream(c, req, headers, started)
                return self._do_once(c, req, headers, started)
        except httpx.HTTPError as exc:
            return ChatResult(ok=False, stream=stream, error=f"{type(exc).__name__}: {exc}",
                              latency_s=time.monotonic() - started)

    def _do_once(self, c: httpx.Client, req: dict, headers: dict, started: float) -> ChatResult:
        resp = c.post(self.url, json=req, headers=headers)
        latency = time.monotonic() - started
        result = ChatResult(status_code=resp.status_code, stream=False,
                            raw_text=resp.text[:_MAX_RAW_CHARS], latency_s=latency,
                            ttft_s=latency, response_headers=dict(resp.headers))
        result.ok = 200 <= resp.status_code < 300
        if result.ok:
            try:
                data = resp.json()
            except json.JSONDecodeError as exc:
                result.ok = False
                result.error = f"响应非 JSON: {exc}"
                return result
            result.response_json = data
            self._fill_from_nonstream(result, data)
        return result

    def _do_stream(self, c: httpx.Client, req: dict, headers: dict, started: float) -> ChatResult:
        lines: list[str] = []
        n_chars = 0
        ttft: float | None = None
        with c.stream("POST", self.url, json=req, headers=headers) as resp:
            status = resp.status_code
            resp_headers = dict(resp.headers)
            if not (200 <= resp.status_code < 300):
                body = resp.read().decode("utf-8", errors="replace")
                return ChatResult(ok=False, status_code=status, stream=True,
                                  raw_text=body[:_MAX_RAW_CHARS],
                                  latency_s=time.monotonic() - started,
                                  response_headers=resp_headers)
            for line in resp.iter_lines():
                if ttft is None and line.startswith("data:") and line.strip() != "data:":
                    ttft = time.monotonic() - started
                n_chars += len(line) + 1
                if n_chars <= _MAX_RAW_CHARS:
                    lines.append(line)
        raw = "\n".join(lines)
        result = ChatResult(ok=True, stream=True, status_code=status, raw_text=raw,
                            latency_s=time.monotonic() - started, ttft_s=ttft,
                            response_headers=resp_headers)
        self._fill_from_stream(result, raw)
        return result

    # 子类实现：从非流式 JSON / SSE 原文填充 content/reasoning/usage/tool_calls/finish
    def _fill_from_nonstream(self, result: ChatResult, data: dict) -> None:
        raise NotImplementedError

    def _fill_from_stream(self, result: ChatResult, raw: str) -> None:
        raise NotImplementedError


# ------------------------------------------------------------------ Responses
class ResponsesClient(_BaseProtocolClient):
    """OpenAI Responses 协议客户端（input/instructions → output[]）。"""

    @staticmethod
    def _fill_common(result: ChatResult, response: dict) -> None:
        contents: list[str] = []
        reasoning: list[str] = []
        tool_calls: list[dict] = []
        for item in response.get("output") or []:
            itype = item.get("type")
            if itype == "message":
                for part in item.get("content") or []:
                    if part.get("type") in ("output_text", "text") and part.get("text"):
                        contents.append(part["text"])
            elif itype == "reasoning":
                for s in item.get("summary") or []:
                    if s.get("text"):
                        reasoning.append(s["text"])
                if item.get("content"):
                    reasoning.append(str(item["content"]))
            elif itype == "function_call":
                tool_calls.append({
                    "id": item.get("call_id") or item.get("id") or "",
                    "type": "function",
                    "function": {"name": item.get("name", ""), "arguments": item.get("arguments", "")},
                })
        result.content = "".join(contents)
        result.reasoning_content = "".join(reasoning)
        result.tool_calls = tool_calls
        result.usage = response.get("usage") or {}
        status = response.get("status")
        result.finish_reason = {"completed": "stop", "incomplete": "length", "failed": "error"}.get(status, status)
        result.extra_status = status  # 原生 status（completed/incomplete/failed）

    def _fill_from_nonstream(self, result: ChatResult, data: dict) -> None:
        self._fill_common(result, data)

    def _fill_from_stream(self, result: ChatResult, raw: str) -> None:
        final_response: dict | None = None
        text_parts: list[str] = []
        n_events = 0
        for event, data in _iter_sse_events(raw):
            n_events += 1
            etype = data.get("type") or event
            if etype == "response.output_text.delta" and data.get("delta"):
                text_parts.append(data["delta"])
            elif etype in ("response.completed", "response.incomplete", "response.failed"):
                final_response = data.get("response") or {}
            if data.get("error"):
                result.error = json.dumps(data["error"], ensure_ascii=False)
        result.n_chunks = n_events
        if final_response:
            result.response_json = final_response
            self._fill_common(result, final_response)
            if text_parts and not result.content:
                result.content = "".join(text_parts)
        else:
            result.ok = False
            result.error = result.error or "流式未收到终态事件（completed/incomplete/failed）"
            result.content = "".join(text_parts)


# ------------------------------------------------------------------- Messages
class MessagesClient(_BaseProtocolClient):
    """Anthropic Messages 协议客户端（messages[]/system → content[]）。"""

    _STOP_REASON_MAP = {"end_turn": "stop", "stop_sequence": "stop",
                        "max_tokens": "length", "tool_use": "tool_calls"}

    @classmethod
    def _map_stop(cls, stop_reason: str | None) -> str | None:
        return cls._STOP_REASON_MAP.get(stop_reason, stop_reason)

    @staticmethod
    def _fill_common(result: ChatResult, message: dict) -> None:
        contents: list[str] = []
        reasoning: list[str] = []
        tool_calls: list[dict] = []
        for block in message.get("content") or []:
            btype = block.get("type")
            if btype == "text" and block.get("text"):
                contents.append(block["text"])
            elif btype == "thinking" and block.get("thinking"):
                reasoning.append(block["thinking"])
            elif btype == "tool_use":
                tool_calls.append({
                    "id": block.get("id") or "",
                    "type": "function",
                    "function": {"name": block.get("name", ""),
                                 "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False)},
                })
        result.content = "".join(contents)
        result.reasoning_content = "".join(reasoning)
        result.tool_calls = tool_calls
        result.usage = message.get("usage") or {}
        result.finish_reason = MessagesClient._map_stop(message.get("stop_reason"))
        result.extra_status = message.get("stop_reason")

    def _fill_from_nonstream(self, result: ChatResult, data: dict) -> None:
        self._fill_common(result, data)

    def _fill_from_stream(self, result: ChatResult, raw: str) -> None:
        message: dict = {}
        text_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_frags: dict[int, dict] = {}
        stop_reason: str | None = None
        usage: dict = {}
        n_events = 0
        saw_stop = False
        for event, data in _iter_sse_events(raw):
            n_events += 1
            etype = data.get("type") or event
            if etype == "message_start":
                message = data.get("message") or {}
                usage = dict(message.get("usage") or {})
            elif etype == "content_block_start":
                idx = data.get("index", 0)
                block = data.get("content_block") or {}
                if block.get("type") == "tool_use":
                    tool_frags[idx] = {"id": block.get("id", ""), "name": block.get("name", ""), "args": ""}
            elif etype == "content_block_delta":
                idx = data.get("index", 0)
                delta = data.get("delta") or {}
                dtype = delta.get("type")
                if dtype == "text_delta" and delta.get("text"):
                    text_parts.append(delta["text"])
                elif dtype == "thinking_delta" and delta.get("thinking"):
                    reasoning_parts.append(delta["thinking"])
                elif dtype == "input_json_delta" and idx in tool_frags:
                    tool_frags[idx]["args"] += delta.get("partial_json", "")
            elif etype == "message_delta":
                stop_reason = (data.get("delta") or {}).get("stop_reason") or stop_reason
                usage.update(data.get("usage") or {})
            elif etype == "message_stop":
                saw_stop = True
            if data.get("type") == "error" or data.get("error"):
                result.error = json.dumps(data.get("error") or data, ensure_ascii=False)
        result.n_chunks = n_events
        result.content = "".join(text_parts)
        result.reasoning_content = "".join(reasoning_parts)
        result.tool_calls = [{
            "id": frag["id"], "type": "function",
            "function": {"name": frag["name"], "arguments": frag["args"]},
        } for _, frag in sorted(tool_frags.items())]
        result.usage = usage
        result.finish_reason = self._map_stop(stop_reason)
        result.extra_status = stop_reason
        result.response_json = {
            **message,
            "content": ([{"type": "text", "text": result.content}] if result.content else [])
                       + ([{"type": "thinking", "thinking": result.reasoning_content}] if result.reasoning_content else [])
                       + ([{"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"],
                            "input": json.loads(tc["function"]["arguments"] or "{}")} for tc in result.tool_calls]),
            "stop_reason": stop_reason,
            "usage": usage,
        }
        if not saw_stop:
            result.ok = False
            result.error = result.error or "流式未收到 message_stop 终态事件"
