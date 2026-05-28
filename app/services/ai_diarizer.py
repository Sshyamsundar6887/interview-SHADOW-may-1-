"""
AI-based Speaker Diarization using Groq Llama 3.
Used for offline bulk uploads where Whisper cannot separate speakers natively.
"""

from __future__ import annotations
import json
import logging
from groq import AsyncGroq

from app.config import get_settings
from app.models.schemas import Speaker

logger = logging.getLogger(__name__)

_client: AsyncGroq | None = None

def _get_client() -> AsyncGroq:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncGroq(api_key=settings.GROQ_API_KEY)
    return _client

DIARIZATION_PROMPT = """You are an AI assistant helping to label the speakers in an interview transcript.
You will be given a sequence of text segments along with their segment IDs.

Your task is to classify who is speaking for EACH segment ID:
- `interviewer`: The person asking questions, greeting, giving instructions, or guiding the conversation.
- `candidate`: The person answering questions, explaining their background, or writing code.

Context: Usually the interviewer speaks first, followed by a long response from the candidate.

Output ONLY a JSON object where the keys are the segment IDs (as strings) and the values are either "interviewer" or "candidate". 
Do not include any other text or markdown.

Example output:
{
  "0": "interviewer",
  "1": "candidate",
  "2": "candidate",
  "3": "interviewer"
}
"""

async def run_ai_diarization(segments: list[dict]) -> list[dict]:
    """
    Take a list of transcript segments (dicts) and use Llama 3 to assign speakers.
    Each input segment dict should have 'segment_id' and 'text'.
    Returns the updated segments with 'speaker' keys.
    """
    if not segments:
        return []

    settings = get_settings()
    client = _get_client()

    # Batch segments to prevent context/output token limits (e.g. 150 segments per batch is the optimal sweet spot)
    BATCH_SIZE = 150

    for start_idx in range(0, len(segments), BATCH_SIZE):
        batch = segments[start_idx : start_idx + BATCH_SIZE]
        
        # Prepare input for the model
        input_lines = []
        for seg in batch:
            text = seg.get("text", "").strip()
            if text:
                input_lines.append(f"[{seg['segment_id']}]: {text}")
        
        if not input_lines:
            continue

        user_content = "Transcript:\n\n" + "\n".join(input_lines)

        try:
            response = await client.chat.completions.create(
                model=settings.MODEL_CHAT,
                messages=[
                    {"role": "system", "content": DIARIZATION_PROMPT},
                    {"role": "user", "content": user_content},
                ],
                max_tokens=2048,
                temperature=0.1,
                response_format={"type": "json_object"}
            )

            raw = response.choices[0].message.content or "{}"
            labels = json.loads(raw)

            # Update segments in the current batch
            for seg in batch:
                sid_str = str(seg.get("segment_id"))
                if sid_str in labels:
                    mapped = labels[sid_str].lower()
                    if mapped in ("interviewer", "candidate"):
                        seg["speaker"] = mapped
                    else:
                        seg["speaker"] = "unknown"
                else:
                    # Fallback to candidate if AI missed it (most speech in an interview is candidate)
                    seg["speaker"] = "candidate"

        except Exception as e:
            logger.error(f"AI Diarization failed for batch starting at {start_idx}: {e}")
            # On failure, default batch segments to candidate
            for seg in batch:
                seg["speaker"] = "candidate"

    return segments
