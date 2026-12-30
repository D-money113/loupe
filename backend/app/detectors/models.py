"""Neural detectors: small vision transformers run with ONNX Runtime on the CPU.

This is the main evidence. Both models are MIT-licensed ViT-S/16 networks that
take a 384x384 crop and output ONE logit; sigmoid(logit) = P(AI-generated).

* Community Forensics (Park & Owens) was trained on images from thousands of
  generators. That variety is what helps a detector cope with unseen ones.
* Detectra is a ViT-S/16 @384 tuned on newer commercial generators.

They share an architecture and may share training lineage, so agreement between
them is NOT two fully independent opinions. Fusion averages them for this
reason, and never multiplies their confidence.
"""
from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

from .. import config

log = logging.getLogger("loupe.models")


@dataclass
class ModelSpec:
    key: str
    name: str
    repo: str
    filename: str
    mean: tuple[float, float, float]
    std: tuple[float, float, float]
    resample: int
    threshold: float          # the operating point its authors recommend
    url: str = field(init=False)

    def __post_init__(self) -> None:
        self.url = f"https://huggingface.co/{self.repo}"


SPECS = [
    ModelSpec(
        key="community_forensics",
        name="Community Forensics ViT",
        repo="buildborderless/CommunityForensics-DeepfakeDet-ViT",
        # FP32 on purpose: the model card warns that the int8 files can differ
        # from it by tens of percentage points on unfamiliar generators.
        filename="onnx/model.onnx",
        mean=(0.48145466, 0.4578275, 0.40821073),  # CLIP normalisation
        std=(0.26862954, 0.26130258, 0.27577711),
        resample=Image.Resampling.BICUBIC,
        threshold=0.5,
    ),
    ModelSpec(
        key="detectra",
        name="Detectra v3",
        repo="Vontra/detectra-v1",
        filename="model.onnx",
        mean=(0.485, 0.456, 0.406),                # ImageNet normalisation
        std=(0.229, 0.224, 0.225),
        resample=Image.Resampling.BILINEAR,
        threshold=0.65,
    ),
]

FACE_REPO = "opencv/face_detection_yunet"
FACE_FILE = "face_detection_yunet_2023mar.onnx"

RESIZE_EDGE = 440
CROP = 384


def preprocess(img: Image.Image, spec: ModelSpec) -> np.ndarray:
    """Shortest edge -> 440, centre crop 384, normalise, NCHW. Matches the model cards."""
    img = img.convert("RGB")
    scale = RESIZE_EDGE / min(img.size)
    w, h = (max(CROP, round(s * scale)) for s in img.size)
    # Very long panoramas: crop first so the resize stays cheap.
    img = img.resize((w, h), spec.resample)
    left, top = (w - CROP) // 2, (h - CROP) // 2
    arr = np.asarray(img.crop((left, top, left + CROP, top + CROP)), np.float32) / 255.0
    arr = (arr - np.array(spec.mean, np.float32)) / np.array(spec.std, np.float32)
    return arr.transpose(2, 0, 1)[None]


def fetch(repo: str, filename: str) -> Path:
    """Return a local model file, downloading it from Hugging Face the first time."""
    local = config.MODEL_DIR / repo.replace("/", "--") / filename
    if local.is_file():
        return local
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(repo, filename, local_dir=config.MODEL_DIR / repo.replace("/", "--")))


class ModelRunner:
    """Loads one ONNX model and scores images."""

    def __init__(self, spec: ModelSpec, path: Path):
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        self.spec = spec
        self.session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name

    def score(self, img: Image.Image) -> float:
        out = self.session.run(None, {self.input_name: preprocess(img, self.spec)})[0]
        value = float(np.asarray(out, np.float64).reshape(-1)[0])
        if not np.isfinite(value):
            raise ValueError(f"{self.spec.key} returned a non-finite value")
        return 1 / (1 + np.exp(-np.clip(value, -30, 30)))


class ModelHub:
    """Loads everything in the background so the web server starts at once."""

    def __init__(self) -> None:
        self.runners: list[ModelRunner] = []
        self.face_model: Path | None = None
        self.errors: dict[str, str] = {}
        self.ready = threading.Event()
        self._started = False
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._started:
                return
            self._started = True
        threading.Thread(target=self._load, daemon=True, name="model-loader").start()

    def _load(self) -> None:
        try:
            if not config.ENABLE_MODELS:
                self.errors["all"] = "Turned off with ENABLE_MODELS=false"
                return
            for spec in SPECS:
                try:
                    self.runners.append(ModelRunner(spec, fetch(spec.repo, spec.filename)))
                    log.info("Loaded %s", spec.name)
                except Exception as exc:  # one missing model must not stop the rest
                    self.errors[spec.key] = f"{type(exc).__name__}: {exc}"[:300]
                    log.warning("Could not load %s: %s", spec.name, exc)
            try:
                self.face_model = fetch(FACE_REPO, FACE_FILE)
            except Exception as exc:
                self.errors["faces"] = f"{type(exc).__name__}: {exc}"[:300]
                log.warning("Could not load the face detector: %s", exc)
        finally:
            self.ready.set()

    def status(self) -> str:
        if not self.ready.is_set():
            return "loading"
        if len(self.runners) == len(SPECS):
            return "ready"
        return "partial" if self.runners else "unavailable"


hub = ModelHub()
