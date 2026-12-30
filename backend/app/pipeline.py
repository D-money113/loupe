"""Run every check on one file and assemble the result."""
from __future__ import annotations

import base64
import io
import logging
import time
import warnings
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import config
from .detectors import sigmoid
from .detectors.fusion import fuse, model_log_odds
from .detectors.metadata import (check_c2pa, check_image_metadata, check_markers, check_video_metadata,
                                 metadata_bytes)
from .detectors.models import hub
from .detectors.signal import check_pixels
from .detectors.temporal import check_motion
from .errors import UserError
from .frames import sample_video
from .sniff import sniff

log = logging.getLogger("loupe.pipeline")

try:  # adds HEIC support to Pillow (iPhone photos)
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIC = True
except ImportError:
    HEIC = False

Image.MAX_IMAGE_PIXELS = config.MAX_IMAGE_PIXELS
warnings.simplefilter("error", Image.DecompressionBombWarning)


def data_url(img: Image.Image, edge: int, quality: int = 72) -> str:
    small = img.convert("RGB")
    small.thumbnail((edge, edge))
    buf = io.BytesIO()
    small.save(buf, "JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def open_image(path: Path, fmt: str) -> Image.Image:
    if fmt == "HEIC" and not HEIC:
        raise UserError("no_heic", "HEIC photos are not supported on this server.",
                        "Export the photo as a JPG and try again.", 415)
    try:
        img = Image.open(path)
        img.load()
        return img
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise UserError("too_many_pixels", "This image has too many pixels to process.",
                        f"The limit is {config.MAX_IMAGE_PIXELS // 1_000_000} megapixels.", 413) from None
    except Exception:
        raise UserError("unreadable", "This image could not be opened.",
                        "The file may be damaged or incomplete.", 422) from None


def provenance_signals(path: Path, fmt: str, raw: bytes):
    """Verified credentials first; fall back to the plain label scan."""
    return check_c2pa(path, fmt) or check_markers(raw)


def model_rows(per_model: dict[str, float]) -> list[dict]:
    return [{"name": r.spec.name, "url": r.spec.url, "ai_probability": round(per_model[r.spec.key] * 100)}
            for r in hub.runners if r.spec.key in per_model]


def analyze_image(path: Path, fmt: str, progress) -> dict:
    progress("Reading the file", 0.1)
    img = open_image(path, fmt)
    raw = metadata_bytes(path, fmt)
    signals = provenance_signals(path, fmt, raw)
    more, has_camera = check_image_metadata(img, raw)
    if signals:  # do not say "no camera data" next to real provenance information
        more = [s for s in more if s.id != "no_metadata"]
    signals += more

    progress("Checking pixels", 0.3)
    pixel_signals, quality = check_pixels(img, fmt, has_camera)
    signals += pixel_signals

    upright = ImageOps.exif_transpose(img)
    if upright.mode in {"RGBA", "LA", "PA", "P"}:  # put transparent images on white
        rgba = upright.convert("RGBA")
        upright = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
    upright = upright.convert("RGB")

    scores, per_model = [], {}
    for i, runner in enumerate(hub.runners):
        progress("Running the detection models", 0.45 + 0.5 * i / len(hub.runners))
        per_model[runner.spec.key] = p = runner.score(upright)
        scores.append(model_log_odds(p, runner.spec.threshold))

    result = fuse("image", scores, signals, quality)
    return result | {
        "media": {"kind": "image", "format": fmt, "width": upright.width, "height": upright.height,
                  "duration": None, "fps": None},
        "signals": signals, "models": model_rows(per_model), "frames": [],
        "preview": data_url(upright, 900, 80),
    }


def analyze_video(path: Path, fmt: str, progress) -> dict:
    progress("Reading the file", 0.05)
    raw = metadata_bytes(path, fmt)
    signals = provenance_signals(path, fmt, raw)
    more = check_video_metadata(raw)
    if signals:
        more = [s for s in more if s.id != "no_metadata"]
    signals += more

    video = sample_video(path, lambda share: progress("Sampling frames", 0.1 + 0.2 * share))
    progress("Checking motion", 0.32)
    signals += check_motion(video.bursts, hub.face_model)

    # Score every sampled frame with every model.
    table: dict[str, list[float]] = {r.spec.key: [] for r in hub.runners}
    frames, quality = [], []
    if min(video.width, video.height) < 384:
        quality.append("small")
    for i, (seconds, frame) in enumerate(video.frames):
        progress("Running the detection models", 0.4 + 0.55 * i / len(video.frames))
        img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        odds = []
        blank = frame.std() < 6  # black frames and fades tell us nothing
        if not blank:
            for r in hub.runners:
                p = r.score(img)
                table[r.spec.key].append(p)
                odds.append(model_log_odds(p, r.spec.threshold))
        frames.append({"time": round(seconds, 2), "thumb": data_url(img, 240, 60),
                       "ai_probability": round(sigmoid(float(np.mean(odds))) * 100) if odds else None})

    # The median ignores a few odd frames; the share of flagged frames catches mixed videos.
    scores, per_model = [], {}
    for r in hub.runners:
        if values := table[r.spec.key]:
            per_model[r.spec.key] = float(np.median(values))
            scores.append(float(np.median([model_log_odds(p, r.spec.threshold) for p in values])))
    rated = [f["ai_probability"] for f in frames if f["ai_probability"] is not None]
    share = float(np.mean([p >= 50 for p in rated])) if rated else None

    result = fuse("video", scores, signals, quality, share)
    return result | {
        "media": {"kind": "video", "format": fmt, "width": video.width, "height": video.height,
                  "duration": round(video.duration, 1) if video.duration else None, "fps": video.fps},
        "signals": signals, "models": model_rows(per_model), "frames": frames,
        "preview": data_url(Image.fromarray(cv2.cvtColor(video.frames[len(video.frames) // 2][1], cv2.COLOR_BGR2RGB)), 900, 80),
    }


def analyze(path: Path, name: str, progress) -> dict:
    start = time.monotonic()
    found = sniff(path)
    if found is None:
        raise UserError("unsupported_type", "This file type is not supported.",
                        "Use JPG, PNG, WEBP or HEIC for images, and MP4, MOV or WEBM for videos.", 415)
    kind, fmt = found
    if kind == "image" and path.stat().st_size > config.MAX_IMAGE_MB * 1024 * 1024:
        raise UserError("too_large", f"Images can be up to {config.MAX_IMAGE_MB} MB.", "Try a smaller version.", 413)
    if not hub.ready.is_set():
        progress("Loading the detection models (first start only)", 0.02)
        hub.start()
        hub.ready.wait(timeout=300)

    result = (analyze_image if kind == "image" else analyze_video)(path, fmt, progress)
    # Strongest evidence first, neutral notes last.
    result["signals"] = [s.to_dict() for s in sorted(result["signals"], key=lambda s: -abs(s.log_odds))]
    result["media"]["name"] = name
    result["models_status"] = hub.status()
    result["seconds"] = round(time.monotonic() - start, 1)
    return result
