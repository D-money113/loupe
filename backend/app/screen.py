"""Check a photo or video that is showing on a phone screen.

A screenshot is mostly not the thing we care about: there are captions, buttons
and other posts around it. So first we find the picture, crop to it, and only
then run the detection models.

Screenshots are weaker evidence than files. The original metadata is gone and
the picture was rescaled for the display, so file, camera and noise checks are
skipped and the result never claims high confidence.
"""
from __future__ import annotations

import io
import struct
import time

import cv2
import numpy as np
from PIL import Image

from . import config
from .detectors import Signal, sigmoid
from .detectors.fusion import LABELS, fuse, model_log_odds
from .detectors.models import hub
from .errors import UserError

MAGIC = b"LOUPE1"   # several JPEGs in one upload: MAGIC, then (4-byte length, JPEG) repeated
MAX_FRAMES = 12
BLOCK = 8           # size of the squares judged by find_media, at 480 px screen width


def unpack(data: bytes) -> list[Image.Image]:
    """One plain image, or several frames from the Android app."""
    parts = [data]
    if data.startswith(MAGIC):
        parts, pos = [], len(MAGIC)
        while pos + 4 <= len(data) and len(parts) < MAX_FRAMES:
            size = struct.unpack(">I", data[pos:pos + 4])[0]
            parts.append(data[pos + 4:pos + 4 + size])
            pos += 4 + size
    frames = []
    try:
        for part in parts:
            img = Image.open(io.BytesIO(part), formats=["JPEG", "PNG", "WEBP"] + (["HEIF"] if "HEIF" in Image.OPEN else []))
            img.load()
            frames.append(img.convert("RGB"))
    except Exception:
        raise UserError("unreadable", "The screenshot could not be read.", "Try again.", 422) from None
    if not frames:
        raise UserError("empty", "No screenshot arrived.", "Try again.")
    return [f for f in frames if f.size == frames[0].size]


def movement(frames: list[Image.Image], size: tuple[int, int]) -> np.ndarray:
    """Largest change per pixel across the frames, at a small size."""
    small = [np.asarray(f.resize(size, Image.Resampling.BILINEAR).convert("L"), np.int16) for f in frames]
    out = np.zeros((size[1], size[0]), np.int16)
    for a, b in zip(small, small[1:]):
        out = np.maximum(out, np.abs(a - b))
    return out


def find_media(frames: list[Image.Image]) -> tuple[tuple[int, int, int, int] | None, bool]:
    """Return (box of the main picture in full-size pixels, whether it is moving).

    App backgrounds are large areas of one exact colour. Squares made mostly of
    such a colour are interface or text; the biggest solid group of the other
    squares is the picture. If something is moving, prefer the group that moves.
    """
    full_w, full_h = frames[0].size
    w = 480
    h = max(BLOCK * 8, round(full_h * w / full_w))
    w, h = w // BLOCK * BLOCK, h // BLOCK * BLOCK
    rgb = np.asarray(frames[0].resize((w, h), Image.Resampling.BOX), np.int32)
    code = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    values, counts = np.unique(code, return_counts=True)
    plain = np.zeros((h, w), bool)
    for v in values[(counts > code.size * 0.03)]:
        colour = np.array([v >> 16, v >> 8 & 255, v & 255])
        plain |= (np.abs(rgb - colour) <= 3).all(-1)

    blocks = lambda a: a.reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean((1, 3))
    picture = (blocks(plain.astype(np.float32)) < 0.35).astype(np.uint8)
    # Opening removes icons and lines of text, which are only a few squares thick.
    kernel = np.ones((5, 5), np.uint8)
    picture = cv2.morphologyEx(cv2.copyMakeBorder(picture, 3, 3, 3, 3, cv2.BORDER_REPLICATE), cv2.MORPH_OPEN, kernel)[3:-3, 3:-3]
    n, _, stats, _ = cv2.connectedComponentsWithStats(picture.copy(), connectivity=4)

    moved = movement(frames, (w, h)) > 12
    motion = blocks(moved.astype(np.float32))
    total_motion = float(motion.sum())
    best, best_score, moving = None, 0.0, False
    for x, y, bw, bh, area in stats[1:n]:
        if min(bw, bh) < 10 or area < picture.size * 0.03:
            continue
        inside = float(motion[y:y + bh, x:x + bw].sum())
        moves = total_motion > picture.size * 0.01 and inside > total_motion * 0.5
        score = area * (10 if moves else 1)
        if score > best_score:
            best, best_score, moving = (x, y, bw, bh), score, moves
    if best is None:
        return None, False
    sx, sy = full_w / w * BLOCK, full_h / h * BLOCK
    x, y, bw, bh = best
    return (round(x * sx), round(y * sy), min(full_w, round((x + bw) * sx)), min(full_h, round((y + bh) * sy))), moving


