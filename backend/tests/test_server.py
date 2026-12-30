"""End-to-end tests against a real server on a local port."""
import http.server
import json
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest
import uvicorn

from app import config, fetcher, main
from app.errors import UserError


@pytest.fixture(scope="module")
def base():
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
    main.limiter.hits.clear()


def call(url, data=None, method=None):
    req = urllib.request.Request(url, data=data, method=method)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def finish(base, job):
    for _ in range(400):
        _, j = call(f"{base}/api/jobs/{job['id']}")
        if j["status"] in {"done", "error", "cancelled"}:
            return j
        time.sleep(0.05)
    raise AssertionError("job never finished")


def test_upload_and_cleanup(base, photo, tmp_path):
    photo.save(tmp_path / "a.jpg")
    code, job = call(f"{base}/api/analyze/file?name=..%2F..%2Fa.jpg", (tmp_path / "a.jpg").read_bytes())
    assert code == 202
    done = finish(base, job)
    assert done["status"] == "done" and done["result"]["media"]["name"] == "a.jpg"
    time.sleep(0.1)
    assert list(config.TEMP_DIR.iterdir()) == []  # nothing left on disk


def test_bad_uploads(base, monkeypatch):
    assert call(f"{base}/api/analyze/file", b"")[0] == 400
    code, job = call(f"{base}/api/analyze/file", b"plain text")
    assert finish(base, job)["error"]["code"] == "unsupported_type"
    monkeypatch.setattr(config, "MAX_VIDEO_MB", 0)
    code, r = call(f"{base}/api/analyze/file", b"12345")
    assert code == 413 and r["error"]["code"] == "too_large"


def test_rate_limit(base, monkeypatch):
    monkeypatch.setattr(main.limiter, "limit", 2)
    codes = [call(f"{base}/api/analyze/file", b"")[0] for _ in range(3)]
    assert codes == [400, 400, 429]


def test_unknown_job(base):
    assert call(f"{base}/api/jobs/nope")[0] == 404


@pytest.mark.parametrize("url", ["", "nonsense", "ftp://example.com/a.mp4", "file:///etc/passwd", "https://u:p@example.com/a",
                                 "http://example.com:22/", "http://localhost/a.mp4", "https://exa mple.com"])
def test_rejected_links(base, url):
    assert call(f"{base}/api/analyze/link", json.dumps({"url": url}).encode())[0] == 400


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "192.168.1.1", "0.0.0.0", "100.64.0.1",
                                "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"])
def test_private_addresses(ip):
    assert not fetcher.is_public(ip)


def test_private_links_are_refused(base):
    _, job = call(f"{base}/api/analyze/link", b'{"url": "http://127.0.0.1/a.mp4"}')
    assert finish(base, job)["error"]["code"] == "blocked_url"


def test_platform_matching():
    assert fetcher.platform_for("www.youtube.com") == "YouTube"
    assert fetcher.platform_for("vm.tiktok.com") == "TikTok"
    assert fetcher.platform_for("notyoutube.com") is None
    assert fetcher.platform_for("youtube.com.evil.example") is None


@pytest.fixture
def site(clip, monkeypatch):
    """A local website, reached by letting only the address check pass."""
    page = b'<html><video><source src="/clip.mp4?a=1&amp;b=2"></video></html>'

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/go":
                self.send_response(302)
                self.send_header("Location", "/clip.mp4")
                return self.end_headers()
            if path == "/evil":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest")
                return self.end_headers()
            body, kind = {"/clip.mp4": (clip.read_bytes(), "video/mp4"), "/page": (page, "text/html"),
                          "/empty": (b"<html></html>", "text/html")}[path]
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real, port = socket.create_connection, server.server_port
    monkeypatch.setattr(fetcher.socket, "create_connection", lambda addr, **k: real(("127.0.0.1", port), **k))
    resolve = fetcher.resolve
    monkeypatch.setattr(fetcher, "resolve", lambda h, p: ["8.8.8.8"] if h == "videos.example" else resolve(h, p))
    yield "http://videos.example"
    server.shutdown()


@pytest.mark.parametrize("path", ["/clip.mp4", "/go", "/page"])
def test_direct_redirected_and_embedded_videos(site, tmp_path, clip, path):
    folder = tmp_path / "out"
    folder.mkdir()
    file, name = fetcher.fetch_video(site + path, folder)
    assert file.read_bytes() == clip.read_bytes() and name == "clip.mp4"


@pytest.mark.parametrize("path,code", [("/evil", "blocked_url"), ("/empty", "no_video")])
def test_links_that_fail(site, tmp_path, path, code):
    with pytest.raises(UserError) as e:
        fetcher.fetch_video(site + path, tmp_path)
    assert e.value.code == code


