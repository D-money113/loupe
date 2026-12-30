"""Video-only checks on short runs of consecutive frames.

1. Motion consistency: track every pixel from one frame to the next with optical
   flow, then see how much change that motion cannot explain. Objects that melt
   or morph leave a large unexplained remainder.
2. Texture flicker: fine detail in real footage changes smoothly. Some
   generators redraw it differently from frame to frame.
3. Face geometry: eyes, nose and mouth corners sit on a rigid skull. After
   removing position, size and tilt, their layout should not jitter.

The cut-offs are hand-set starting points, not learned from a labelled dataset.
They carry small weights, and none of them is used as evidence of authenticity.
"""
from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np

from . import Signal

log = logging.getLogger("loupe.temporal")


def _small(frame: np.ndarray, width: int = 320) -> np.ndarray:
    h, w = frame.shape[:2]
    size = (width, max(16, round(h * width / w)))
    return cv2.cvtColor(cv2.resize(frame, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def motion_residual(burst: list[np.ndarray]) -> float | None:
    """Share of frame-to-frame change that motion does not explain (0 = all explained)."""
    ratios = []
    for prev, nxt in zip(burst, burst[1:]):
        a, b = _small(prev), _small(nxt)
        change = np.abs(a.astype(np.float32) - b).mean()
        if change < 1.5 or change > 40:  # nothing moved, or a scene cut
            continue
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 4, 21, 3, 7, 1.5, 0)
        gy, gx = np.mgrid[0:a.shape[0], 0:a.shape[1]].astype(np.float32)
        warped = cv2.remap(b, gx + flow[..., 0], gy + flow[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ratios.append(np.abs(a.astype(np.float32) - warped).mean() / change)
    return float(np.median(ratios)) if len(ratios) >= 3 else None


def texture_flicker(burst: list[np.ndarray]) -> float | None:
    """Relative frame-to-frame jitter in the amount of fine detail."""
    if len(burst) < 5:
        return None
    energy = np.array([np.abs(cv2.Laplacian(_small(f), cv2.CV_32F)).mean() for f in burst])
    if energy.mean() < 0.5:
        return None
    # Second differences ignore steady trends such as a zoom or a focus pull.
    return float(np.median(np.abs(np.diff(energy, 2))) / energy.mean())


def landmark_jitter(points: np.ndarray) -> float | None:
    """points: (frames, 5, 2) face landmarks. Returns shape jitter relative to face size."""
    if len(points) < 5:
        return None
    centred = points - points.mean(1, keepdims=True)
    shape = centred / np.linalg.norm(centred, axis=(1, 2), keepdims=True)
    ref = shape[0]
    aligned = []
    for s in shape:  # rotate each face onto the first one (orthogonal Procrustes)
        u, _, vt = np.linalg.svd(s.T @ ref)
        aligned.append(s @ (u @ vt))
    second = np.diff(np.array(aligned), 2, axis=0)
    return float(np.median(np.linalg.norm(second, axis=(1, 2))))


def track_face(burst: list[np.ndarray], model: Path) -> np.ndarray | None:
    """Five landmarks of the main face in each frame, or None if it is not there throughout."""
    h, w = burst[0].shape[:2]
    scale = min(1.0, 640 / max(h, w))
    size = (round(w * scale), round(h * scale))
    detector = cv2.FaceDetectorYN.create(str(model), "", size, 0.8, 0.3, 50)
    points = []
    for frame in burst:
        _, faces = detector.detect(cv2.resize(frame, size))
        if faces is None:
            return None
        face = max(faces, key=lambda f: f[2] * f[3])
        if face[2] < 48:  # too small for landmark noise to mean anything
            return None
        points.append(face[4:14].reshape(5, 2))
    return np.array(points)


def check_motion(bursts: list[list[np.ndarray]], face_model: Path | None) -> list[Signal]:
    signals: list[Signal] = []
    median = lambda xs: float(np.median([x for x in xs if x is not None])) if any(x is not None for x in xs) else None

    residual = median([motion_residual(b) for b in bursts])
    if residual is None:
        signals.append(Signal("still", "motion", "Too little movement to check",
                              "The sampled parts barely move or are mostly cuts, so the motion checks do not apply."))
    elif residual > 0.6:
        signals.append(Signal("morphing", "motion", "Some movement does not add up",
                              "Parts of the picture change in ways that ordinary motion does not explain. Morphing "
                              "in AI video looks like this, but so do water, smoke, flashes and heavy compression.", 0.4))
    else:
        signals.append(Signal("motion_ok", "motion", "Movement is consistent",
                              "Objects move smoothly between frames. Recent AI video also passes this check, "
                              "so it does not count as evidence that the video is real."))

    flicker = median([texture_flicker(b) for b in bursts])
    if flicker is not None and flicker > 0.10:
        signals.append(Signal("flicker", "motion", "Fine detail flickers",
                              "The amount of detail jumps from frame to frame. AI video can do this, "
                              "and so can low-quality compression.", 0.3))

    if face_model is not None:
        jitters = []
        for burst in bursts:
            try:
                points = track_face(burst, face_model)
                jitters.append(landmark_jitter(points) if points is not None else None)
            except cv2.error as exc:
                log.warning("Face check skipped: %s", exc)
                break
        jitter = median(jitters)
        if jitter is not None and jitter > 0.06:
            signals.append(Signal("face_jitter", "motion", "Facial features shift unnaturally",
                                  "The spacing between eyes, nose and mouth jitters between frames, "
                                  "which can happen in face swaps and AI video.", 0.4))
        elif jitter is not None:
            signals.append(Signal("face_ok", "motion", "Face shape stays steady",
                                  "Eyes, nose and mouth keep a stable layout. Good AI video does this too, "
                                  "so it does not count either way."))
    return signals
