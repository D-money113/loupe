"""What the file says about itself: C2PA credentials, generator settings, EXIF.

Metadata evidence is lopsided, and the weights reflect that:

* Present and saying "AI"      -> very strong. Few people fake an AI label.
* Present and saying "camera"  -> moderate. EXIF can be typed in by anyone.
* Missing                      -> says nothing. Messaging apps and social sites
                                  strip metadata from real and fake media alike.
"""
from __future__ import annotations

import json
import logging
import mmap
import re
import struct
from pathlib import Path

from PIL import ExifTags, Image

from . import Signal

log = logging.getLogger("loupe.metadata")

MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp",
        "HEIC": "image/heic", "MP4": "video/mp4", "MOV": "video/quicktime"}

# IPTC digital source types, used by C2PA and XMP to declare how media was made.
AI_FULL = "trainedAlgorithmicMedia"
AI_PART = "compositeWithTrainedAlgorithmicMedia"
CAMERA_TYPES = ("digitalCapture", "computationalCapture")

# Matched only against "which software made this" fields, never free captions,
# so that "not made with Midjourney" in a description does not trigger it.
GENERATORS = re.compile(
    r"\b(midjourney|dall[-· ]?e(?:\s?\d)?|stable[ _-]?diffusion|novelai|comfyui|automatic1111|"
    r"invokeai|adobe firefly|leonardo\.?ai|ideogram|runwayml|runway gen|google (?:ai|imagen|veo)|"
    r"made with google ai|openai|sora|black forest labs|flux\.?1|kling|pika labs|hailuo|"
    r"luma (?:ai|dream machine)|seedance|recraft)\b", re.I)


# --------------------------------------------------------------------------
# C2PA Content Credentials
# --------------------------------------------------------------------------
def _source_types(node) -> set[str]:
    """Collect every digitalSourceType value inside a manifest."""
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "digitalSourceType" and isinstance(value, str):
                found.add(value.rstrip("/").rsplit("/", 1)[-1])
            else:
                found |= _source_types(value)
    elif isinstance(node, list):
        for item in node:
            found |= _source_types(item)
    return found


def interpret_c2pa(store: dict) -> list[Signal]:
    """Turn a decoded C2PA manifest store into a signal."""
    manifests = store.get("manifests") or {}
    active = manifests.get(store.get("active_manifest")) or {}
    if not active:
        return []
    state = str(store.get("validation_state") or "").lower()
    # Older SDKs have no validation_state, only a list of failures.
    valid = state in {"valid", "trusted"} or (not state and not store.get("validation_status"))
    issuer = (active.get("signature_info") or {}).get("issuer") or "an unnamed issuer"
    own = _source_types(active)
    everything = _source_types(list(manifests.values()))

    if not valid:
        ai = AI_FULL in everything
        return [Signal(
            "c2pa_invalid", "provenance", "Content Credentials are broken",
            "The file carries a signed history, but the signature no longer matches the file. "
            "It was changed after signing" + (", and the old record mentions AI generation." if ai else "."),
            1.5 if ai else 0.0)]
    if AI_FULL in own:
        return [Signal("c2pa_ai", "provenance", "Signed as AI-generated",
                       f"Its Content Credentials, signed by {issuer}, say it was made by a generative AI model.",
                       5.0, decisive=True)]
    if AI_PART in everything or AI_FULL in everything:
        return [Signal("c2pa_ai_edit", "provenance", "Signed as containing AI-made parts",
                       f"Its Content Credentials, signed by {issuer}, record that generative AI was used "
                       "somewhere in its history. The rest may be a real photo or recording.",
                       3.0, decisive=True)]
    if own & set(CAMERA_TYPES):
        trusted = state == "trusted"
        return [Signal("c2pa_camera", "provenance", "Signed as captured by a camera",
                       f"Its Content Credentials, signed by {issuer}, say a camera captured it."
                       + ("" if trusted else " Loupe did not check the signer against a trust list, "
                          "so this counts as good evidence and not as proof."),
                       -2.5 if trusted else -1.5)]
    return [Signal("c2pa_other", "provenance", "Has Content Credentials",
                   f"Signed by {issuer}, with no statement about AI use or camera capture.")]


