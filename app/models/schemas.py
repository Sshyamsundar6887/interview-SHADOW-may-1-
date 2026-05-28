"""
Pydantic models for WebSocket messages and API schemas.
"""

from __future__ import annotations
from pydantic import BaseModel, Field
from typing import Optional
from enum import Enum


# ── Enums ───────────────────────────────────────────────────────

class Speaker(str, Enum):
    INTERVIEWER = "interviewer"
    CANDIDATE = "candidate"
    UNKNOWN = "unknown"


class WSMessageType(str, Enum):
    # Server → Client
    TRANSCRIPT = "transcript"
    METRICS = "metrics"
    SUMMARY = "summary"
    COMPARISON = "comparison"
    ERROR = "error"
    STATUS = "status"

    # Client → Server
    ASSIGN_SPEAKER = "assign_speaker"
    REQUEST_SUMMARY = "request_summary"
    REQUEST_COMPARE = "request_compare"
    SET_TOPICS = "set_topics"
    UPLOAD_ANSWER_KEY = "upload_answer_key"


# ── Transcript ──────────────────────────────────────────────────

class TranscriptSegment(BaseModel):
    """A single transcribed speech segment."""
    speaker: Speaker = Speaker.UNKNOWN
    text: str = ""
    start_time: float = 0.0
    end_time: float = 0.0
    confidence: float = 0.0
    segment_id: int = 0


# ── Metrics ─────────────────────────────────────────────────────

class MetricsUpdate(BaseModel):
    """Real-time interview metrics."""
    interviewer_talk_ratio: float = 0.0
    candidate_talk_ratio: float = 0.0
    covered_topics: list[str] = Field(default_factory=list)
    total_segments: int = 0
    elapsed_seconds: float = 0.0


# ── Comparison ──────────────────────────────────────────────────

class CompareRequest(BaseModel):
    """Request body for the /api/compare endpoint."""
    ideal_answers: dict[str, str] = Field(
        ...,
        description="Mapping of question_id → ideal answer text"
    )
    transcript: str = Field(
        ...,
        description="Full candidate transcript text"
    )


class QuestionScore(BaseModel):
    """Score for a single question."""
    question_id: str
    score: float = Field(ge=0.0, le=1.0)
    ideal_snippet: str = ""
    matched_text: str = ""


class CompareResponse(BaseModel):
    """Response from the semantic comparison endpoint."""
    scores: list[QuestionScore] = Field(default_factory=list)
    overall_score: float = Field(ge=0.0, le=1.0, default=0.0)


# ── WebSocket Protocol ──────────────────────────────────────────

class WSMessage(BaseModel):
    """
    Generic WebSocket message envelope.
    Used for both client→server and server→client communication.
    """
    type: WSMessageType
    data: dict = Field(default_factory=dict)
    session_id: Optional[str] = None
    timestamp: Optional[float] = None
