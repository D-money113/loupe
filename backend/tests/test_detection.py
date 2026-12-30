import json

import numpy as np
import pytest
from PIL import Image
from PIL.PngImagePlugin import PngInfo

from app.detectors import Signal, signal, temporal
from app.detectors.fusion import fuse
from app.detectors.metadata import check_markers, check_video_metadata, interpret_c2pa, metadata_bytes
from app.detectors.models import SPECS, combine, preprocess
from app.errors import UserError
from app.pipeline import analyze
from app.sniff import sniff

quiet = lambda *a: None
ids = lambda r: {s["id"] for s in r["signals"]}


def camera_exif():
    exif = Image.Exif()
    exif[271], exif[272] = "Canon", "Canon EOS R6"
    exif.get_ifd(0x8769).update({33434: 0.004, 33437: 2.8, 34855: 200, 37386: 50.0, 36867: "2026:01:02 03:04:05"})
    return exif


# --- whole-file analysis ------------------------------------------------------
def test_without_models_never_gives_a_verdict(photo, tmp_path, fake_models):
    photo.save(tmp_path / "a.jpg", quality=95)
    r = analyze(tmp_path / "a.jpg", "a.jpg", quiet)
    assert r["verdict"] == "uncertain" and r["confidence"] == "low"
    json.dumps(r)


def test_generation_settings_are_decisive(photo, tmp_path, fake_models):
    info = PngInfo()
    info.add_text("parameters", "a cat\nSteps: 30, Sampler: Euler a, CFG scale: 7")
    photo.save(tmp_path / "a.png", pnginfo=info)
    r = analyze(tmp_path / "a.png", "a.png", quiet)
    assert r["verdict"] == "high_ai" and r["ai_probability"] >= 98 and "gen_settings" in ids(r)
    assert r["signals"][0]["quote"].startswith("a cat Steps: 30")


def test_camera_photo_with_calm_models_is_high_authentic(photo, tmp_path, fake_models):
    fake_models(-40, -40)
    # brighten so the normalised mean is positive and the logit clearly negative
    bright = Image.eval(photo, lambda v: min(255, v + 70))
    bright.save(tmp_path / "a.jpg", quality=95, exif=camera_exif())
    r = analyze(tmp_path / "a.jpg", "a.jpg", quiet)
    assert "camera_exif" in ids(r)
    assert r["verdict"] == "high_authentic"
    assert len(r["models"]) == 2


def test_same_photo_without_camera_data_is_only_likely(photo, tmp_path, fake_models):
    fake_models(-40, -40)
    Image.eval(photo, lambda v: min(255, v + 70)).save(tmp_path / "a.jpg", quality=95)
    assert analyze(tmp_path / "a.jpg", "a.jpg", quiet)["verdict"] == "likely_authentic"


@pytest.mark.parametrize("ext", ["webp", "png", "jpg"])
def test_models_flag_ai(photo, tmp_path, fake_models, ext):
    fake_models(40, 40)
    Image.eval(photo, lambda v: min(255, v + 70)).save(tmp_path / f"a.{ext}")
    assert analyze(tmp_path / f"a.{ext}", "a", quiet)["verdict"] == "high_ai"


def test_transparent_and_tiny_images(tmp_path, fake_models):
    fake_models(1, 1)
    for mode, size in [("RGBA", (300, 200)), ("P", (64, 64)), ("LA", (1, 1)), ("L", (3000, 20)), ("I;16", (500, 500))]:
        Image.new(mode, size).save(tmp_path / "a.png")
        assert analyze(tmp_path / "a.png", "a", quiet)["confidence"] == "low"


def test_video(clip, fake_models):
    fake_models(1, 1)
    r = analyze(clip, "clip.mp4", quiet)
    assert r["media"]["kind"] == "video" and len(r["frames"]) == 16
    assert r["media"]["duration"] == pytest.approx(2.0, abs=0.1)
    assert "motion_ok" in ids(r)


def test_damaged_files(tmp_path, fake_models):
    for name, data in {"a.jpg": b"\xff\xd8\xff" + b"0" * 99, "a.mp4": b"\0\0\0\x18ftypisom" + b"0" * 99, "a.txt": b"hello"}.items():
        (tmp_path / name).write_bytes(data)
        with pytest.raises(UserError):
            analyze(tmp_path / name, name, quiet)


def test_playlists_never_reach_the_decoder(tmp_path):
    (tmp_path / "a.mp4").write_bytes(b"#EXTM3U\nhttp://169.254.169.254/")
    assert sniff(tmp_path / "a.mp4") is None


# --- provenance ----------------------------------------------------------------
def manifest(kind, state="Valid"):
    return {"active_manifest": "m", "validation_state": state, "manifests": {"m": {
        "signature_info": {"issuer": "Example"},
        "assertions": [{"label": "c2pa.actions.v2", "data": {"actions": [{"action": "c2pa.created",
                        "digitalSourceType": f"http://cv.iptc.org/newscodes/digitalsourcetype/{kind}"}]}}]}}}


