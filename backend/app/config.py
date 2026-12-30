"""All settings, read once from environment variables (see .env.example)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    return default if not raw else raw in {"1", "true", "yes", "on"}


# --- Limits -----------------------------------------------------------------
MAX_IMAGE_MB = _int("MAX_IMAGE_MB", 25)
MAX_VIDEO_MB = _int("MAX_VIDEO_MB", 200)
MAX_IMAGE_PIXELS = _int("MAX_IMAGE_PIXELS", 80_000_000)
MAX_LINK_SECONDS = _int("MAX_LINK_SECONDS", 900)       # longest linked video we will download
DOWNLOAD_TIMEOUT = _int("DOWNLOAD_TIMEOUT", 180)       # wall-clock seconds per link

RATE_LIMIT_REQUESTS = _int("RATE_LIMIT_REQUESTS", 20)  # analyses per window, per IP
RATE_LIMIT_WINDOW = _int("RATE_LIMIT_WINDOW", 600)     # seconds
# Number of reverse proxies in front of the app. 0 = use the socket address and
# ignore X-Forwarded-For (otherwise anyone could spoof it to dodge the limit).
TRUSTED_PROXY_HOPS = _int("TRUSTED_PROXY_HOPS", 0)

WORKERS = max(1, _int("WORKERS", 2))                   # analyses running at once
MAX_QUEUED = _int("MAX_QUEUED", 20)
RESULT_TTL = _int("RESULT_TTL", 900)                   # seconds a result stays in memory

# --- Access -----------------------------------------------------------------
# With a key set, only people who have it can run checks. REQUIRE_KEY=true makes a
# public server refuse all checks until a key exists, instead of being open by accident.
ACCESS_KEY = (os.environ.get("ACCESS_KEY") or "").strip()
REQUIRE_KEY = _bool("REQUIRE_KEY", False) or bool(ACCESS_KEY)

# --- Video sampling ---------------------------------------------------------
VIDEO_FRAMES = max(4, _int("VIDEO_FRAMES", 16))        # frames sent to the neural detectors
BURSTS = _int("BURSTS", 3)                             # runs of consecutive frames
BURST_LENGTH = _int("BURST_LENGTH", 10)                # frames in each run

# --- Models -----------------------------------------------------------------
ENABLE_MODELS = _bool("ENABLE_MODELS", True)
MODEL_DIR = Path(os.environ.get("MODEL_DIR") or BACKEND_DIR / "models")

# --- Links ------------------------------------------------------------------
ENABLE_LINKS = _bool("ENABLE_LINKS", True)
COOKIES_FILE = os.environ.get("COOKIES_FILE") or None  # optional, for Instagram etc.

# Public address, e.g. https://loupe.example.com. Used for link previews. If it is
# empty, the address in each request is used.
PUBLIC_URL = (os.environ.get("PUBLIC_URL") or "").rstrip("/")

TEMP_DIR = Path(os.environ.get("TEMP_DIR") or Path(tempfile.gettempdir()) / "loupe-media")
STATIC_DIR = BACKEND_DIR / "static"
