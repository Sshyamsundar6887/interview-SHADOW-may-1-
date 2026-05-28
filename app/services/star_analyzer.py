"""
STAR Method Analyzer using Groq Llama 3.
Detects Situation, Task, Action, Result components in candidate responses.
"""

from __future__ import annotations
import json
import logging
from groq import AsyncGroq

from app.config import get_settings
from app.models.schemas import TranscriptSegment, Speaker

logger = logging.getLogger(__name__)

_client: AsyncGroq | None = None


def _get_client() -> AsyncGroq:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _client


STAR_PROMPT = """You are an expert HR interview analyst specializing in the STAR behavioral interview method.

Analyze the following candidate response and identify which STAR components are present:
- **Situation**: Did the candidate describe a specific context or background?
- **Task**: Did the candidate explain their responsibility or the challenge they faced?
- **Action**: Did the candidate describe the specific steps they took?
- **Result**: Did the candidate share the outcome or impact of their actions?

Respond ONLY with valid JSON in this exact format (no markdown, no extra text):
{
  "situation": {"detected": true/false, "snippet": "brief quote or empty string"},
  "task": {"detected": true/false, "snippet": "brief quote or empty string"},
  "action": {"detected": true/false, "snippet": "brief quote or empty string"},
  "result": {"detected": true/false, "snippet": "brief quote or empty string"}
}
"""


async def analyze_star(transcript: list[TranscriptSegment]) -> dict:
    """
    Analyze candidate speech in the transcript for STAR components.

    Args:
        transcript: List of transcript segments with speaker labels.

    Returns:
        Dict with STAR analysis results.
    """
    # Extract only candidate speech
    candidate_text = "\n".join(
        seg.text for seg in transcript
        if seg.speaker == Speaker.CANDIDATE and seg.text.strip()
    )

    if not candidate_text.strip():
        return {
            "situation": {"detected": False, "snippet": ""},
            "task": {"detected": False, "snippet": ""},
            "action": {"detected": False, "snippet": ""},
            "result": {"detected": False, "snippet": ""},
            "overall_score": 0.0,
        }

    settings = get_settings()
    client = _get_client()

    try:
        response = await client.chat.completions.create(
            model=settings.MODEL_CHAT,
            messages=[
                {"role": "system", "content": STAR_PROMPT},
                {
                    "role": "user",
                    "content": f"Candidate's response:\n\n{candidate_text}",
                },
            ],
            max_tokens=400,
            temperature=0.1,
        )

        raw = response.choices[0].message.content or "{}"

        # Strip markdown code fences if present
        raw = raw.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1]
        if raw.endswith("```"):
            raw = raw.rsplit("```", 1)[0]
        raw = raw.strip()

        result = json.loads(raw)

        # Calculate overall score (0-100)
        components = ["situation", "task", "action", "result"]
        detected_count = sum(
            1 for c in components
            if result.get(c, {}).get("detected", False)
        )
        result["overall_score"] = detected_count / 4.0

        logger.info(
            f"STAR analysis: {detected_count}/4 components detected "
            f"(score: {result['overall_score']:.0%})"
        )
        return result

    except json.JSONDecodeError as e:
        logger.error(f"STAR analysis JSON parse failed: {e}")
        return {
            "situation": {"detected": False, "snippet": ""},
            "task": {"detected": False, "snippet": ""},
            "action": {"detected": False, "snippet": ""},
            "result": {"detected": False, "snippet": ""},
            "overall_score": 0.0,
        }
    except Exception as e:
        logger.error(f"STAR analysis failed: {e}")
        return {
            "situation": {"detected": False, "snippet": ""},
            "task": {"detected": False, "snippet": ""},
            "action": {"detected": False, "snippet": ""},
            "result": {"detected": False, "snippet": ""},
            "overall_score": 0.0,
        }