SPOKEN = {
    "likely_ai": "This is likely A I generated.", "uncertain": "I can't tell if this is real.",
    "likely_authentic": "I found little sign of A I here.",
}


def analyze_screen(data: bytes, progress=lambda stage, share: None) -> dict:
    from .pipeline import data_url, model_rows  # late import: pipeline also registers HEIC support

    start = time.monotonic()
    frames = unpack(data)
    if not hub.ready.is_set():
        hub.start()
        hub.ready.wait(timeout=60)
    if not hub.runners:
        raise UserError("no_models", "The detection models are not loaded on the server.",
                        "Open /api/health on the server to see why.", 503)
    if max(np.asarray(f.resize((64, 64))).std() for f in frames) < 3:
        raise UserError("blank_screen", "The screen came out blank.",
                        "This app blocks screen capture, so its content cannot be checked.", 422)
    box, moving = find_media(frames)
    if box is None:
        raise UserError("no_media", "I couldn't find a photo or video on the screen.",
                        "Make it larger on the screen and try again.", 422)
    crops = [f.crop(box) for f in (frames if moving else frames[:1])]

    kind = "video" if moving else "image"
    table = {r.spec.key: [] for r in hub.runners}
    rows = []
    for i, crop in enumerate(crops):
        progress("Running the detection models", i / len(crops))
        odds = []
        for r in hub.runners:
            p = r.score(crop)
            table[r.spec.key].append(p)
            odds.append(model_log_odds(p, r.spec.threshold))
        rows.append({"time": i * 0.5, "thumb": data_url(crop, 240, 60), "ai_probability": round(sigmoid(float(np.mean(odds))) * 100)})
    per_model = {k: float(np.median(v)) for k, v in table.items()}
    scores = [model_log_odds(per_model[r.spec.key], r.spec.threshold) * 0.8 for r in hub.runners]
    share = float(np.mean([f["ai_probability"] >= 50 for f in rows])) if moving else None
    small = ["small"] if min(crops[0].size) < 384 else []

    note = Signal("screenshot", "file", "Checked from the screen",
                  "A screenshot loses the original file's history and fine detail. "
                  "Check the original file or link for a stronger result.")
    result = fuse(kind, scores, [note], small, share)
    if result["confidence"] == "high":  # a screenshot never earns high confidence
        result |= {"verdict": "likely_ai", "label": LABELS["likely_ai"], "confidence": "medium",
                   "explanation": f"The detection models found traces of AI generation in this {kind}, "
                                  "but it was checked from a screenshot."}
    spoken = f"{SPOKEN[result['verdict']]} The estimate is {result['ai_probability']} percent A I. This is not proof."
    return result | {
        "spoken": spoken, "summary": f"{result['label']}, {result['ai_probability']}% AI",
        "media": {"kind": kind, "name": "Your screen", "format": "Screenshot", "width": crops[0].width,
                  "height": crops[0].height, "duration": None, "fps": None},
        "signals": [note.to_dict()], "models": model_rows(per_model), "frames": rows if moving else [],
        "preview": data_url(crops[0], 900, 80), "models_status": hub.status(),
        "seconds": round(time.monotonic() - start, 1),
    }
