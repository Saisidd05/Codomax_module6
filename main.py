"""FastAPI application for Nexa AI real-time chat assistant."""

from __future__ import annotations

import json
from queue import Empty, Queue
from pathlib import Path
from threading import Thread
from typing import Any, Iterator

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from auth_service import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    AuthError,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    authenticate_user,
    create_session_token,
    get_user_by_token,
    init_auth_db,
    signup_user,
    update_user_profile,
)
from rag.rag_service import RAGDocumentError, get_rag_service
from llm_service import (
    DEFAULT_BUDGET_USD,
    DEFAULT_MODEL,
    DEFAULT_SYSTEM_INSTRUCTION,
    ChatRequest,
    LLMServiceError,
    generate_chat_reply,
    get_available_models,
    is_api_configured,
    map_gemini_error,
    stream_chat_events,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Nexa AI", version="2.2.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
init_auth_db()


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=False,
    )


def _format_sse(event: str, payload: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _extract_client_ip(raw_request: Request) -> str:
    forwarded = raw_request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if raw_request.client and raw_request.client.host:
        return raw_request.client.host
    return ""


@app.get("/")
@app.get("/chat")
@app.get("/login")
@app.get("/signup")
async def home() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/auth/me")
async def auth_me(raw_request: Request) -> dict[str, Any]:
    token = raw_request.cookies.get(SESSION_COOKIE_NAME)
    user = get_user_by_token(token)
    return {"authenticated": user is not None, "user": user}


@app.post("/api/auth/signup")
async def auth_signup(payload: SignupRequest, response: Response) -> dict[str, Any]:
    try:
        user = signup_user(payload)
        token = create_session_token(user["id"], user["email"])
        _set_session_cookie(response, token)
        return {"user": user}
    except AuthError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


@app.post("/api/auth/login")
async def auth_login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    try:
        user = authenticate_user(payload)
        token = create_session_token(user["id"], user["email"])
        _set_session_cookie(response, token)
        return {"user": user}
    except AuthError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


@app.post("/api/auth/logout")
async def auth_logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, samesite="lax")
    return {"ok": True}


@app.put("/api/auth/profile")
async def auth_update_profile(payload: ProfileUpdateRequest, raw_request: Request) -> dict[str, Any]:
    token = raw_request.cookies.get(SESSION_COOKIE_NAME)
    user = get_user_by_token(token)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in to save profile changes to your account.")
    try:
        updated = update_user_profile(user["id"], payload)
        return {"user": updated}
    except AuthError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message) from error


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "api_configured": is_api_configured(),
        "default_model": DEFAULT_MODEL,
    }


@app.get("/api/config")
async def config() -> dict[str, Any]:
    return {
        "api_configured": is_api_configured(),
        "default_model": DEFAULT_MODEL,
        "default_system_instruction": DEFAULT_SYSTEM_INSTRUCTION,
        "default_budget_usd": DEFAULT_BUDGET_USD,
        "models": get_available_models(),
    }


@app.post("/api/chat")
async def chat(request: ChatRequest, raw_request: Request) -> dict[str, Any]:
    client_ip = _extract_client_ip(raw_request)
    try:
        return generate_chat_reply(request, client_ip=client_ip)
    except LLMServiceError as error:
        raise HTTPException(
            status_code=error.status_code,
            detail={
                "code": error.code,
                "message": error.message,
                "retryable": error.retryable,
            },
        ) from error
    except Exception as error:
        mapped = map_gemini_error(error)
        raise HTTPException(
            status_code=mapped.status_code,
            detail={
                "code": mapped.code,
                "message": mapped.message,
                "retryable": mapped.retryable,
            },
        ) from error


@app.post("/api/chat/stream")
def chat_stream(request: ChatRequest, raw_request: Request) -> StreamingResponse:
    client_ip = _extract_client_ip(raw_request)

    def event_stream() -> Iterator[str]:
        # Gemini can take a while before its first token (especially when a live
        # tool is used).  Send SSE comments while it is working so load balancers
        # and hosting platforms do not close an otherwise healthy idle stream.
        event_queue: Queue[dict[str, Any] | object] = Queue()
        finished = object()

        def produce_events() -> None:
            try:
                for item in stream_chat_events(request, client_ip=client_ip):
                    event_queue.put(item)
            except LLMServiceError as error:
                event_queue.put(
                    {
                        "event": "error",
                        "code": error.code,
                        "message": error.message,
                        "retryable": error.retryable,
                    }
                )
            except Exception as error:
                mapped = map_gemini_error(error)
                event_queue.put(
                    {
                        "event": "error",
                        "code": mapped.code,
                        "message": mapped.message,
                        "retryable": mapped.retryable,
                    }
                )
            finally:
                event_queue.put(finished)

        Thread(target=produce_events, name="gemini-sse", daemon=True).start()
        while True:
            try:
                item = event_queue.get(timeout=15)
            except Empty:
                yield ": keep-alive\n\n"
                continue

            if item is finished:
                return
            if isinstance(item, dict):
                event_name = item.get("event", "message")
                yield _format_sse(event_name, item)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/documents")
async def list_documents() -> dict[str, Any]:
    rag = get_rag_service()
    return {"documents": rag.list_documents()}


@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    replace_existing: bool = False,
) -> dict[str, Any]:
    rag = get_rag_service()
    try:
        content = await file.read()
        result = rag.index_document(
            file_bytes=content,
            filename=file.filename or "untitled.txt",
            replace_existing=replace_existing,
        )
        return result
    except RAGDocumentError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@app.delete("/api/documents/{filename}")
async def delete_document(filename: str) -> dict[str, Any]:
    rag = get_rag_service()
    deleted = rag.delete_document(filename)
    if deleted == 0:
        raise HTTPException(status_code=404, detail=f"Document '{filename}' not found.")
    return {"deleted_chunks": deleted, "filename": filename}