def test_download_size_limit(site, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MAX_VIDEO_MB", 0)
    with pytest.raises(UserError) as e:
        fetcher.fetch_video(site + "/clip.mp4", tmp_path)
    assert e.value.code == "too_large"


def test_page_has_absolute_preview_links(base, monkeypatch):
    def page(host=None):
        req = urllib.request.Request(base + "/", headers={"Host": host} if host else {})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
            return r.read().decode()
    assert f'content="{base}/og.png"' in page()
    assert "evil" not in page('evil"><script>')
    monkeypatch.setattr(config, "PUBLIC_URL", "https://loupe.example")
    assert 'content="https://loupe.example/og.png"' in page()


# --- phone screen checks ---------------------------------------------------------
def phone_screen(clip_offset=0, picture=True):
    """White app screen with text lines and one noisy picture at (0, 500, 1080, 1300)."""
    import cv2
    import numpy as np
    screen = np.full((2200, 1080, 3), 255, np.uint8)
    for y in [*range(80, 460, 60), *range(1360, 2100, 60)]:
        cv2.putText(screen, "Some words in an app that people read", (30, y), 0, 1.4, (20, 20, 20), 3)
    if picture:
        rng = np.random.default_rng(1)
        tex = cv2.GaussianBlur(rng.integers(0, 255, (800, 1080, 3), np.uint8), (0, 0), 12)
        tex = cv2.normalize(tex, None, 0, 255, cv2.NORM_MINMAX)
        screen[500:1300] = np.roll(tex, clip_offset, 1)
    return screen


def jpeg(a):
    import cv2
    return cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()


def pack(frames):
    import struct
    return b"LOUPE1" + b"".join(struct.pack(">I", len(f)) + f for f in frames)


def test_screen_still_and_video(base, fake_models):
    fake_models(1, 1)
    code, r = call(f"{base}/api/screen", jpeg(phone_screen()))
    assert code == 200 and r["media"]["kind"] == "image" and r["confidence"] != "high"
    assert abs(r["media"]["height"] - 800) < 40 and r["media"]["width"] == 1080
    same = jpeg(phone_screen())
    assert call(f"{base}/api/screen", pack([same] * 3))[1]["media"]["kind"] == "image"
    code, r = call(f"{base}/api/screen", pack([jpeg(phone_screen(i * 40)) for i in range(5)]))
    assert r["media"]["kind"] == "video" and len(r["frames"]) == 5


def test_screen_never_claims_high_confidence(base, fake_models):
    fake_models(400, 400)
    import numpy as np
    bright = phone_screen()
    bright[500:1300] = 190 + bright[500:1300] // 5
    code, r = call(f"{base}/api/screen", jpeg(bright))
    assert r["verdict"] == "likely_ai" and r["confidence"] == "medium"


def test_screen_problems_are_spoken(base, fake_models):
    import numpy as np
    fake_models(1, 1)

    def say(data):
        req = urllib.request.Request(f"{base}/api/screen?format=text", data=data)
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
            assert r.headers["content-type"].startswith("text/plain")
            return r.read().decode()
    assert "percent A I" in say(jpeg(phone_screen()))
    assert "couldn't find" in say(jpeg(phone_screen(picture=False)))
    assert "blank" in say(jpeg(np.zeros((2200, 1080, 3), np.uint8)))
    assert "could not be read" in say(b"junk")
    assert "could not be read" in say(b"LOUPE1\xff\xff\xff\xffjunk")
    assert call(f"{base}/api/screen", b"junk")[0] == 422


# --- access key --------------------------------------------------------------------
def test_access_key(base, monkeypatch):
    def status(path, header=None):
        req = urllib.request.Request(base + path, data=b"{}", headers={"Authorization": header} if header else {})
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code
    paths = ["/api/analyze/file", "/api/analyze/link", "/api/screen"]
    monkeypatch.setattr(config, "REQUIRE_KEY", True)
    assert [status(p, "Bearer ") for p in paths] == [503] * 3   # required but not set: closed, not open
    monkeypatch.setattr(config, "ACCESS_KEY", "correct-horse-battery")
    for header in (None, "Bearer wrong", "correct-horse-battery", "Bearer correct-horse-batter"):
        assert [status(p, header) for p in paths] == [401] * 3
    assert all(status(p, "Bearer correct-horse-battery") not in (401, 503) for p in paths)
    assert call(f"{base}/api/config")[1]["needs_key"] is True
    monkeypatch.setattr(main.limiter, "limit", 1)
    main.limiter.hits.clear()
    assert [status(paths[0], "Bearer guess") for _ in range(2)] == [401, 429]   # guessing is limited


@pytest.mark.parametrize("reason,code", [("Sign in to confirm you\u2019re not a bot", "site_blocked"),
                                         ("This video is private", "private"), ("HTTP Error 500", "site_error")])
def test_video_site_refusals_are_explained(monkeypatch, tmp_path, reason, code):
    import sys
    import types

    class YoutubeDL:
        def __init__(self, options): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def extract_info(self, url, download): raise RuntimeError(reason)
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=YoutubeDL))
    with pytest.raises(UserError) as e:
        fetcher.fetch_video("https://youtu.be/abc", tmp_path)
    assert e.value.code == code
