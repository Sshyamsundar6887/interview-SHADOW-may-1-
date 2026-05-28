"""
Groq API summarization service.
Generates concise interview summaries from transcript segments using Llama 3.
"""

from __future__ import annotations
import logging
from groq import AsyncGroq

from app.config import get_settings
from app.models.schemas import TranscriptSegment

logger = logging.getLogger(__name__)

_client: AsyncGroq | None = None


def _get_client() -> AsyncGroq:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _client


SYSTEM_PROMPT = """You are an expert interview analyst. Summarize the following interview transcript concisely.

Your summary should:
1. Highlight key technical topics discussed.
2. Note the candidate's strongest responses.
3. Flag any areas where the candidate struggled or gave incomplete answers.
4. Be structured with bullet points for quick scanning.
5. Keep it under 200 words.

Format your response as:
## Key Topics
- Topic 1
- Topic 2

## Strengths
- Strength 1

## Areas of Concern
- Concern 1 (if any)

## Overall Impression
One sentence summary.
"""


async def summarize(transcript: list[TranscriptSegment]) -> str:
    """
    Generate a real-time summary of the interview transcript using Groq (Llama 3).

    Args:
        transcript: List of transcript segments with speaker labels.

    Returns:
        Formatted summary string.
    """
    if not transcript:
        return "No transcript data available yet."

    settings = get_settings()
    client = _get_client()

    # Build conversation text with speaker labels
    conversation_text = "\n".join(
        f"[{seg.speaker.value.upper()}] {seg.text}"
        for seg in transcript
        if seg.text.strip()
    )

    try:
        response = await client.chat.completions.create(
            model=settings.MODEL_CHAT,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Please summarize this interview transcript:\n\n{conversation_text}",
                },
            ],
            max_tokens=500,
            temperature=0.3,
        )

        summary = response.choices[0].message.content or "Summary generation failed."
        logger.info(f"Summary generated ({len(summary)} chars)")
        return summary

    except Exception as e:
        logger.error(f"Summarization failed: {e}")
        return f"[Summary error: {str(e)}]"
