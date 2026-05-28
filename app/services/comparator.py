"""
Semantic comparison service using Cohere Embeddings.
Computes cosine similarity between an ideal answer and candidate transcript.
"""

from __future__ import annotations
import logging
import re
import numpy as np
import cohere

from app.config import get_settings
from app.models.schemas import (
    CompareRequest,
    CompareResponse,
    QuestionScore,
)

logger = logging.getLogger(__name__)

_client: cohere.AsyncClient | None = None


def _get_client() -> cohere.AsyncClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = cohere.AsyncClient(api_key=settings.COHERE_API_KEY)
    return _client


def cosine_similarity(vec1: list[float], vec2: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    a = np.array(vec1)
    b = np.array(vec2)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return float(np.dot(a, b) / (norm_a * norm_b))


async def compare_answer_key(request: CompareRequest) -> CompareResponse:
    """
    Compare candidate transcript against an answer key using Cohere embeddings.

    Returns:
        CompareResponse with individual question scores and overall score.
    """
    settings = get_settings()
    client = _get_client()
    scores: list[QuestionScore] = []

    candidate_text = request.transcript

    if not candidate_text.strip():
        logger.warning("No candidate speech available for comparison.")
        for q_id, ideal in request.ideal_answers.items():
            scores.append(QuestionScore(question_id=q_id, ideal_snippet=ideal, score=0.0))
        return CompareResponse(scores=scores, overall_score=0.0)

    try:
        # Split candidate text into sentences for sentence-level matching
        sentences = [
            s.strip()
            for s in re.split(r"(?<=[.!?])\s+", candidate_text)
            if len(s.strip()) > 5
        ]
        
        # Squeeze to last 75 sentences to comfortably stay under Cohere's 96-item batch limit
        if len(sentences) > 75:
            sentences = sentences[-75:]
            
        if not sentences:
            sentences = [candidate_text]

        # Prepare inputs for embedding: [candidate_text] + sentences + ideals
        q_ids = list(request.ideal_answers.keys())
        ideals = [request.ideal_answers[qid] for qid in q_ids]
        
        inputs = [candidate_text] + sentences + ideals

        # Get embeddings from Cohere
        response = await client.embed(
            texts=inputs,
            model=settings.MODEL_EMBED,
            input_type="search_document",
        )
        
        embeddings = response.embeddings
        candidate_embedding = embeddings[0]
        
        sentence_embeddings = embeddings[1 : 1 + len(sentences)]
        ideal_embeddings = embeddings[1 + len(sentences) :]

        # Compute similarities
        total_score = 0.0
        for i, q_id in enumerate(q_ids):
            ideal_emb = ideal_embeddings[i]
            
            # 1. Similarity with overall transcript
            sim_full = cosine_similarity(candidate_embedding, ideal_emb)
            
            # 2. Similarity with individual sentences to find the best matched sentence
            sentence_sims = [
                cosine_similarity(sent_emb, ideal_emb)
                for sent_emb in sentence_embeddings
            ]
            
            best_sim = 0.0
            matched_text = ""
            if sentence_sims:
                best_idx = int(np.argmax(sentence_sims))
                best_sim = sentence_sims[best_idx]
                matched_text = sentences[best_idx]
                
            # Question score is the max of the overall match or the best-matching sentence
            score = max(sim_full, best_sim)
            score = max(0.0, min(1.0, score))  # Clamp to [0, 1]
            
            scores.append(
                QuestionScore(
                    question_id=q_id,
                    ideal_snippet=ideals[i],
                    matched_text=matched_text,
                    score=score,
                )
            )
            total_score += score

        overall_score = total_score / len(q_ids) if q_ids else 0.0

        logger.info(f"Semantic comparison complete. Overall: {overall_score:.2f}")
        return CompareResponse(scores=scores, overall_score=overall_score)

    except Exception as e:
        logger.error(f"Semantic comparison failed: {e}")
        for q_id, ideal in request.ideal_answers.items():
            scores.append(QuestionScore(question_id=q_id, ideal_snippet=ideal, score=0.0))
        return CompareResponse(scores=scores, overall_score=0.0)
