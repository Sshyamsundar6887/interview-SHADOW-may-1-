import os
import json
import logging
import asyncio
import tempfile
from fastapi import APIRouter, File, UploadFile, Form, HTTPException
from typing import Optional
from pathlib import Path

from pydub import AudioSegment
import imageio_ffmpeg

from app.services.transcriber import transcribe, transcribe_with_segments
from app.services.summarizer import summarize
from app.services.comparator import compare_answer_key
from app.services.ai_diarizer import run_ai_diarization
from app.models.schemas import CompareRequest

logger = logging.getLogger(__name__)

router = APIRouter()

# Configure pydub to use imageio-ffmpeg's bundled binary
AudioSegment.converter = imageio_ffmpeg.get_ffmpeg_exe()

# Groq Whisper accepts chunks up to 25MB. 
# 10 minutes of 16kHz mono mp3 is around ~2.5MB. We'll use 10 minute chunks to be safe.
CHUNK_LENGTH_MS = 10 * 60 * 1000  

@router.post("/api/upload-media")
async def upload_media(
    file: UploadFile = File(...),
    answer_key: Optional[str] = Form(None)
):
    """
    Bulk process an uploaded audio or video file.
    Extracts audio, chunks it if large, transcribes, applies AI diarization,
    summarizes, and compares against answer key.
    """
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded")

    # Parse answer key if provided
    parsed_answer_key = None
    if answer_key:
        try:
            parsed_answer_key = json.loads(answer_key)
        except json.JSONDecodeError:
            raise HTTPException(status_code=400, detail="Invalid JSON in answer_key")

    with tempfile.TemporaryDirectory() as tmpdir:
        tmpdir_path = Path(tmpdir)
        
        # 1. Save uploaded file to disk
        ext = Path(file.filename).suffix
        if not ext:
            ext = ".tmp"
        
        raw_file_path = tmpdir_path / f"raw_upload{ext}"
        content = await file.read()
        raw_file_path.write_bytes(content)

        # 2. Extract and convert to WAV using ffmpeg directly to avoid ffprobe dependency
        logger.info(f"Loading media file: {file.filename} ({len(content)} bytes)")
        
        wav_file_path = tmpdir_path / "converted.wav"
        ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
        
        try:
            import subprocess
            # Run ffmpeg to convert any uploaded media to a 16kHz mono WAV file
            def run_ffmpeg():
                return subprocess.run(
                    [
                        ffmpeg_exe, "-i", str(raw_file_path),
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", str(wav_file_path)
                    ],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE
                )
            
            result = await asyncio.to_thread(run_ffmpeg)
            if result.returncode != 0:
                raise Exception(f"ffmpeg error: {result.stderr.decode(errors='ignore')}")
                
            # Load the WAV file which doesn't require ffprobe
            audio = await asyncio.to_thread(AudioSegment.from_wav, str(wav_file_path))
            logger.info("audio loaded successfully")
        except Exception as e:
            logger.error(f"Failed to extract audio using ffmpeg: {e}")
            raise HTTPException(
                status_code=400,
                detail=f"Failed to read audio/video file. Ensure it is a valid media format. Error: {e}"
            )

        # 3. Chunk audio
        total_duration_ms = len(audio)
        logger.info(f"Audio loaded successfully. Duration: {total_duration_ms / 1000:.1f} seconds")
        
        chunks = []
        for i in range(0, total_duration_ms, CHUNK_LENGTH_MS):
            chunk = audio[i:i + CHUNK_LENGTH_MS]
            chunks.append(chunk)

        # 4. Transcribe each chunk
        transcript_segments = []
        current_offset = 0.0
        segment_id_counter = 0

        for i, chunk in enumerate(chunks):
            logger.info(f"Transcribing chunk {i+1}/{len(chunks)}...")
            
            # Export chunk to bytes
            chunk_path = tmpdir_path / f"chunk_{i}.mp3"
            chunk_file = await asyncio.to_thread(chunk.export, str(chunk_path), format="mp3", bitrate="64k")
            chunk_file.close() # Close handle to prevent Windows PermissionError on cleanup
            chunk_bytes = chunk_path.read_bytes()

            # Transcribe using segment-level granularity
            chunk_segments = await transcribe_with_segments(
                chunk_bytes, 
                start_offset=current_offset,
                filename="chunk.mp3"
            )
            
            for segment_model in chunk_segments:
                seg_dict = segment_model.model_dump()
                seg_dict["segment_id"] = segment_id_counter
                segment_id_counter += 1
                transcript_segments.append(seg_dict)

            current_offset += (len(chunk) / 1000.0)

        if not transcript_segments:
            raise HTTPException(status_code=400, detail="Transcription yielded no text.")

        # 5. AI Diarization
        logger.info("Running AI Diarization...")
        transcript_segments = await run_ai_diarization(transcript_segments)

        # 6. Generate Summary
        logger.info("Generating Summary...")
        # Summarizer expects list of TranscriptSegment models, but it just reads .speaker and .text.
        # We can construct dummy objects or pass dictionaries if summarizer supports it.
        # Let's convert back to Pydantic-like objects for the summarizer
        from app.models.schemas import TranscriptSegment, Speaker
        models_for_summary = [
            TranscriptSegment(
                speaker=Speaker(seg["speaker"]),
                text=seg["text"],
                start_time=seg["start_time"],
                end_time=seg["end_time"],
                segment_id=seg["segment_id"]
            )
            for seg in transcript_segments
        ]
        summary = await summarize(models_for_summary)

        # 7. Semantic Match
        match_result = None
        if parsed_answer_key:
            logger.info("Running Semantic Match...")
            candidate_text = " ".join(
                seg["text"] for seg in transcript_segments 
                if seg["speaker"] == "candidate" and seg["text"]
            )
            if candidate_text:
                result_model = await compare_answer_key(CompareRequest(
                    ideal_answers=parsed_answer_key,
                    transcript=candidate_text
                ))
                match_result = result_model.model_dump()

        logger.info("Upload processing complete!")

        return {
            "transcript": transcript_segments,
            "summary": summary,
            "semantic_match": match_result
        }
