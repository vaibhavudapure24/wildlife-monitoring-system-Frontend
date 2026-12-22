"""
Persistent Conversation Memory (SQLAlchemy) and Per-User Sliding-Window Rate Limiter.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, List

from sqlalchemy import Column, DateTime, Integer, String, Text
from sqlalchemy.orm import Session

from database.models import Base


class ChatbotMessage(Base):
    __tablename__ = "chatbot_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(String(64), nullable=False, index=True)
    operator = Column(String(80), nullable=False, index=True, default="api_key_client")
    role = Column(String(16), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    sources_json = Column(Text, default="[]")
    data_mode = Column(String(32), default="SYSTEM")
    timestamp = Column(DateTime, default=lambda: dt.datetime.now(dt.timezone.utc), index=True)


class RateLimiter:
    """Thread-safe per-operator rate limiter."""

    def __init__(self, max_per_minute: int = 30) -> None:
        self.max_per_minute = max(5, int(os.getenv("CHATBOT_RATE_LIMIT_PER_MIN", str(max_per_minute))))
        self._lock = threading.Lock()
        self._windows: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.time()
        with self._lock:
            q = self._windows[key]
            while q and (now - q[0]) > 60.0:
                q.popleft()
            if len(q) >= self.max_per_minute:
                return False
            q.append(now)
            return True


rate_limiter = RateLimiter()


def append_message(
    db: Session,
    *,
    session_id: str,
    operator: str,
    role: str,
    content: str,
    sources: List[Dict] | None = None,
    data_mode: str = "SYSTEM",
) -> ChatbotMessage:
    row = ChatbotMessage(
        session_id=session_id,
        operator=operator,
        role=role,
        content=content,
        sources_json=json.dumps(sources or []),
        data_mode=data_mode,
        timestamp=dt.datetime.now(dt.timezone.utc),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def get_history(db: Session, *, session_id: str, operator: str, limit: int = 50) -> List[Dict]:
    rows = (
        db.query(ChatbotMessage)
        .filter(ChatbotMessage.session_id == session_id, ChatbotMessage.operator == operator)
        .order_by(ChatbotMessage.id.asc())
        .limit(limit)
        .all()
    )
    out = []
    for r in rows:
        try:
            srcs = json.loads(r.sources_json or "[]")
        except Exception:
            srcs = []
        out.append({
            "id": r.id,
            "session_id": r.session_id,
            "role": r.role,
            "content": r.content,
            "sources": srcs,
            "data_mode": r.data_mode,
            "timestamp": (
                (r.timestamp if r.timestamp.tzinfo else r.timestamp.replace(tzinfo=dt.timezone.utc)).isoformat()
                if r.timestamp
                else ""
            ),
        })
    return out


def clear_history(db: Session, *, session_id: str, operator: str) -> int:
    deleted = (
        db.query(ChatbotMessage)
        .filter(ChatbotMessage.session_id == session_id, ChatbotMessage.operator == operator)
        .delete(synchronize_session=False)
    )
    db.commit()
    return int(deleted)
