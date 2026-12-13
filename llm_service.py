"""Shared Gemini LLM service for Nexa AI.

Provides client authentication, parameter optimization, history windowing,
real-time streaming, live tool calling (weather, datetime, news, FX, crypto),
structured JSON outputs, robust error mapping, and token/cost tracking.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Iterator, Literal

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

from live_tools import build_live_tools

load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
MAX_OUTPUT_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "32768"))
DEFAULT_OUTPUT_TOKENS = min(8192, MAX_OUTPUT_TOKENS)
DEFAULT_SYSTEM_INSTRUCTION = (
    "You are Nexa AI, a helpful and friendly real-time AI assistant. "
    "Give clear, accurate, and up-to-date answers."
)
DEFAULT_BUDGET_USD = float(os.getenv("SESSION_BUDGET_USD", "0.50"))

LIVE_TOOLS_SYSTEM_HINT = (
    "\n\nYou have access to real-time, computation, and RAG tools (`get_live_weather`, "
    "`get_current_datetime`, `search_live_news`, `get_exchange_rate`, `get_crypto_price`, "
    "`search_wikipedia`, `calculate`, `analyze_text`, `search_documents`). "
    "Use `calculate` for arithmetic, `analyze_text` for text statistics, and `search_documents` "
    "whenever the user asks about uploaded PDF/TXT documents (citing [source, chunk N] and refusing "
    "unsupported claims if not found). Whenever the user asks for current weather, local time/date, "
    "live news, currency rates, crypto prices, or real-time facts, ALWAYS call the appropriate tool "
    "first instead of saying you lack access to real-time data or location. When weather is asked "
    "without a city, call `get_live_weather` with an empty location."
)

# Estimated Gemini API pricing in USD per 1M tokens for active models.
MODEL_CATALOG: dict[str, dict[str, Any]] = {
    "gemini-2.5-flash": {
        "label": "Gemini 2.5 Flash",
        "description": "Balanced speed, tool calling, and reasoning quality",
        "input_per_1m": 0.15,
        "output_per_1m": 0.60,
    },
    "gemini-2.5-flash-lite": {
        "label": "Gemini 2.5 Flash-Lite",
        "description": "Fastest and lowest cost for real-time chat",
        "input_per_1m": 0.10,
        "output_per_1m": 0.40,
    },
    "gemini-2.5-pro": {
        "label": "Gemini 2.5 Pro",
        "description": "Deep reasoning for complex multi-step agent tasks",
        "input_per_1m": 1.25,
        "output_per_1m": 10.00,
    },
    "gemini-3.5-flash-lite": {
        "label": "Gemini 3.5 Flash-Lite",
        "description": "Fastest and lowest cost for real-time chat",
        "input_per_1m": 0.10,
        "output_per_1m": 0.40,
    },
    "gemini-3.5-flash": {
        "label": "Gemini 3.5 Flash",
        "description": "Balanced speed and reasoning quality",
        "input_per_1m": 0.30,
        "output_per_1m": 2.50,
    },
    "gemini-3.1-flash-lite": {
        "label": "Gemini 3.1 Flash-Lite",
        "description": "Lightweight real-time conversational model",
        "input_per_1m": 0.10,
        "output_per_1m": 0.40,
    },
    "gemini-3.6-flash": {
        "label": "Gemini 3.6 Flash",
        "description": "High-capability general-purpose Gemini model",
        "input_per_1m": 0.30,
        "output_per_1m": 2.50,
    },
}


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class StructuredReply(BaseModel):
    summary: str = Field(description="Concise direct answer to the user's request.")
    key_points: list[str] = Field(
        default_factory=list,
        description="Up to 5 essential facts, insights, or steps.",
    )
    action_items: list[str] = Field(
        default_factory=list,
        description="Practical next steps if applicable, otherwise empty.",
    )
    follow_ups: list[str] = Field(
        default_factory=list,
        description="2-3 helpful follow-up questions the user could ask next.",
    )
    confidence: Literal["low", "medium", "high"] = Field(
        default="high",
        description="Confidence level in the accuracy of the answer.",
    )


class UsageStats(BaseModel):
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float = 0.0
    model: str = DEFAULT_MODEL
    trimmed_messages: int = 0
    tools_used: list[str] = Field(default_factory=list)
    tool_logs: list[dict[str, Any]] = Field(default_factory=list)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=60)
    system_instruction: str = Field(default=DEFAULT_SYSTEM_INSTRUCTION, max_length=4000)
    model: str = Field(default=DEFAULT_MODEL, min_length=1, max_length=120)
    temperature: float = Field(default=0.7, ge=0.0, le=1.0)
    top_p: float = Field(default=0.95, ge=0.1, le=1.0)
    max_tokens: int = Field(default=DEFAULT_OUTPUT_TOKENS, ge=128, le=MAX_OUTPUT_TOKENS)
    history_window: int = Field(default=20, ge=2, le=40)
    response_mode: Literal["conversational", "structured"] = "conversational"
    enable_live_tools: bool = True
    client_timezone: str = Field(default="", max_length=100)
    client_city: str = Field(default="", max_length=120)
    user_name: str = Field(default="", max_length=80)
    client_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    client_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    session_spent_usd: float = Field(default=0.0, ge=0.0)
    budget_limit_usd: float = Field(default=DEFAULT_BUDGET_USD, gt=0.0, le=50.0)


class LLMServiceError(Exception):
    """Normalized application error for Gemini API failures and guardrails."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 502,
        code: str = "llm_error",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.retryable = retryable


