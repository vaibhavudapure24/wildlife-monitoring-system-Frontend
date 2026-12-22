"""
FastAPI Router for DroneAI Assistant Chatbot.

Endpoints:
- POST   /api/chatbot/message   (supports standard JSON and SSE streaming when stream=true)
- GET    /api/chatbot/history
- DELETE /api/chatbot/history
- GET    /api/chatbot/status
- POST   /api/chatbot/rag/upload (upload PDF/MD/TXT manuals into RAG index)
"""

from __future__ import annotations

import json
import os
from typing import AsyncGenerator, Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.dependencies import Principal, require_admin, require_viewer
from database.database import get_db, session_scope
from .conversation_memory import append_message, clear_history, get_history, rate_limiter
from .llm_provider import llm_provider
from .rag_engine import rag_engine
from .schemas import (
    ChatbotStatusResponse,
    ChatHistoryResponse,
    ChatMessageRequest,
    ChatMessageResponse,
)
from .service import chatbot_service

router = APIRouter(prefix="/api/chatbot", tags=["DroneAI Assistant Chatbot"])


@router.get("/status", response_model=ChatbotStatusResponse, summary="Chatbot provider, RAG index, and rate-limit status")
async def get_chatbot_status(
    verify: bool = Query(False, description="Run live LLM auth & model verification check"),
    _principal: Principal = Depends(require_viewer),
):
    if verify and llm_provider.is_configured:
        await llm_provider.verify_connection()
    return {
        "name": "DroneAI Assistant",
        "ready": True,
        "llm_configured": llm_provider.is_configured,
        "llm_verified": llm_provider.is_verified,
        "llm_error": llm_provider.last_error,
        "provider": llm_provider.provider_name,
        "model": llm_provider.model if llm_provider.is_configured else "system-context-rag-v1",
        "available_models": llm_provider.available_models,
        "rag_indexed_chunks": len(rag_engine.chunks),
        "rag_documents": rag_engine.documents,
        "rate_limit_per_min": rate_limiter.max_per_minute,
    }


@router.post("/verify", summary="Verify configured Gemini/OpenAI API key and model compatibility")
async def verify_chatbot_llm(_principal: Principal = Depends(require_viewer)):
    check = await llm_provider.verify_connection()
    return {
        "llm_configured": llm_provider.is_configured,
        "provider": llm_provider.provider_name,
        "model": llm_provider.model,
        **check,
    }


class ChatbotConfigRequest(BaseModel):
    provider: Literal["gemini", "google", "openai"] = "gemini"
    api_key: str = Field(..., min_length=8, max_length=300)
    model: Optional[str] = None
    base_url: Optional[str] = None
    persist_to_env: bool = True
    verify: bool = True


@router.post("/config", summary="Configure Google Gemini or OpenAI API key securely on backend (admin)")
async def configure_chatbot_llm(
    body: ChatbotConfigRequest,
    _admin: Principal = Depends(require_admin),
):
    try:
        res = llm_provider.configure(
            provider=body.provider,
            api_key=body.api_key,
            model=body.model,
            base_url=body.base_url,
            persist_to_env=body.persist_to_env,
        )
        check = await llm_provider.verify_connection() if body.verify else {"verified": None, "error": None, "available_models": []}
        return {
            "status": "configured" if check.get("verified") is not False else "warning",
            "verified": check.get("verified"),
            "llm_error": check.get("error"),
            "available_models": check.get("available_models", []),
            **res,
        }
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/history", response_model=ChatHistoryResponse, summary="Retrieve operator conversation history")
def fetch_chat_history(
    session_id: str = Query("default", min_length=1, max_length=64),
    limit: int = Query(50, ge=1, le=200),
    principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    msgs = get_history(db, session_id=session_id, operator=principal.username, limit=limit)
    return {"session_id": session_id, "count": len(msgs), "messages": msgs}


@router.delete("/history", summary="Clear operator conversation history for a session")
def delete_chat_history(
    session_id: str = Query("default", min_length=1, max_length=64),
    principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    removed = clear_history(db, session_id=session_id, operator=principal.username)
    return {"status": "cleared", "session_id": session_id, "deleted": removed}


@router.post("/rag/upload", summary="Upload PDF/Markdown manual into DroneAI RAG knowledge base")
async def upload_rag_document(
    file: UploadFile = File(...),
    _admin: Principal = Depends(require_admin),
):
    fname = file.filename or "manual.pdf"
    ext = os.path.splitext(fname)[1].lower()
    if ext not in {".pdf", ".md", ".txt", ".yaml", ".yml"}:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Allowed RAG formats: .pdf, .md, .txt, .yaml")
    content = await file.read()
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="RAG file exceeds 15 MB limit.")
    res = rag_engine.ingest_uploaded_file(fname, content)
    return {"status": "indexed", **res}


@router.post("/message", response_model=ChatMessageResponse, summary="Ask DroneAI Assistant a question (JSON or SSE stream)")
async def post_chat_message(
    body: ChatMessageRequest,
    principal: Principal = Depends(require_viewer),
    db: Session = Depends(get_db),
):
    if not rate_limiter.allow(principal.username):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded ({rate_limiter.max_per_minute} requests/minute).",
        )

    if not body.stream:
        return await chatbot_service.answer(
            db,
            operator=principal.username,
            session_id=body.session_id,
            message=body.message,
            include_rag=body.include_rag,
        )

    # Server-Sent Events (SSE) streaming response
    prior_history = get_history(db, session_id=body.session_id, operator=principal.username, limit=8)
    ctx = chatbot_service.gather_context(db, body.message, include_rag=body.include_rag)
    sources = chatbot_service._extract_sources(ctx)
    data_mode = "SIMULATION" if ctx["telemetry"].get("simulated") else str(ctx["telemetry"].get("mode", "HARDWARE"))
    append_message(db, session_id=body.session_id, operator=principal.username, role="user", content=body.message, data_mode=data_mode)

    llm_msgs = (
        chatbot_service._build_llm_messages(db, principal.username, body.session_id, body.message, ctx)
        if llm_provider.is_configured
        else []
    )

    async def event_stream() -> AsyncGenerator[str, None]:
        try:
            chunks: list[str] = []
            used_llm = False
            if llm_provider.is_configured and llm_msgs:
                async for delta in llm_provider.stream(llm_msgs):
                    used_llm = True
                    chunks.append(delta)
                    yield f"data: {json.dumps({'type': 'delta', 'content': delta})}\n\n"

            full_text = "".join(chunks).strip()
            if not full_text:
                used_llm = False
                full_text, extra_sources = await chatbot_service.build_grounded_reply(body.message, ctx, history=prior_history)
                sources.extend(extra_sources)
                for part in full_text.splitlines(keepends=True):
                    yield f"data: {json.dumps({'type': 'delta', 'content': part})}\n\n"

            with session_scope() as stream_db:
                saved = append_message(
                    stream_db,
                    session_id=body.session_id,
                    operator=principal.username,
                    role="assistant",
                    content=full_text,
                    sources=sources,
                    data_mode=data_mode,
                )
                saved_id = saved.id
            meta = {
                "type": "done",
                "message_id": saved_id,
                "data_mode": data_mode,
                "used_llm": used_llm,
                "llm_error": None if used_llm else llm_provider.last_error,
                "telemetry_timestamp": ctx["telemetry"].get("timestamp"),
                "sources": sources,
            }
            yield f"data: {json.dumps(meta)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'error': str(exc)})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
