"""
AI Interview Shadow — Launcher
Run this to start the application: python run.py
"""

import sys
import webbrowser
import threading
import uvicorn


def open_browser():
    """Open the dashboard in the default browser after a short delay."""
    import time
    time.sleep(1.5)
    webbrowser.open("http://localhost:8080")


def main():
    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║        AI Interview Shadow v2.0              ║")
    print("  ║  Real-time Interview Transcription & Analysis║")
    print("  ╚══════════════════════════════════════════════╝")
    print()
    print("  → Dashboard: http://localhost:8080")
    print("  → Press Ctrl+C to stop")
    print()

    # Open browser in background
    threading.Thread(target=open_browser, daemon=True).start()

    try:
        uvicorn.run(
            "app.main:app",
            host="0.0.0.0",
            port=8080,
            reload=True,
            log_level="info",
        )
    except KeyboardInterrupt:
        print("\n  👋 Shutting down Interview Shadow...")
        sys.exit(0)


if __name__ == "__main__":
    main()
