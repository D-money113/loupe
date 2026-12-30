"""Pixel statistics: sensor noise, upsampling grids and generator-sized frames.

These are supporting evidence only. Modern generators imitate noise well and
JPEG compression wipes out most fine traces, so each check is worth at most a
fraction of one log-odds unit. They exist to explain and nudge, not to decide.
"""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from . import Signal

# Native output sizes of common image generators (either orientation).
GENERATOR_SIZES = {
    (1024, 1024), (1152, 896), (1216, 832), (1344, 768), (1536, 640),       # SDXL family
    (1536, 1024), (1792, 1024), (1024, 768), (1456, 816), (1232, 928),      # GPT Image, DALL-E, Midjourney
    (1408, 768), (1280, 896), (1408, 736), (2048, 2048), (1184, 864), (1248, 832), (512, 512), (768, 768),
}


def centre_tile(img: Image.Image, size: int = 1024) -> np.ndarray:
    """Greyscale centre crop at native resolution. Resizing would destroy the traces."""
    w, h = img.size
    cw, ch = min(w, size), min(h, size)
    box = ((w - cw) // 2, (h - ch) // 2, (w - cw) // 2 + cw, (h - ch) // 2 + ch)
    return np.asarray(img.convert("RGB").crop(box).convert("L"), np.float32)


def noise_floor(gray: np.ndarray, block: int = 16) -> tuple[float, float]:
    """Return (noise level in smooth areas, share of blocks that are perfectly flat).

    Real sensors leave grain even in a clear sky. We high-pass the picture, then
    read the noise from the calmest blocks, where there is no texture to confuse it.
    """
    h, w = (s // block * block for s in gray.shape)
    if h < 128 or w < 128:
        return -1.0, 0.0
    gray = gray[:h, :w]
    residual = gray - cv2.GaussianBlur(gray, (0, 0), 1.0)
    split = lambda a: a.reshape(h // block, block, w // block, block).transpose(0, 2, 1, 3).reshape(-1, block * block)
    res, val = split(residual), split(gray)
    std, mean = res.std(1), val.mean(1)
    flat = val.std(1) < 1e-3
    usable = std[~flat & (mean > 20) & (mean < 235)]  # skip clipped shadows and highlights
    level = float(np.percentile(usable, 10)) if usable.size >= 20 else -1.0
    return level, float(flat.mean())


def grid_score(gray: np.ndarray) -> float:
    """How strongly the noise repeats on an 8-pixel grid.

    Latent-diffusion decoders upsample 8x and can leave a faint regular lattice.
    In the frequency domain that shows as isolated peaks at multiples of 1/8.
    We compare those points with their neighbours, in robust standard deviations.
    """
    n = 512
    if min(gray.shape) < n:
        return 0.0
    y, x = ((s - n) // 2 for s in gray.shape)
    tile = gray[y:y + n, x:x + n]
    residual = tile - cv2.GaussianBlur(tile, (0, 0), 1.2)
    window = np.outer(np.hanning(n), np.hanning(n))
    spec = np.log1p(np.abs(np.fft.fft2(residual * window)))
    step, scores = n // 8, []
    for ky in range(0, n // 2 + 1, step):
        for kx in range(0, n, step):
            if ky == 0 or kx == 0:
                continue  # the axes carry natural horizontal and vertical edges
            ys, xs = np.arange(ky - 8, ky + 9) % n, np.arange(kx - 8, kx + 9) % n
            patch = spec[np.ix_(ys, xs)]
            peak = patch[7:10, 7:10].max()
            ring = patch.copy()
            ring[5:12, 5:12] = np.nan
            med = np.nanmedian(ring)
            mad = np.nanmedian(np.abs(ring - med)) * 1.4826 + 1e-6
            scores.append((peak - med) / mad)
    return float(np.median(scores))


def jpeg_is_light(img: Image.Image) -> bool:
    """True if JPEG compression is gentle enough for noise to survive."""
    tables = getattr(img, "quantization", None)
    return bool(tables) and float(np.mean(next(iter(tables.values())))) <= 12


def check_pixels(img: Image.Image, fmt: str, has_camera: bool) -> tuple[list[Signal], list[str]]:
    """Return (signals, quality warnings)."""
    signals: list[Signal] = []
    warnings: list[str] = []
    w, h = img.size
    gray = centre_tile(img)
    lossless = fmt == "PNG"
    readable = lossless or (fmt == "JPEG" and jpeg_is_light(img))
    level, flat = noise_floor(gray)

    if min(w, h) < 384:
        warnings.append("small")
    graphic = flat > 0.45
    if graphic:
        warnings.append("graphic")
        signals.append(Signal("graphic", "pixels", "Looks like a graphic or screenshot",
                              "Large areas have no variation at all. The detectors are built for "
                              "photo-like pictures, so this result is less reliable."))
    elif not readable:
        signals.append(Signal("compressed", "pixels", "Compression hides the fine grain",
                              "The image was compressed enough to erase the sensor noise that this check looks for."))
    elif level >= 0:
        if level < 0.35:
            signals.append(Signal("too_clean", "pixels", "Smooth areas are unusually clean",
                                  "Camera sensors normally leave a little grain in smooth areas. Its absence can "
                                  "mean AI generation, but also strong noise reduction or editing.", 0.3))
        elif level < 8:
            signals.append(Signal("grain", "pixels", "Has natural-looking grain",
                                  "Smooth areas contain fine noise like that from a camera sensor. "
                                  "Generators can imitate this, so it counts for little.", -0.2))

    # JPEG itself works on an 8-pixel grid, so this test only means something for lossless files.
    if lossless and not graphic:
        score = grid_score(gray)
        if score > 7:
            signals.append(Signal("grid", "pixels", "Faint 8-pixel repeating pattern",
                                  "AI image decoders can leave a regular grid like this. A picture that was "
                                  "once saved as a JPEG can show it too.", 0.3))

    if not has_camera and (max(w, h), min(w, h)) in GENERATOR_SIZES:
        signals.append(Signal("size", "file", f"Size matches common AI output ({w} × {h})",
                              "Several image generators produce exactly this size. So do some design tools "
                              "and website exports.", 0.35))
    return signals, warnings
