"""
Communication & Soft Skills Analyzer.
Computes WPM, filler word counts, and verbosity metrics from transcript segments.
No API calls — pure local computation.
"""

from __future__ import annotations
import re
import logging
from app.models.schemas import TranscriptSegment, Speaker

logger = logging.getLogger(__name__)

# Common filler words/phrases to track
FILLER_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("um", re.compile(r"\bum+\b", re.IGNORECASE)),
    ("uh", re.compile(r"\buh+\b", re.IGNORECASE)),
    ("like", re.compile(r"\blike\b", re.IGNORECASE)),
    ("you know", re.compile(r"\byou know\b", re.IGNORECASE)),
    ("actually", re.compile(r"\bactually\b", re.IGNORECASE)),
    ("basically", re.compile(r"\bbasically\b", re.IGNORECASE)),
    ("sort of", re.compile(r"\bsort of\b", re.IGNORECASE)),
    ("kind of", re.compile(r"\bkind of\b", re.IGNORECASE)),
    ("I mean", re.compile(r"\bI mean\b", re.IGNORECASE)),
    ("right", re.compile(r"\bright\b", re.IGNORECASE)),
]


def analyze_communication(transcript: list[TranscriptSegment]) -> dict:
    """
    Analyze candidate speech for communication quality metrics.

    Args:
        transcript: List of transcript segments with speaker labels.

    Returns:
        Dict with communication metrics.
    """
    candidate_segments = [
        seg for seg in transcript
        if seg.speaker == Speaker.CANDIDATE and seg.text.strip()
    ]

    if not candidate_segments:
        return {
            "wpm": 0.0,
            "total_words": 0,
            "total_duration_seconds": 0.0,
            "filler_count": 0,
            "filler_density": 0.0,
            "filler_breakdown": {},
            "avg_words_per_segment": 0.0,
            "segment_count": 0,
            "pacing_label": "No data",
        }

    # Count total words and duration
    total_words = 0
    total_duration = 0.0
    filler_breakdown: dict[str, int] = {}
    total_fillers = 0

    for seg in candidate_segments:
        text = seg.text.strip()
        words = text.split()
        total_words += len(words)

        duration = seg.end_time - seg.start_time
        if duration > 0:
            total_duration += duration

        # Count filler words
        for filler_name, pattern in FILLER_PATTERNS:
            count = len(pattern.findall(text))
            if count > 0:
                filler_breakdown[filler_name] = filler_breakdown.get(filler_name, 0) + count
                total_fillers += count

    # Calculate WPM
    duration_minutes = total_duration / 60.0 if total_duration > 0 else 0
    wpm = total_words / duration_minutes if duration_minutes > 0 else 0.0

    # Filler density (fillers per 100 words)
    filler_density = (total_fillers / total_words * 100) if total_words > 0 else 0.0

    # Average words per segment
    avg_words = total_words / len(candidate_segments) if candidate_segments else 0.0

    # Pacing label
    if wpm == 0:
        pacing_label = "No data"
    elif wpm < 100:
        pacing_label = "Slow"
    elif wpm < 130:
        pacing_label = "Measured"
    elif wpm < 160:
        pacing_label = "Ideal"
    elif wpm < 190:
        pacing_label = "Quick"
    else:
        pacing_label = "Rushed"

    result = {
        "wpm": round(wpm, 1),
        "total_words": total_words,
        "total_duration_seconds": round(total_duration, 1),
        "filler_count": total_fillers,
        "filler_density": round(filler_density, 2),
        "filler_breakdown": filler_breakdown,
        "avg_words_per_segment": round(avg_words, 1),
        "segment_count": len(candidate_segments),
        "pacing_label": pacing_label,
    }

    logger.info(
        f"Communication: {wpm:.0f} WPM, {total_fillers} fillers "
        f"({filler_density:.1f}%), pacing: {pacing_label}"
    )
    return result
