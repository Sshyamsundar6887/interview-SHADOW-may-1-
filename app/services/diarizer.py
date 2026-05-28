"""
Speaker diarization middleware.

Uses a heuristic approach based on silence detection and energy levels
to distinguish between two speakers in a single-mic setup.
Supports manual speaker assignment overrides.
"""

from __future__ import annotations
import logging
from app.models.schemas import TranscriptSegment, Speaker

logger = logging.getLogger(__name__)


class DiarizationEngine:
    """
    Simple turn-based diarization for a two-speaker interview.

    Strategy:
    - First speaker is labelled as INTERVIEWER by default.
    - Alternates speakers on significant silence gaps.
    - Supports manual override to correct assignments.
    """

    def __init__(self) -> None:
        self._last_speaker: Speaker = Speaker.UNKNOWN
        self._last_end_time: float = 0.0
        self._silence_threshold: float = 1.5  # seconds of gap to trigger speaker change
        self._first_speaker: Speaker = Speaker.INTERVIEWER
        self._turn_count: int = 0
        self._manual_overrides: dict[int, Speaker] = {}  # segment_id → speaker

    def assign_speaker(self, segment: TranscriptSegment) -> TranscriptSegment:
        """
        Assign a speaker label to a transcript segment.

        Uses turn-based heuristic: if there's a significant silence gap
        between the last segment and this one, assume a speaker change.
        """
        # Check for manual override first
        if segment.segment_id in self._manual_overrides:
            segment.speaker = self._manual_overrides[segment.segment_id]
            logger.info(f"Manual override: segment {segment.segment_id} → {segment.speaker}")
            return segment

        # Skip empty segments
        if not segment.text.strip():
            segment.speaker = self._last_speaker if self._last_speaker != Speaker.UNKNOWN else self._first_speaker
            return segment

        # First segment → assign first speaker
        if self._last_speaker == Speaker.UNKNOWN:
            segment.speaker = self._first_speaker
            self._last_speaker = self._first_speaker
            self._last_end_time = segment.end_time
            self._turn_count = 1
            logger.info(f"First speaker assigned: {segment.speaker}")
            return segment

        # Check for silence gap → speaker change
        gap = segment.start_time - self._last_end_time
        if gap >= self._silence_threshold:
            # Toggle speaker
            if self._last_speaker == Speaker.INTERVIEWER:
                segment.speaker = Speaker.CANDIDATE
            else:
                segment.speaker = Speaker.INTERVIEWER
            self._turn_count += 1
            logger.info(
                f"Speaker change (gap={gap:.1f}s): {self._last_speaker} → {segment.speaker}"
            )
        else:
            # Same speaker continues
            segment.speaker = self._last_speaker

        self._last_speaker = segment.speaker
        self._last_end_time = segment.end_time
        return segment

    def set_manual_override(self, segment_id: int, speaker: Speaker) -> None:
        """Manually assign a speaker to a specific segment."""
        self._manual_overrides[segment_id] = speaker
        logger.info(f"Manual override set: segment {segment_id} → {speaker}")

    def set_first_speaker(self, speaker: Speaker) -> None:
        """Configure who speaks first (default: INTERVIEWER)."""
        self._first_speaker = speaker
        logger.info(f"First speaker set to: {speaker}")

    def set_silence_threshold(self, seconds: float) -> None:
        """Adjust the silence gap threshold for speaker changes."""
        self._silence_threshold = max(0.5, seconds)
        logger.info(f"Silence threshold set to: {self._silence_threshold}s")

    def reset(self) -> None:
        """Reset diarization state for a new session."""
        self._last_speaker = Speaker.UNKNOWN
        self._last_end_time = 0.0
        self._turn_count = 0
        self._manual_overrides.clear()
