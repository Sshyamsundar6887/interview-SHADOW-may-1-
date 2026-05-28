"""
WebSocket Connection Manager.
Tracks active interview sessions and their state.
"""

from __future__ import annotations
import asyncio
import time
import json
import logging
from typing import Any
from dataclasses import dataclass, field
from fastapi import WebSocket

from app.models.schemas import WSMessage, WSMessageType, TranscriptSegment, MetricsUpdate, Speaker

logger = logging.getLogger(__name__)


@dataclass
class SessionState:
    """In-memory state for a single interview session."""
    session_id: str
    websocket: WebSocket | None = None
    audio_buffer: bytearray = field(default_factory=bytearray)
    transcript: list[TranscriptSegment] = field(default_factory=list)
    metrics: MetricsUpdate = field(default_factory=MetricsUpdate)
    topics: list[str] = field(default_factory=list)
    answer_key: dict[str, str] = field(default_factory=dict)
    start_time: float = field(default_factory=time.time)
    segment_counter: int = 0
    is_recording: bool = False

    # Talk-time tracking (in seconds)
    interviewer_talk_time: float = 0.0
    candidate_talk_time: float = 0.0

    def add_segment(self, segment: TranscriptSegment) -> None:
        """Add a transcript segment and update metrics."""
        self.segment_counter += 1
        segment.segment_id = self.segment_counter
        self.transcript.append(segment)

        # Update talk-time ratios
        duration = segment.end_time - segment.start_time
        if segment.speaker == Speaker.INTERVIEWER:
            self.interviewer_talk_time += duration
        elif segment.speaker == Speaker.CANDIDATE:
            self.candidate_talk_time += duration

        total = self.interviewer_talk_time + self.candidate_talk_time
        if total > 0:
            self.metrics.interviewer_talk_ratio = round(
                self.interviewer_talk_time / total, 3
            )
            self.metrics.candidate_talk_ratio = round(
                self.candidate_talk_time / total, 3
            )

        self.metrics.total_segments = len(self.transcript)
        self.metrics.elapsed_seconds = time.time() - self.start_time

        # Check topic coverage
        self._check_topic_coverage(segment.text)

    def _check_topic_coverage(self, text: str) -> None:
        """Check if any configured topics are mentioned in the text."""
        text_lower = text.lower()
        for topic in self.topics:
            if (
                topic.lower() in text_lower
                and topic not in self.metrics.covered_topics
            ):
                self.metrics.covered_topics.append(topic)

    def get_full_transcript_text(self) -> str:
        """Concatenate all segments into a single string."""
        return " ".join(seg.text for seg in self.transcript if seg.text)

    def recalculate_metrics(self) -> None:
        """Recalculate talk-time ratios and topic coverage based on current segments."""
        self.interviewer_talk_time = 0.0
        self.candidate_talk_time = 0.0
        
        for segment in self.transcript:
            duration = segment.end_time - segment.start_time
            if segment.speaker == Speaker.INTERVIEWER:
                self.interviewer_talk_time += duration
            elif segment.speaker == Speaker.CANDIDATE:
                self.candidate_talk_time += duration
                
        total = self.interviewer_talk_time + self.candidate_talk_time
        if total > 0:
            self.metrics.interviewer_talk_ratio = round(
                self.interviewer_talk_time / total, 3
            )
            self.metrics.candidate_talk_ratio = round(
                self.candidate_talk_time / total, 3
            )
        else:
            self.metrics.interviewer_talk_ratio = 0.0
            self.metrics.candidate_talk_ratio = 0.0
            
        self.metrics.total_segments = len(self.transcript)
        
        # Recalculate covered topics
        self.metrics.covered_topics = []
        for segment in self.transcript:
            self._check_topic_coverage(segment.text)



class ConnectionManager:
    """Manages WebSocket connections and session state."""

    def __init__(self) -> None:
        self.sessions: dict[str, SessionState] = {}
        self._lock = asyncio.Lock()

    async def connect(self, session_id: str, websocket: WebSocket) -> SessionState:
        """Accept a WebSocket connection and create/resume a session."""
        await websocket.accept()

        async with self._lock:
            if session_id in self.sessions:
                # Resume existing session
                session = self.sessions[session_id]
                session.websocket = websocket
                logger.info(f"Resumed session: {session_id}")
            else:
                # Create new session
                session = SessionState(
                    session_id=session_id,
                    websocket=websocket,
                )
                self.sessions[session_id] = session
                logger.info(f"New session: {session_id}")

        # Notify client of successful connection
        await self.send_message(
            session_id,
            WSMessage(
                type=WSMessageType.STATUS,
                data={"status": "connected", "session_id": session_id},
                session_id=session_id,
            ),
        )
        return session

    async def disconnect(self, session_id: str) -> None:
        """Handle WebSocket disconnection."""
        async with self._lock:
            if session_id in self.sessions:
                self.sessions[session_id].websocket = None
                self.sessions[session_id].is_recording = False
                logger.info(f"Disconnected session: {session_id}")

    async def send_message(self, session_id: str, message: WSMessage) -> None:
        """Send a JSON message to a specific session."""
        session = self.sessions.get(session_id)
        if session and session.websocket:
            try:
                message.session_id = session_id
                message.timestamp = time.time()
                await session.websocket.send_text(message.model_dump_json())
            except Exception as e:
                logger.error(f"Failed to send to {session_id}: {e}")

    async def send_json(self, session_id: str, data: dict[str, Any]) -> None:
        """Send raw JSON data to a session."""
        session = self.sessions.get(session_id)
        if session and session.websocket:
            try:
                await session.websocket.send_text(json.dumps(data))
            except Exception as e:
                logger.error(f"Failed to send to {session_id}: {e}")

    def get_session(self, session_id: str) -> SessionState | None:
        """Get session state by ID."""
        return self.sessions.get(session_id)

    def cleanup_session(self, session_id: str) -> None:
        """Remove a session entirely."""
        if session_id in self.sessions:
            del self.sessions[session_id]
            logger.info(f"Cleaned up session: {session_id}")


# Global singleton
manager = ConnectionManager()