def get_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "").strip()


def is_api_configured() -> bool:
    key = get_api_key()
    return bool(key) and key != "your_gemini_api_key_here"


def create_client() -> genai.Client:
    key = get_api_key()
    if not key or key == "your_gemini_api_key_here":
        raise LLMServiceError(
            "Gemini API key is not configured. Set GEMINI_API_KEY in your .env file.",
            status_code=500,
            code="missing_api_key",
            retryable=False,
        )
    return genai.Client(api_key=key)


def get_available_models() -> list[dict[str, Any]]:
    models = []
    if DEFAULT_MODEL not in MODEL_CATALOG:
        models.append(
            {
                "id": DEFAULT_MODEL,
                "label": DEFAULT_MODEL,
                "description": "Configured environment default model",
                "input_per_1m": 0.10,
                "output_per_1m": 0.40,
            }
        )
    for model_id, meta in MODEL_CATALOG.items():
        models.append({"id": model_id, **meta})
    return models


def calculate_cost_usd(model: str, prompt_tokens: int, output_tokens: int) -> float:
    pricing = MODEL_CATALOG.get(model, {"input_per_1m": 0.10, "output_per_1m": 0.40})
    input_cost = (max(prompt_tokens, 0) / 1_000_000) * pricing["input_per_1m"]
    output_cost = (max(output_tokens, 0) / 1_000_000) * pricing["output_per_1m"]
    return round(input_cost + output_cost, 8)


def optimize_conversation(
    messages: list[ChatMessage], history_window: int
) -> tuple[list[dict[str, Any]], int]:
    """Keep the most recent `history_window` messages to control context size and cost."""
    trimmed_count = max(0, len(messages) - history_window)
    windowed = messages[-history_window:]
    contents = [
        {
            "role": "user" if msg.role == "user" else "model",
            "parts": [{"text": msg.content}],
        }
        for msg in windowed
    ]
    return contents, trimmed_count


def check_budget(session_spent_usd: float, budget_limit_usd: float) -> None:
    if session_spent_usd >= budget_limit_usd:
        raise LLMServiceError(
            (
                f"Session cost limit reached (${session_spent_usd:.4f} / "
                f"${budget_limit_usd:.2f}). Increase the budget limit or start a new session."
            ),
            status_code=429,
            code="budget_exceeded",
            retryable=False,
        )


def map_gemini_error(exc: Exception) -> LLMServiceError:
    if isinstance(exc, LLMServiceError):
        return exc

    if isinstance(exc, errors.APIError):
        code = int(getattr(exc, "code", 0) or 0)
        raw_msg = getattr(exc, "message", "") or str(exc)

        if code in (401, 403):
            return LLMServiceError(
                "Authentication failed with Gemini API. Verify that GEMINI_API_KEY is valid and enabled.",
                status_code=401,
                code="auth_error",
                retryable=False,
            )
        if code == 429:
            return LLMServiceError(
                "Gemini API rate limit or quota exceeded. Please wait a moment and try again.",
                status_code=429,
                code="rate_limited",
                retryable=True,
            )
        if code in (400, 404):
            return LLMServiceError(
                f"Invalid request for model or parameters: {raw_msg}",
                status_code=400,
                code="invalid_request",
                retryable=False,
            )
        if code in (500, 502, 503, 504):
            return LLMServiceError(
                "Gemini API is temporarily unavailable. Please retry in a few seconds.",
                status_code=503,
                code="upstream_unavailable",
                retryable=True,
            )
        return LLMServiceError(
            f"Gemini API error ({code or 'unknown'}): {raw_msg}",
            status_code=502,
            code="api_error",
            retryable=False,
        )

    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return LLMServiceError(
            "Network timeout while contacting Gemini. Check your connection and retry.",
            status_code=504,
            code="network_error",
            retryable=True,
        )

    return LLMServiceError(
        str(exc) or "Nexa AI could not generate a response. Please try again.",
        status_code=502,
        code="unexpected_error",
        retryable=False,
    )


