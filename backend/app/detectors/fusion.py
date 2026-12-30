"""Combine all signals into one probability, a verdict and an explanation.

1. Neural models: each score becomes log-odds relative to that model's own
   threshold, is capped, and the models are AVERAGED (they are related).
   Weak input (small image, video frame) shrinks the result toward 50%.
2. Supporting signals (pixels, motion, size) are added but capped together, so a
   pile of weak hints can never outvote the models.
3. An explicit AI declaration in the file sets a high floor.
4. The label is stricter than the number. "High confidence: Authentic" needs
   the models AND evidence that a camera took it, because detectors regularly
   miss generators they have never seen. Absence of AI traces is not proof.
"""
from __future__ import annotations

import numpy as np

from . import Signal, logit, sigmoid

MODEL_CAP = 3.5       # one model can move the result to about 97%, never to 100%
SUPPORT_CAP = 0.8     # combined limit for pixel, motion and size hints
PROB_RANGE = (0.03, 0.97)

LABELS = {
    "high_ai": "High confidence: AI-generated",
    "likely_ai": "Likely AI-generated",
    "uncertain": "Uncertain",
    "likely_authentic": "Likely authentic",
    "high_authentic": "High confidence: Authentic",
}


def model_log_odds(prob: float, threshold: float) -> float:
    return float(np.clip(logit(prob) - logit(threshold), -MODEL_CAP, MODEL_CAP))


def fuse(kind: str, scores: list[float], signals: list[Signal], warnings: list[str],
         frame_share: float | None = None) -> dict:
    """scores: one log-odds value per model. frame_share: share of video frames that look AI-made."""
    noun = "image" if kind == "image" else "video"
    declared = [s for s in signals if s.decisive]
    partial = bool(declared) and all("edit" in s.id for s in declared)
    evidence = [s for s in signals if s.group in {"provenance", "camera"} and not s.decisive]
    support = [s for s in signals if s.group in {"pixels", "motion", "file"}]

    total = float(np.clip(sum(s.log_odds for s in support), -SUPPORT_CAP, SUPPORT_CAP))
    total += sum(s.log_odds for s in evidence)
    spread = max(scores) - min(scores) if scores else 0.0
    disagree = len(scores) > 1 and max(scores) > 0.6 and min(scores) < -0.6
    if scores:
        # Image detectors lose accuracy on compressed video frames and tiny pictures.
        shrink = 0.8 if kind == "video" else 1.0
        if "small" in warnings or "graphic" in warnings:
            shrink *= 0.6
        total += float(np.mean(scores)) * shrink
    prob = float(np.clip(sigmoid(total), *PROB_RANGE))
    if declared:
        prob = max(prob, 0.85 if partial else 0.98)

    mixed = frame_share is not None and 0.25 < frame_share < 0.75
    weak_input = bool({"small", "graphic"} & set(warnings))
    camera = sum(s.log_odds for s in evidence) <= -0.5

    # --- Confidence and verdict -------------------------------------------
    if declared:
        verdict, confidence = ("likely_ai", "medium") if partial else ("high_ai", "high")
    elif not scores:
        # Without the models there is nothing here that deserves a verdict.
        verdict, confidence = "uncertain", "low"
    elif disagree and spread > 3:
        verdict, confidence = "uncertain", "low"
    else:
        verdict = "likely_ai" if prob >= 0.65 else "likely_authentic" if prob <= 0.35 else "uncertain"
        confidence = "low" if verdict == "uncertain" or disagree or mixed or weak_input else "medium"
        if confidence == "medium" and prob >= 0.90 and not camera:
            verdict, confidence = "high_ai", "high"
        elif confidence == "medium" and prob <= 0.10 and camera:
            verdict, confidence = "high_authentic", "high"

    # --- Plain-language explanation ---------------------------------------
    if partial:
        text = (f"The file says that generative AI was used on part of this {noun}. "
                "It may still be based on a real photo or recording.")
    elif declared:
        text = f"The file itself says so: {declared[0].title[0].lower() + declared[0].title[1:]}. " \
               "That is stronger evidence than any visual analysis."
        if declared[0].title.startswith(("Made", "File")):
            text = f"{declared[0].title}, according to information stored in the file. " \
                   "That is stronger evidence than any visual analysis."
    elif not scores:
        text = ("The AI detection models are not loaded, so only basic file and pixel checks ran. "
                "They cannot support a verdict on their own.")
    elif disagree and spread > 3:
        text = f"The two detection models disagree about this {noun}, so treat the percentage as a rough middle point."
    elif verdict == "uncertain":
        text = f"The evidence is mixed or weak. This {noun} could be either."
    elif verdict == "high_ai":
        text = f"The detection models found strong traces of AI generation in this {noun}, and nothing in the file contradicts them."
    elif verdict == "likely_ai":
        text = f"The detection models found traces of AI generation in this {noun}, but not enough for high confidence."
        if camera:
            text = f"The detection models found traces of AI generation, but the {noun} also carries camera data. " \
                   "One of the two is misleading."
    elif verdict == "high_authentic":
        text = f"The detection models found no sign of AI generation, and the file carries data from the camera that took it."
    else:
        text = f"The detection models found little sign of AI generation. The newest generators can slip past them, " \
               f"and nothing proves that a camera took this {noun}."
        if camera:
            text = "The detection models found little sign of AI generation, and the file carries camera data."
    if mixed and not declared:
        text += " Only some parts of the video look AI-made, so check the frames below."
    if weak_input and not declared and scores:
        text += " The picture is too small or graphic for a dependable reading."

    return {
        "verdict": verdict, "label": LABELS[verdict], "confidence": confidence,
        "ai_probability": round(prob * 100), "explanation": text,
    }