def test_c2pa_meanings():
    s = interpret_c2pa(manifest("trainedAlgorithmicMedia"))[0]
    assert s.decisive and s.log_odds > 0
    assert interpret_c2pa(manifest("digitalCapture"))[0].log_odds < 0
    assert interpret_c2pa(manifest("digitalCapture", "Trusted"))[0].log_odds < -2
    assert not interpret_c2pa(manifest("trainedAlgorithmicMedia", "Invalid"))[0].decisive
    assert interpret_c2pa({}) == []


def test_label_scan_tells_full_from_partial():
    assert check_markers(b"x/trainedAlgorithmicMedia<")[0].id == "label_ai"
    assert check_markers(b"x/compositeWithTrainedAlgorithmicMedia<")[0].id == "label_ai_edit"
    assert check_markers(b"nothing") == []


def test_video_metadata(clip):
    assert check_video_metadata(metadata_bytes(clip, "MP4"))[0].id == "no_metadata"
    assert check_video_metadata(b"\0\0Made with Google AI\0")[0].decisive
    assert check_video_metadata(b"com.apple.quicktime.make")[0].log_odds < 0
    assert check_video_metadata(b"unsorable fluxions")[0].id == "no_metadata"


# --- pixels and motion ----------------------------------------------------------
def test_grid_is_found_only_when_present():
    rng = np.random.default_rng(3)
    plain = 128 + rng.normal(0, 3, (512, 512)).astype(np.float32)
    grid = plain.copy()
    grid[::8, ::8] += 25
    assert signal.grid_score(plain) < 7 < signal.grid_score(grid)


def test_noise_floor():
    rng = np.random.default_rng(4)
    ramp = np.tile(np.linspace(60, 200, 512, dtype=np.float32), (512, 1))
    assert signal.noise_floor(ramp)[0] < 0.35 < signal.noise_floor(ramp + rng.normal(0, 3, ramp.shape))[0]


def test_face_jitter_ignores_natural_movement():
    face = np.array([[30, 30], [70, 30], [50, 50], [35, 75], [65, 75]], float)
    moved = []
    for i in range(10):  # moves, grows and tilts, but stays the same face
        a = i * 0.05
        moved.append(face @ np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]]) * (1 + i * 0.03) + i * 4)
    moved = np.array(moved)
    assert temporal.landmark_jitter(moved) < 0.001
    assert temporal.landmark_jitter(moved + np.random.default_rng(5).normal(0, 4, moved.shape)) > 0.06


def test_morphing_scores_worse_than_motion():
    rng = np.random.default_rng(6)
    import cv2
    tex = lambda: cv2.normalize(cv2.GaussianBlur(rng.integers(0, 255, (240, 320, 3), np.uint8), (0, 0), 4),
                                None, 0, 255, cv2.NORM_MINMAX)
    base = tex()
    slide = [np.roll(base, i * 3, 1) for i in range(8)]
    melt = [cv2.addWeighted(base, 1 - i / 7, tex(), i / 7, 0) for i in range(8)]
    assert temporal.motion_residual(slide) < 0.6 < temporal.motion_residual(melt)


# --- fusion rules -----------------------------------------------------------------
def test_combining_models():
    both = lambda cf, dt: combine({"community_forensics": cf, "detectra": dt})
    assert both(0.0, 0.95)[0] > 2 and not both(0.0, 0.95)[1]      # silence does not cancel an alarm
    assert both(0.9, 0.95)[0] > both(0.0, 0.95)[0]                # agreement helps a little
    assert both(0.9, 0.02)[1]                                     # alarm only from the weaker model: clash
    assert -1.6 < both(0.0, 0.0)[0] < -1                          # no alarm is only weak evidence
    assert combine({"community_forensics": 0.0})[0] == 0          # alone, its silence says nothing
    curve = [combine({"detectra": p / 100})[0] for p in range(101)]
    assert curve == sorted(curve)


def test_fusion_rules():
    cam = Signal("camera_exif", "camera", "", "", -0.9)
    quietly, loudly = (-1.5, False), (3.5, False)
    assert fuse("image", quietly, [], [])["verdict"] == "likely_authentic"        # no camera proof
    assert fuse("image", quietly, [cam], [])["verdict"] == "high_authentic"
    assert fuse("image", loudly, [], [])["verdict"] == "high_ai"
    assert fuse("image", loudly, [cam], [])["verdict"] == "likely_ai"             # conflict lowers the claim
    assert fuse("image", (2.0, True), [], [])["verdict"] == "uncertain"           # models clash
    assert fuse("image", None, [cam], [])["verdict"] == "uncertain"
    assert fuse("image", loudly, [], ["small"])["confidence"] == "low"
    assert fuse("video", loudly, [], [], 0.5)["confidence"] == "low"              # only half the frames
    hints = [Signal(str(i), "pixels", "", "", 0.4) for i in range(9)]
    assert fuse("image", quietly, hints, [])["ai_probability"] < 35               # weak hints cannot outvote
    assert fuse("image", (30, False), hints, [])["ai_probability"] <= 97


def test_preprocess_shape():
    for size in [(384, 384), (4000, 300), (20, 900)]:
        assert preprocess(Image.new("RGB", size), SPECS[0]).shape == (1, 3, 384, 384)
