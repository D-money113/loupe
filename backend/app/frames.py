"""Pull a representative sample of frames out of a video."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from . import config
from .errors import UserError

MAX_EDGE = 1920
FALLBACK_READ = 1800  # frames to read when a file cannot be searched by time


@dataclass
class VideoSample:
    width: int
    height: int
    fps: float
    duration: float | None
    frames: list[tuple[float, np.ndarray]] = field(default_factory=list)  # (seconds, BGR)
    bursts: list[list[np.ndarray]] = field(default_factory=list)


def _limit(frame: np.ndarray) -> np.ndarray:
    h, w = frame.shape[:2]
    if max(h, w) <= MAX_EDGE:
        return frame
    s = MAX_EDGE / max(h, w)
    return cv2.resize(frame, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)


def _burst_size(frame: np.ndarray) -> np.ndarray:
    """Motion checks work at 640 px, which keeps memory use low."""
    h, w = frame.shape[:2]
    s = min(1.0, 640 / max(h, w))
    return cv2.resize(frame, (round(w * s), round(h * s)), interpolation=cv2.INTER_AREA)


def sample_video(path: Path, on_progress=lambda share: None) -> VideoSample:
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        if not cap.isOpened():
            raise UserError("unreadable", "This video could not be opened.",
                            "It may be damaged or use an unsupported codec. Try exporting it as an H.264 MP4.", 422)
        fps = cap.get(cv2.CAP_PROP_FPS)
        fps = fps if 1 <= fps <= 240 else 30.0
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        sample = VideoSample(0, 0, round(fps, 2), None)

        if count > 0:
            sample.duration = count / fps
            # Evenly spaced, staying clear of the first and last 3% (fades, title cards).
            n = min(config.VIDEO_FRAMES, count)
            targets = [int(t) for t in np.linspace(count * 0.03, max(count * 0.97 - 1, 0), n)]
            starts = set()
            if count >= config.BURST_LENGTH and config.BURSTS > 0:
                picks = np.linspace(0, n - 1, min(config.BURSTS, n) + 2)[1:-1]
                starts = {min(targets[int(p)], count - config.BURST_LENGTH) for p in picks}
            for i, index in enumerate(sorted(set(targets) | starts)):
                cap.set(cv2.CAP_PROP_POS_FRAMES, index)
                ok, frame = cap.read()
                if not ok:
                    continue
                if index in targets:
                    sample.frames.append((index / fps, _limit(frame)))
                if index in starts:
                    burst = [_burst_size(frame)]
                    while len(burst) < config.BURST_LENGTH:
                        ok, frame = cap.read()
                        if not ok:
                            break
                        burst.append(_burst_size(frame))
                    if len(burst) >= 5:
                        sample.bursts.append(burst)
                on_progress((i + 1) / (len(targets) + len(starts)))

        if not sample.frames:
            # Some WEBM recordings have no index or duration: read from the start instead.
            cap.release()
            cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
            step = max(1, FALLBACK_READ // (config.VIDEO_FRAMES * 4))
            burst: list[np.ndarray] = []
            index = 0
            while index < FALLBACK_READ:
                ok, frame = cap.read()
                if not ok:
                    break
                if index % step == 0:
                    sample.frames.append((index / fps, _limit(frame)))
                    if len(sample.frames) >= config.VIDEO_FRAMES * 2:
                        # Thin out as we go so long recordings do not fill memory.
                        sample.frames, step = sample.frames[::2], step * 2
                if len(burst) < config.BURST_LENGTH:
                    burst.append(_burst_size(frame))
                index += 1
            sample.duration = index / fps if index < FALLBACK_READ else None
            if len(burst) >= 5:
                sample.bursts = [burst]
            keep = max(1, -(-len(sample.frames) // config.VIDEO_FRAMES))
            sample.frames = sample.frames[::keep]

        if not sample.frames:
            raise UserError("unreadable", "No frames could be read from this video.",
                            "It may be damaged or use an unsupported codec. Try exporting it as an H.264 MP4.", 422)
        sample.height, sample.width = sample.frames[0][1].shape[:2]
        return sample
    finally:
        cap.release()