def _extract_parts_from_response(response: Any) -> tuple[list[Any], str, str]:
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        return [], "", ""
    cand = candidates[0]
    finish_reason = str(getattr(cand, "finish_reason", "") or "")
    content = getattr(cand, "content", None)
    parts = list(getattr(content, "parts", None) or [])
    text_chunks = [getattr(part, "text", "") for part in parts if getattr(part, "text", None)]
    return parts, "".join(text_chunks), finish_reason


def _build_config(
    request: ChatRequest,
    *,
    structured: bool = False,
    tools: list[Any] | None = None,
) -> types.GenerateContentConfig:
    instruction = request.system_instruction.strip() or DEFAULT_SYSTEM_INSTRUCTION
    if request.user_name.strip():
        instruction = f"{instruction}\n\nThe user's name is {request.user_name.strip()}."
    if tools:
        instruction = f"{instruction}{LIVE_TOOLS_SYSTEM_HINT}"

    kwargs: dict[str, Any] = {
        "system_instruction": instruction,
        "temperature": request.temperature,
        "top_p": request.top_p,
        "max_output_tokens": request.max_tokens,
    }
    if tools:
        kwargs["tools"] = tools
        kwargs["automatic_function_calling"] = types.AutomaticFunctionCallingConfig(disable=True)
    if structured:
        kwargs["response_mime_type"] = "application/json"
        kwargs["response_schema"] = StructuredReply
    return types.GenerateContentConfig(**kwargs)


def format_structured_markdown(reply: StructuredReply) -> str:
    sections = [reply.summary]
    if reply.key_points:
        sections.append("\n**Key points**\n" + "\n".join(f"- {item}" for item in reply.key_points))
    if reply.action_items:
        sections.append("\n**Action items**\n" + "\n".join(f"- {item}" for item in reply.action_items))
    sections.append(f"\n_Confidence: {reply.confidence}_")
    return "\n".join(sections)


