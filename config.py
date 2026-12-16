"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"

# Load .env from project root first, then backend/ if present.
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BACKEND_DIR / ".env")


class Config:
    """Central configuration for StudyAI Flask backend."""

    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "studyai-dev-secret-change-in-env")
    DB_PATH = str(BACKEND_DIR / "studyai.db")
    UPLOAD_FOLDER = str(BACKEND_DIR / "uploads")
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max upload size
    ALLOWED_EXTENSIONS = {"pdf", "txt"}

    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    PORT = int(os.getenv("PORT", "5000"))

    @classmethod
    def is_gemini_configured(cls) -> bool:
        """Return True when a real-looking Gemini API key is configured."""
        key = cls.GEMINI_API_KEY
        if not key:
            return False
        placeholders = {"your_gemini_api_key_here", "your_api_key_here", "replace_me"}
        return key.lower() not in placeholders
