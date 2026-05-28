"""
Groq API transcription service.
Sends audio bytes to Groq's Whisper endpoint and returns structured segments.
"""

from __future__ import annotations
import io
import logging
from groq import AsyncGroq

from app.config import get_settings
from app.models.schemas import TranscriptSegment

logger = logging.getLogger(__name__)

# Lazy-initialized client
_client: AsyncGroq | None = None


def _get_client() -> AsyncGroq:
    """Get or create the async Groq client."""
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _client


async def transcribe(
    audio_bytes: bytes,
    start_offset: float = 0.0,
    filename: str = "chunk.webm",
) -> TranscriptSegment:
    """
    Transcribe audio bytes using the Groq Whisper API.

    Args:
        audio_bytes: Raw audio data (WebM/Opus or WAV format).
        start_offset: The wall-clock offset (seconds) for timestamp alignment.
        filename: The filename with extension to tell the API the format.


    Returns:
        A TranscriptSegment with the transcribed text and timing info.
    """
    settings = get_settings()
    client = _get_client()

    # Wrap bytes in a file-like object with a tuple (filename, bytes)
    # Groq API requires a tuple for the file parameter
    audio_file = (filename, audio_bytes)

    try:
        response = await client.audio.transcriptions.create(
            model=settings.MODEL_TRANSCRIBE,
            file=audio_file,
            response_format="verbose_json",
            language="en",
            # Groq does not support timestamp_granularities=["segment"] directly in the same way,
            # but verbose_json returns segments.
        )

        # Extract text and timing from the response
        text = response.text.strip() if hasattr(response, 'text') and response.text else ""

        # Calculate duration from segments if available
        duration = 0.0
        if hasattr(response, "segments") and response.segments:
            last_seg = response.segments[-1]
            duration = last_seg.get("end", 0.0) if isinstance(last_seg, dict) else getattr(last_seg, "end", 0.0)

        segment = TranscriptSegment(
            text=text,
            start_time=start_offset,
            end_time=start_offset + duration if duration > 0 else start_offset + settings.BUFFER_DURATION_SECONDS,
            confidence=1.0,
        )

        logger.info(f"Transcribed: '{text[:80]}...' [{segment.start_time:.1f}s - {segment.end_time:.1f}s]")
        return segment

    except Exception as e:
        logger.error(f"Transcription failed: {e}")
        return TranscriptSegment(
            text=f"[Transcription error: {str(e)}]",
            start_time=start_offset,
            end_time=start_offset + settings.BUFFER_DURATION_SECONDS,
            confidence=0.0,
        )


async def transcribe_with_segments(
    audio_bytes: bytes,
    start_offset: float = 0.0,
    filename: str = "chunk.mp3",
) -> list[TranscriptSegment]:
    """
    Transcribe audio bytes using the Groq Whisper API and return all individual segments.

    Args:
        audio_bytes: Raw audio data.
        start_offset: The wall-clock offset (seconds) for timestamp alignment.
        filename: The filename with extension to tell the API the format.

    Returns:
        A list of TranscriptSegment objects, one for each sentence/speech turn.
    """
    settings = get_settings()
    client = _get_client()

    audio_file = (filename, audio_bytes)

    try:
        response = await client.audio.transcriptions.create(
            model=settings.MODEL_TRANSCRIBE,
            file=audio_file,
            response_format="verbose_json",
            language="en",
        )

        segments = []
        if hasattr(response, "segments") and response.segments:
            for seg in response.segments:
                seg_text = seg.get("text", "").strip() if isinstance(seg, dict) else getattr(seg, "text", "").strip()
                seg_start = seg.get("start", 0.0) if isinstance(seg, dict) else getattr(seg, "start", 0.0)
                seg_end = seg.get("end", 0.0) if isinstance(seg, dict) else getattr(seg, "end", 0.0)
                
                if seg_text:
                    segments.append(TranscriptSegment(
                        text=seg_text,
                        start_time=start_offset + seg_start,
                        end_time=start_offset + seg_end,
                        confidence=1.0,
                    ))

        # Fallback to single segment if no sub-segments returned but overall text is present
        if not segments and hasattr(response, "text") and response.text.strip():
            segments.append(TranscriptSegment(
                text=response.text.strip(),
                start_time=start_offset,
                end_time=start_offset + settings.BUFFER_DURATION_SECONDS,
                confidence=1.0,
            ))

        logger.info(f"Transcribed {len(segments)} segments from chunk starting at {start_offset:.1f}s")
        return segments

    except Exception as e:
        logger.error(f"Bulk transcription failed: {e}")
        return [TranscriptSegment(
            text=f"[Transcription error: {str(e)}]",
            start_time=start_offset,
            end_time=start_offset + settings.BUFFER_DURATION_SECONDS,
            confidence=0.0,
        )]