def _finalize_usage(
    *,
    prompt_tokens: int,
    output_tokens: int,
    model: str,
    trimmed_messages: int,
    tools_used: list[str],
    tool_logs: list[dict[str, Any]] | None = None,
    fallback_prompt_text: str,
    fallback_output_text: str,
) -> UsageStats:
    p_tok = prompt_tokens or (max(1, len(fallback_prompt_text) // 4) if fallback_prompt_text else 0)
    o_tok = output_tokens or (max(1, len(fallback_output_text) // 4) if fallback_output_text else 0)
    return UsageStats(
        prompt_tokens=p_tok,
        output_tokens=o_tok,
        total_tokens=p_tok + o_tok,
        estimated_cost_usd=calculate_cost_usd(model, p_tok, o_tok),
        model=model,
        trimmed_messages=trimmed_messages,
        tools_used=tools_used,
        tool_logs=tool_logs or [],
    )


def _execute_tool_call(registry: dict[str, Any], fc: Any) -> dict[str, Any]:
    name = getattr(fc, "name", "")
    args = dict(getattr(fc, "args", None) or {})
    fn = registry.get(name)
    if fn is None:
        return {"error": f"Unknown tool '{name}'."}
    try:
        return fn(**args)
    except Exception as exc:
        return {"error": f"Tool '{name}' failed: {exc}"}


def generate_chat_reply(
    request: ChatRequest,
    *,
    client_ip: str = "",
    max_retries: int = 2,
    max_tool_rounds: int = 4,
) -> dict[str, Any]:
    """Generate a complete standard or structured chat reply with live tools and cost tracking."""
    check_budget(request.session_spent_usd, request.budget_limit_usd)
    client = create_client()
    contents, trimmed = optimize_conversation(request.messages, request.history_window)
    structured = request.response_mode == "structured"
    tools, registry = (
        build_live_tools(
            client_ip=client_ip,
            client_timezone=request.client_timezone,
            client_city=request.client_city,
            client_lat=request.client_lat,
            client_lon=request.client_lon,
        )
        if request.enable_live_tools
        else ([], {})
    )
    config = _build_config(request, structured=structured, tools=tools or None)
    prompt_chars = "\n".join(msg.content for msg in request.messages[-request.history_window :])

    total_prompt_tokens = 0
    total_output_tokens = 0
    tools_used: list[str] = []
    tool_logs: list[dict[str, Any]] = []
    tool_logs: list[dict[str, Any]] = []

    for _round in range(max_tool_rounds + 1):
        response = None
        last_error: LLMServiceError | None = None
        for attempt in range(max_retries + 1):
            try:
                response = client.models.generate_content(
                    model=request.model,
                    contents=contents,
                    config=config,
                )
                break
            except Exception as exc:
                mapped = map_gemini_error(exc)
                last_error = mapped
                if mapped.retryable and attempt < max_retries:
                    time.sleep(0.8 * (2**attempt))
                    continue
                raise mapped from exc

        if response is None:
            assert last_error is not None
            raise last_error

        usage_meta = getattr(response, "usage_metadata", None)
        total_prompt_tokens += int(getattr(usage_meta, "prompt_token_count", 0) or 0)
        total_output_tokens += int(getattr(usage_meta, "candidates_token_count", 0) or 0)

        parts, raw_text, finish_reason = _extract_parts_from_response(response)
        function_calls = list(getattr(response, "function_calls", None) or [])

        if function_calls and _round < max_tool_rounds:
            contents.append(types.Content(role="model", parts=parts))
            tool_response_parts = []
            for fc in function_calls:
                tools_used.append(fc.name)
                fc_args = dict(getattr(fc, "args", None) or {})
                result = _execute_tool_call(registry, fc)
                tool_logs.append(
                    {
                        "step": _round + 1,
                        "tool_name": fc.name,
                        "args": fc_args,
                        "status": "error" if "error" in result else "success",
                        "result": result,
                    }
                )
                tool_response_parts.append(
                    types.Part.from_function_response(name=fc.name, response=result)
                )
            contents.append(types.Content(role="user", parts=tool_response_parts))
            continue

        raw_text = raw_text.strip()
        if not raw_text:
            if "SAFETY" in finish_reason.upper():
                raise LLMServiceError(
                    "Response was blocked by Gemini safety filters. Try rephrasing your prompt.",
                    status_code=400,
                    code="safety_blocked",
                    retryable=False,
                )
            raise LLMServiceError(
                "The model returned an empty response. Try increasing max tokens or rephrasing.",
                status_code=502,
                code="empty_response",
                retryable=False,
            )

        usage = _finalize_usage(
            prompt_tokens=total_prompt_tokens,
            output_tokens=total_output_tokens,
            model=request.model,
            trimmed_messages=trimmed,
            tools_used=tools_used,
            tool_logs=tool_logs,
            fallback_prompt_text=prompt_chars,
            fallback_output_text=raw_text,
        )

        if structured:
            parsed = getattr(response, "parsed", None)
            if isinstance(parsed, StructuredReply):
                structured_reply = parsed
            else:
                structured_reply = StructuredReply.model_validate(json.loads(raw_text))
            return {
                "answer": format_structured_markdown(structured_reply),
                "structured": structured_reply.model_dump(),
                "usage": usage.model_dump(),
            }

        return {
            "answer": raw_text,
            "structured": None,
            "usage": usage.model_dump(),
        }

    raise LLMServiceError(
        "Exceeded maximum live tool execution steps. Please try a simpler query.",
        status_code=502,
        code="tool_loop_exceeded",
        retryable=False,
    )


def stream_chat_events(
    request: ChatRequest,
    *,
    client_ip: str = "",
    max_retries: int = 2,
    max_tool_rounds: int = 4,
) -> Iterator[dict[str, Any]]:
    """Yield real-time streaming events (`meta`, `tool`, `delta`, `done`, `error`)."""
    check_budget(request.session_spent_usd, request.budget_limit_usd)
    client = create_client()
    contents, trimmed = optimize_conversation(request.messages, request.history_window)
    prompt_chars = "\n".join(msg.content for msg in request.messages[-request.history_window :])

    yield {
        "event": "meta",
        "model": request.model,
        "response_mode": request.response_mode,
        "live_tools_enabled": request.enable_live_tools,
        "history_messages_sent": len(contents),
        "trimmed_messages": trimmed,
    }

    if request.response_mode == "structured":
        result = generate_chat_reply(
            request,
            client_ip=client_ip,
            max_retries=max_retries,
            max_tool_rounds=max_tool_rounds,
        )
        for tool_name in result["usage"].get("tools_used", []):
            yield {"event": "tool", "name": tool_name, "status": "done"}
        yield {
            "event": "done",
            "answer": result["answer"],
            "structured": result["structured"],
            "usage": result["usage"],
        }
        return

    tools, registry = (
        build_live_tools(
            client_ip=client_ip,
            client_timezone=request.client_timezone,
            client_city=request.client_city,
            client_lat=request.client_lat,
            client_lon=request.client_lon,
        )
        if request.enable_live_tools
        else ([], {})
    )
    config = _build_config(request, structured=False, tools=tools or None)

    total_prompt_tokens = 0
    total_output_tokens = 0
    tools_used: list[str] = []
    tool_logs: list[dict[str, Any]] = []
    tool_logs: list[dict[str, Any]] = []

    for _round in range(max_tool_rounds + 1):
        accumulated_text: list[str] = []
        round_parts: list[Any] = []
        round_fcs: list[Any] = []
        round_usage: Any = None
        last_finish_reason = ""

        for attempt in range(max_retries + 1):
            accumulated_text = []
            round_parts = []
            round_fcs = []
            round_usage = None
            last_finish_reason = ""
            try:
                stream = client.models.generate_content_stream(
                    model=request.model,
                    contents=contents,
                    config=config,
                )
                for chunk in stream:
                    if getattr(chunk, "usage_metadata", None) is not None:
                        round_usage = chunk.usage_metadata
                    if getattr(chunk, "function_calls", None):
                        round_fcs.extend(chunk.function_calls)

                    parts, delta_text, finish_reason = _extract_parts_from_response(chunk)
                    if parts:
                        round_parts.extend(parts)
                    if finish_reason:
                        last_finish_reason = finish_reason
                    if delta_text:
                        accumulated_text.append(delta_text)
                        yield {"event": "delta", "text": delta_text}
                break
            except Exception as exc:
                mapped = map_gemini_error(exc)
                if not accumulated_text and mapped.retryable and attempt < max_retries:
                    time.sleep(0.8 * (2**attempt))
                    continue
                raise mapped from exc

        if round_usage is not None:
            total_prompt_tokens += int(getattr(round_usage, "prompt_token_count", 0) or 0)
            total_output_tokens += int(getattr(round_usage, "candidates_token_count", 0) or 0)

        if round_fcs and _round < max_tool_rounds:
            contents.append(types.Content(role="model", parts=round_parts))
            tool_response_parts = []
            for fc in round_fcs:
                tools_used.append(fc.name)
                fc_args = dict(getattr(fc, "args", None) or {})
                yield {
                    "event": "tool",
                    "name": fc.name,
                    "args": fc_args,
                    "status": "running",
                }
                result = _execute_tool_call(registry, fc)
                tool_logs.append(
                    {
                        "step": _round + 1,
                        "tool_name": fc.name,
                        "args": fc_args,
                        "status": "error" if "error" in result else "success",
                        "result": result,
                    }
                )
                yield {"event": "tool", "name": fc.name, "status": "done", "result": result}
                tool_response_parts.append(
                    types.Part.from_function_response(name=fc.name, response=result)
                )
            contents.append(types.Content(role="user", parts=tool_response_parts))
            continue

        full_answer = "".join(accumulated_text).strip()
        if not full_answer:
            if "SAFETY" in last_finish_reason.upper():
                raise LLMServiceError(
                    "Response was blocked by Gemini safety filters. Try rephrasing your prompt.",
                    status_code=400,
                    code="safety_blocked",
                    retryable=False,
                )
            raise LLMServiceError(
                "The model returned an empty response. Try rephrasing or increasing max tokens.",
                status_code=502,
                code="empty_response",
                retryable=False,
            )

        usage = _finalize_usage(
            prompt_tokens=total_prompt_tokens,
            output_tokens=total_output_tokens,
            model=request.model,
            trimmed_messages=trimmed,
            tools_used=tools_used,
            tool_logs=tool_logs,
            fallback_prompt_text=prompt_chars,
            fallback_output_text=full_answer,
        )
        yield {
            "event": "done",
            "answer": full_answer,
            "structured": None,
            "usage": usage.model_dump(),
        }
        return

    raise LLMServiceError(
        "Exceeded maximum live tool execution steps. Please try a simpler query.",
        status_code=502,
        code="tool_loop_exceeded",
        retryable=False,
    )
