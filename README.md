# AI Interview Shadow

Self-contained interviewer-side application for **real-time interview transcription and assessment**.

Run this in the background during video call interviews to get live transcription, speaker diarization, talk-ratio metrics, topic coverage tracking, and semantic answer comparison — all powered by Groq and Cohere.

## Features

- **Real-Time Transcription** — Groq Whisper API for instant speech-to-text
- **System Audio Capture** — Captures audio directly from your video call (Zoom, Meet, Teams)
- **Speaker Diarization** — Automatically labels interviewer vs. candidate
- **Talk-to-Listen Ratio** — Live visualization of speaking balance
- **Topic Coverage** — Tracks which technical topics have been discussed
- **Semantic Match** — Cosine similarity scoring against an ideal answer key
- **AI Summary** — Groq Llama 3 powered interview summaries on demand

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure API Keys

Copy `.env.example` to `.env` and add your API keys:
- Get a free Groq API key: [console.groq.com](https://console.groq.com/keys)
- Get a free Cohere API key: [dashboard.cohere.com](https://dashboard.cohere.com/api-keys)

```bash
cp .env.example .env
# Edit .env and set GROQ_API_KEY=gsk-... and COHERE_API_KEY=...
```

### 3. Run
```bash
python run.py
```

The dashboard opens automatically at **http://localhost:8080**.

## Usage

1. **Start the app** → opens the setup page in your browser
2. **Configure session** → name your session, add topics to track, optionally upload an answer key (JSON)
3. **Click Record** → browser prompts you to share a tab/window (your video call)
4. **Monitor in real-time** → transcript, metrics, and analysis update live
5. **Request summary** → get an AI-powered interview summary at any point

### Answer Key Format

Upload a JSON file mapping question IDs to ideal answers:

```json
{
  "q1": "React uses a virtual DOM to efficiently update the actual DOM...",
  "q2": "REST APIs follow stateless client-server architecture..."
}
```

## Tech Stack

- **Backend**: Python, FastAPI, Groq API (Whisper + Llama 3), Cohere API (Embeddings)
- **Frontend**: Vanilla HTML/CSS/JS served from FastAPI
- **Communication**: WebSocket for real-time audio streaming