def check_c2pa(path: Path, fmt: str) -> list[Signal]:
    if fmt not in MIME:
        return []
    try:
        import c2pa
    except Exception:
        return []  # optional dependency; the raw marker scan below still runs
    try:
        with open(path, "rb") as stream:
            store = json.loads(c2pa.Reader(MIME[fmt], stream).json())
        return interpret_c2pa(store)
    except Exception as exc:  # raised for the usual case: no manifest in the file
        log.debug("No C2PA manifest: %s", exc)
        return []


# --------------------------------------------------------------------------
# Raw markers (XMP / IPTC labels, and C2PA when the library is not installed)
# --------------------------------------------------------------------------
def metadata_bytes(path: Path, fmt: str, limit: int = 8_000_000) -> bytes:
    """Bytes that can hold metadata, leaving out compressed picture data where we can."""
    size = path.stat().st_size
    if fmt not in {"MP4", "MOV"}:
        with open(path, "rb") as f:
            if size <= limit:
                return f.read()
            head = f.read(limit // 2)
            f.seek(-limit // 2, 2)
            return head + f.read()
    # MP4/MOV: walk the top-level boxes and skip the media itself ("mdat").
    out, pos = b"", 0
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        while pos + 8 <= size and len(out) < limit:
            length, box = struct.unpack(">I4s", m[pos:pos + 8])
            if length == 1 and pos + 16 <= size:
                length = struct.unpack(">Q", m[pos + 8:pos + 16])[0]
            elif length == 0:
                length = size - pos
            if length < 8:
                break
            if box != b"mdat":
                out += m[pos:min(pos + length, pos + limit, size)]
            pos += length
    return out[:limit]


def check_markers(raw: bytes) -> list[Signal]:
    note = " The label is not cryptographically checked, but it is rarely added by mistake."
    if AI_FULL.encode() in raw:
        return [Signal("label_ai", "provenance", "Labelled as AI-generated",
                       "The file contains the standard industry label for media made by a generative AI model." + note,
                       4.0, decisive=True)]
    if AI_PART.encode() in raw:
        return [Signal("label_ai_edit", "provenance", "Labelled as containing AI-made parts",
                       "The file contains the standard industry label for media edited with generative AI." + note,
                       2.6, decisive=True)]
    return []


# --------------------------------------------------------------------------
# Image metadata
# --------------------------------------------------------------------------
def _text(value) -> str:
    if isinstance(value, bytes):
        # EXIF UserComment starts with an 8-byte character code.
        if value[:8] == b"UNICODE\0":
            body = value[8:]
            enc = "utf-16-be" if body[:1] == b"\0" else "utf-16-le"
            return body.decode(enc, "ignore")
        return value.replace(b"ASCII\0\0\0", b"").decode("utf-8", "ignore")
    return str(value)


def _settings_found(info: dict[str, str]) -> tuple[str, str] | None:
    """Recognise saved generation settings. Returns (tool, readable excerpt)."""
    for key, value in info.items():
        if "Steps:" in value and ("Sampler" in value or "CFG scale" in value):
            return "a Stable Diffusion web interface", value
        if key in {"prompt", "workflow"} and ("class_type" in value or '"nodes"' in value):
            return "ComfyUI", ""  # a node graph, not readable as a quotation
        if key in {"invokeai_metadata", "sd-metadata", "invokeai_graph"}:
            return "InvokeAI", ""
        if key == "Comment" and '"sampler"' in value and '"steps"' in value:
            return "NovelAI", ""
        if key == "Description" and "Job ID:" in value and "--" in value:
            return "Midjourney", value
    return None


def check_image_metadata(img: Image.Image, raw: bytes) -> tuple[list[Signal], bool]:
    """Return (signals, has_camera_data)."""
    signals: list[Signal] = []
    info = {k: _text(v)[:200_000] for k, v in img.info.items()
            if isinstance(k, str) and isinstance(v, (str, bytes)) and k not in {"exif", "icc_profile", "xmp"}}
    try:
        exif = img.getexif()
        base = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.items()}
        sub = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif.get_ifd(ExifTags.IFD.Exif).items()}
    except Exception:
        base, sub = {}, {}
    if "UserComment" in sub:
        info["UserComment"] = _text(sub["UserComment"])

    tool = _settings_found(info)
    if tool:
        signals.append(Signal("gen_settings", "provenance", "Contains AI generation settings",
                              f"The prompt settings that {tool[0]} saves inside its images are still in this file.",
                              5.0, quote=tool[1], decisive=True))

    # Fields that name the software used.
    fields = [_text(base.get("Software", "")), _text(base.get("Make", "")), info.get("Software", "")]
    for tag in (rb"CreatorTool", rb"photoshop:Credit", rb"Iptc4xmpExt:AISystemUsed"):
        for m in re.finditer(tag + rb"(?:=\"|>)([^\"<]{1,200})", raw):
            fields.append(m.group(1).decode("utf-8", "ignore"))
    named, field = next(((m.group(0), f) for f in fields if (m := GENERATORS.search(f))), (None, ""))
    if named and not tool:
        signals.append(Signal("gen_software", "provenance", f"Made with {named}",
                              "The software field in the file names a generative AI tool.", 3.5,
                              quote=field, decisive=True))

    make, model = _text(base.get("Make", "")).strip("\0 "), _text(base.get("Model", "")).strip("\0 ")
    exposure = [t for t in ("ExposureTime", "FNumber", "ISOSpeedRatings", "FocalLength", "DateTimeOriginal") if t in sub]
    has_camera = bool((make or model) and len(exposure) >= 3) and not signals
    if has_camera:
        name = model if model.lower().startswith(make.lower()) else f"{make} {model}".strip()
        signals.append(Signal("camera_exif", "camera", "Has detailed camera data",
                              f"The file records a {name[:60]} with matching exposure settings. "
                              "Camera data can be faked, so it counts as moderate evidence.", -0.9))
    elif not signals:
        signals.append(Signal("no_metadata", "camera", "No camera data",
                              "This is normal for screenshots and anything sent through a messaging app or "
                              "social site, so it does not count either way."))
    return signals, has_camera


def check_video_metadata(raw: bytes) -> list[Signal]:
    # Restrict the name search to metadata value areas: QuickTime text atoms, keys and XMP.
    text = " ".join(m.group().decode("latin1") for m in re.finditer(rb"[\x20-\x7e]{5,400}", raw))
    m = GENERATORS.search(text)
    if m:
        return [Signal("gen_software", "provenance", f"File data mentions {m.group(0)}",
                       "The name of a generative AI tool appears in the information stored inside the video file.",
                       3.0, decisive=True)]
    if '"AIGC"' in text or re.search(r"\bAIGC\b.{0,40}Label", text):
        return [Signal("aigc_label", "provenance", "Labelled as AI-generated (AIGC)",
                       "The file carries the AIGC label that some platforms attach to generated media.",
                       4.0, decisive=True)]
    if re.search(r"com\.apple\.quicktime\.(make|model)|com\.android\.(version|manufacturer|capture)", text):
        return [Signal("camera_video", "camera", "Has phone recording data",
                       "The file carries data that phones write when they record video. "
                       "It can be copied or faked, so it counts as moderate evidence.", -0.9)]
    return [Signal("no_metadata", "camera", "No recording data",
                   "Editing apps and video sites remove this information, so it does not count either way.")]
