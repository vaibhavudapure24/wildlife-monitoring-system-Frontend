"""Pydantic v2 schemas for DroneAI Assistant APIs."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class ChatMessageRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=4000)
    session_id: str = Field("default", min_length=1, max_length=64)
    stream: bool = False
    include_rag: bool = True


class ChatSourceRef(BaseModel):
    kind: Literal["live_telemetry", "battery_bms", "wildlife_db", "ros2_diagnostics", "mission_db", "rag_document", "general_knowledge"]
    label: str
    detail: Optional[str] = None
    timestamp: Optional[str] = None


class ChatMessageItem(BaseModel):
    id: int
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    sources: List[ChatSourceRef] = Field(default_factory=list)
    data_mode: str = "SYSTEM"
    timestamp: str


class ChatMessageResponse(BaseModel):
    reply: str
    session_id: str
    message_id: int
    provider: str
    model: str
    used_llm: bool
    llm_error: Optional[str] = None
    data_mode: str
    telemetry_timestamp: Optional[str] = None
    sources: List[ChatSourceRef] = Field(default_factory=list)
    timestamp: str


class ChatHistoryResponse(BaseModel):
    session_id: str
    count: int
    messages: List[ChatMessageItem]


class ChatbotStatusResponse(BaseModel):
    name: str
    ready: bool
    llm_configured: bool
    llm_verified: Optional[bool] = None
    llm_error: Optional[str] = None
    provider: str
    model: str
    available_models: List[str] = Field(default_factory=list)
    rag_indexed_chunks: int
    rag_documents: List[str]
    rate_limit_per_min: int
