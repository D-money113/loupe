import os
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("ENABLE_MODELS", "false")  # tests never download weights
os.environ.setdefault("TEMP_DIR", tempfile.mkdtemp(prefix="loupe-test-"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PIL import Image  # noqa: E402


# --- A tiny ONNX writer, so the real inference path can run without weights ---
def _varint(n):
    n &= (1 << 64) - 1
    out = b""
    while True:
        out += bytes([(n & 127) | (128 if n > 127 else 0)])
        n >>= 7
        if not n:
            return out


def _f(num, value):
    if isinstance(value, int):
        return _varint(num << 3) + _varint(value)
    value = value.encode() if isinstance(value, str) else value
    return _varint(num << 3 | 2) + _varint(len(value)) + value


def tiny_onnx(path: Path, gain: float) -> Path:
    """logit = gain * mean(pixel_values), output shape 1x1, like the real models."""
    def io(name, dims):
        shape = b"".join(_f(1, _f(1, d)) for d in dims)
        return _f(1, name) + _f(2, _f(1, _f(1, 1) + _f(2, shape)))

    def ints(name, *vals):
        return _f(1, name) + b"".join(_f(8, v) for v in vals) + _f(20, 7)

    def node(op, ins, out, *attrs):
        return b"".join(_f(1, i) for i in ins) + _f(2, out) + _f(4, op) + b"".join(_f(5, a) for a in attrs)

    const = _f(2, 1) + _f(8, "g") + _f(9, struct.pack("<f", gain))
    graph = (_f(1, node("ReduceMean", ["pixel_values"], "m", ints("axes", 1, 2, 3), _f(1, "keepdims") + _f(3, 0) + _f(20, 2)))
             + _f(1, node("Mul", ["m", "g"], "s"))
             + _f(1, node("Flatten", ["s"], "logit", _f(1, "axis") + _f(3, 1) + _f(20, 2)))
             + _f(2, "tiny") + _f(5, const) + _f(11, io("pixel_values", [1, 3, 384, 384])) + _f(12, io("logit", [1, 1])))
    path.write_bytes(_f(1, 8) + _f(7, graph) + _f(8, _f(1, "") + _f(2, 13)))
    return path


@pytest.fixture
def photo():
    """A smooth scene with sensor-like noise."""
    rng = np.random.default_rng(1)
    y, x = np.mgrid[0:900, 0:1200]
    base = 120 + 60 * np.sin(x / 190) + 30 * np.cos(y / 140)
    rgb = np.stack([base, base * 0.95, base * 0.9], -1) + rng.normal(0, 3, (900, 1200, 3))
    return Image.fromarray(rgb.clip(0, 255).astype(np.uint8))


@pytest.fixture
def clip(tmp_path):
    """Two seconds of a textured square sliding over a textured background."""
    rng = np.random.default_rng(2)
    bg = cv2.GaussianBlur(rng.integers(0, 255, (480, 640, 3), np.uint8), (0, 0), 3)
    fg = cv2.GaussianBlur(rng.integers(0, 255, (160, 160, 3), np.uint8), (0, 0), 2)
    path = tmp_path / "clip.mp4"
    out = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 24, (640, 480))
    for i in range(48):
        frame = np.roll(bg, i * 2, 1).copy()
        frame[150:310, 40 + i * 6:200 + i * 6] = fg
        out.write(frame)
    out.release()
    return path


@pytest.fixture
def fake_models(tmp_path, monkeypatch):
    """Put two tiny models in the hub. set(gain, gain) controls what they answer."""
    from app.detectors import models

    def install(*gains):
        runners = [models.ModelRunner(s, tiny_onnx(tmp_path / f"{s.key}.onnx", g)) for s, g in zip(models.SPECS, gains)]
        monkeypatch.setattr(models.hub, "runners", runners)
        models.hub.ready.set()

    models.hub.ready.set()
    return install


@pytest.fixture(scope="session")
def base():
    """The real server on a local port, shared by all tests."""
    import socket
    import threading
    import time

    import uvicorn

    from app import main
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(main.app, port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


@pytest.fixture(autouse=True)
def fresh_limits():
    from app import access, main
    main.limiter.hits.clear()
    access.free_used.clear()
