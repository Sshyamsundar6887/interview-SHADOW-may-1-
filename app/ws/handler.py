"""
Core WebSocket handler for audio streaming and real-time transcription.
"""

from __future__ import annotations
import asyncio
import json
import time
import logging
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.ws.manager import manager
from app.services.transcriber import transcribe
from app.services.diarizer import DiarizationEngine
from app.services.summarizer import summarize
from app.services.comparator import compare_answer_key
from app.models.schemas import (
    WSMessage, WSMessageType, Speaker, MetricsUpdate, CompareRequest,
)
from app.config import get_settings

logger = logging.getLogger(__name__)
router = APIRouter()

# Per-session diarization engines
_diarizers: dict[str, DiarizationEngine] = {}


def _get_diarizer(session_id: str) -> DiarizationEngine:
    if session_id not in _diarizers:
        _diarizers[session_id] = DiarizationEngine()
    return _diarizers[session_id]


@router.websocket("/ws/audio/{session_id}")
async def audio_websocket(websocket: WebSocket, session_id: str):
    """
    WebSocket endpoint for audio streaming.

    Protocol:
    - Client sends binary audio chunks (WebM/Opus from MediaRecorder)
    - Client sends JSON text messages for control commands
    - Server responds with JSON messages (transcripts, metrics, etc.)
    """
    settings = get_settings()
    session = await manager.connect(session_id, websocket)
    diarizer = _get_diarizer(session_id)

    # Background task for periodic metrics
    metrics_task: asyncio.Task | None = None
    buffer_start_time = time.time()
    session_start_time = time.time()

    async def send_metrics_periodically():
        """Send metrics update every 5 seconds."""
        while True:
            await asyncio.sleep(5)
            try:
                session_state = manager.get_session(session_id)
                if session_state and session_state.is_recording:
                    session_state.metrics.elapsed_seconds = time.time() - session_start_time
                    await manager.send_message(
                        session_id,
                        WSMessage(
                            type=WSMessageType.METRICS,
                            data=session_state.metrics.model_dump(),
                        ),
                    )
            except Exception as e:
                logger.error(f"Metrics send failed: {e}")
                break

    try:
        # Start periodic metrics
        metrics_task = asyncio.create_task(send_metrics_periodically())

        while True:
            message = await websocket.receive()

            # ── Binary audio data ────────────────────────────
            if "bytes" in message:
                raw_bytes = message["bytes"]
                if len(raw_bytes) > 1:
                    speaker_flag = raw_bytes[0]
                    audio_data = raw_bytes[1:]

                    # Skip tiny audio chunks (likely silence/noise artifacts)
                    if len(audio_data) < 100:
                        continue

                    session.is_recording = True

                    # Calculate time offset
                    offset = time.time() - session_start_time

                    # Transcribe
                    segment = await transcribe(audio_data, start_offset=offset)

                    text = segment.text.strip()

                    # Filter out known Whisper hallucination phrases on silent audio
                    _hallucinations = {
                        "thank you", "thanks for watching", "thank you for watching",
                        "subscribe", "bye", "you", "the end",
                        "thanks", "thank you.", "...",
                    }
                    if not text or text.lower() in _hallucinations:
                        continue

                    # Assign speaker directly from the tag byte (0 = Interviewer, 1 = Candidate)
                    segment.speaker = Speaker.INTERVIEWER if speaker_flag == 0 else Speaker.CANDIDATE

                    # Add to session
                    session.add_segment(segment)

                    # Send transcript back
                    await manager.send_message(
                        session_id,
                        WSMessage(
                            type=WSMessageType.TRANSCRIPT,
                            data=segment.model_dump(),
                        ),
                    )

            # ── Text control messages ────────────────────────
            elif "text" in message:
                try:
                    msg_data = json.loads(message["text"])
                    msg_type = msg_data.get("type", "")

                    if msg_type == WSMessageType.ASSIGN_SPEAKER:
                        data = msg_data.get("data", {})
                        speaker = Speaker(data["speaker"])
                        segment_id = data.get("segment_id")

                        if segment_id is not None:
                            # Update specific segment speaker
                            for seg in session.transcript:
                                if seg.segment_id == segment_id:
                                    seg.speaker = speaker
                                    break
                            session.recalculate_metrics()
                            # Broadcast metrics to client
                            await manager.send_message(
                                session_id,
                                WSMessage(
                                    type=WSMessageType.METRICS,
                                    data=session.metrics.model_dump(),
                                ),
                            )
                            await manager.send_message(
                                session_id,
                                WSMessage(
                                    type=WSMessageType.STATUS,
                                    data={"message": f"Segment {segment_id} assigned to {speaker.value}"},
                                ),
                            )
                        else:
                            diarizer.set_first_speaker(speaker)
                            await manager.send_message(
                                session_id,
                                WSMessage(
                                    type=WSMessageType.STATUS,
                                    data={"message": f"First speaker set to {speaker.value}"},
                                ),
                            )

                    elif msg_type == WSMessageType.SET_TOPICS:
                        topics = msg_data["data"].get("topics", [])
                        session.topics = topics
                        await manager.send_message(
                            session_id,
                            WSMessage(
                                type=WSMessageType.STATUS,
                                data={"message": f"Topics updated: {len(topics)} topics"},
                            ),
                        )

                    elif msg_type == WSMessageType.UPLOAD_ANSWER_KEY:
                        session.answer_key = msg_data["data"].get("answers", {})
                        await manager.send_message(
                            session_id,
                            WSMessage(
                                type=WSMessageType.STATUS,
                                data={"message": f"Answer key loaded: {len(session.answer_key)} questions"},
                            ),
                        )

                    elif msg_type == WSMessageType.REQUEST_SUMMARY:
                        summary = await summarize(session.transcript)
                        await manager.send_message(
                            session_id,
                            WSMessage(
                                type=WSMessageType.SUMMARY,
                                data={"summary": summary},
                            ),
                        )

                    elif msg_type == WSMessageType.REQUEST_COMPARE:
                        if session.answer_key:
                            candidate_text = " ".join(
                                seg.text for seg in session.transcript
                                if seg.speaker == Speaker.CANDIDATE and seg.text
                            )
                            result = await compare_answer_key(
                                CompareRequest(
                                    ideal_answers=session.answer_key,
                                    transcript=candidate_text,
                                )
                            )
                            await manager.send_message(
                                session_id,
                                WSMessage(
                                    type=WSMessageType.COMPARISON,
                                    data=result.model_dump(),
                                ),
                            )
                        else:
                            await manager.send_message(
                                session_id,
                                WSMessage(
                                    type=WSMessageType.ERROR,
                                    data={"message": "No answer key uploaded"},
                                ),
                            )

                except json.JSONDecodeError:
                    logger.warning(f"Invalid JSON from {session_id}")

    except WebSocketDisconnect:
        logger.info(f"Client disconnected: {session_id}")
    except Exception as e:
        logger.error(f"WebSocket error for {session_id}: {e}")
    finally:
        if metrics_task:
            metrics_task.cancel()
        await manager.disconnect(session_id)
