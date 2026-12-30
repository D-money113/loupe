"""Identify a file from its first bytes. File names and Content-Type can lie.

Accepting only these containers also matters for safety: it keeps playlist
formats (HLS, concat scripts) away from the video decoder, because a playlist
can tell a decoder to open other files or internal URLs.
"""
from __future__ import annotations

from pathlib import Path

_HEIF = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}


def sniff(path: Path) -> tuple[str, str] | None:
    """Return (kind, format), e.g. ("image", "JPEG"), or None if unsupported."""
    with open(path, "rb") as f:
        head = f.read(64)
    if head[:3] == b"\xff\xd8\xff":
        return "image", "JPEG"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "image", "PNG"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "WEBP"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "video", "WEBM"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in _HEIF:
            return "image", "HEIC"
        if brand in {b"avif", b"avis"}:
            return None
        return "video", "MOV" if brand == b"qt  " else "MP4"
    if head[4:8] in {b"moov", b"mdat", b"wide", b"free"}:
        return "video", "MOV"  # old QuickTime files can lack an ftyp box
    return None
