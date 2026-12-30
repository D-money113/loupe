"""Download the video behind a link, safely.

A server that opens links typed in by strangers can be tricked into reaching
internal services ("SSRF"). Two rules prevent that here:

* yt-dlp only ever receives links to the well-known sites in PLATFORMS.
* Every other link goes through `safe_get`, which resolves the host itself,
  refuses private addresses, connects to the exact address it checked, and
  repeats all of this for each redirect.
"""
from __future__ import annotations

import html
import http.client
import ipaddress
import logging
import re
import socket
import ssl
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from . import config
from .errors import Cancelled, UserError
from .sniff import sniff

log = logging.getLogger("loupe.fetcher")

PLATFORMS = {
    "youtube.com": "YouTube", "youtu.be": "YouTube", "tiktok.com": "TikTok", "instagram.com": "Instagram",
    "facebook.com": "Facebook", "fb.watch": "Facebook", "x.com": "X", "twitter.com": "X", "vimeo.com": "Vimeo",
    "reddit.com": "Reddit", "v.redd.it": "Reddit", "dailymotion.com": "Dailymotion", "dai.ly": "Dailymotion",
    "streamable.com": "Streamable", "threads.net": "Threads", "threads.com": "Threads",
}
UA = "Mozilla/5.0 (compatible; Loupe/1.0; media check)"
NAT64 = ipaddress.ip_network("64:ff9b::/96")
SAVE_HINT = "Save the video to your device and upload the file instead."


def platform_for(host: str) -> str | None:
    host = host.lower().rstrip(".")
    return next((name for d, name in PLATFORMS.items() if host == d or host.endswith("." + d)), None)


def check_url(url: str) -> str:
    """Tidy and validate a link. Raises UserError if it can never work."""
    url = url.strip()
    if url and "://" not in url:
        url = "https://" + url
    bad = UserError("bad_url", "That does not look like a video link.",
                    "Paste the full address, starting with https://")
    if not url or len(url) > 2048 or re.search(r"[\s\x00-\x1f\\]", url):
        raise bad
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise bad from None
    if parts.scheme not in {"http", "https"} or not parts.hostname or "." not in parts.hostname:
        raise bad
    if parts.username or parts.password or port not in {None, 80, 443}:
        raise bad
    return url


# --------------------------------------------------------------------------
# Safe HTTP
# --------------------------------------------------------------------------
def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return is_public(str(ip.ipv4_mapped))
        if ip.sixtofour or ip.teredo or ip in NAT64:  # these can wrap a private IPv4 address
            return False
    return ip.is_global and not ip.is_multicast


def resolve(host: str, port: int) -> list[str]:
    """Resolve once and return the addresses, all known to be public."""
    try:
        found = [i[4][0] for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (socket.gaierror, UnicodeError):
        raise UserError("not_found", "That website could not be found.", "Check the link for typos.") from None
    if not found or not all(is_public(a) for a in found):
        raise UserError("blocked_url", "That address cannot be reached from here.",
                        "Only links to public websites work.")
    return list(dict.fromkeys(found))


def _connect(url: str) -> tuple[http.client.HTTPConnection, str]:
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    host, port = parts.hostname, parts.port or (443 if secure else 80)
    # Connect to the checked address, not the name: a second DNS lookup could
    # return something else ("DNS rebinding"). TLS still verifies the name.
    sock, problem = None, OSError("no address")
    for address in resolve(host, port)[:4]:
        try:
            sock = socket.create_connection((address, port), timeout=10)
            sock.settimeout(20)
            break
        except OSError as exc:
            problem = exc
    if sock is None:
        raise problem
    if secure:
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
    conn = http.client.HTTPConnection(host, port, timeout=20)
    conn.sock, conn.default_port = sock, port  # default_port keeps ":443" out of the Host header
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return conn, path


def safe_get(url: str, dest: Path, on_progress, cancelled) -> tuple[str, str]:
    """Stream a URL into `dest`. Returns (final URL, content type)."""
    limit = config.MAX_VIDEO_MB * 1024 * 1024
    deadline = time.monotonic() + config.DOWNLOAD_TIMEOUT
    for _ in range(6):
        conn = None
        try:
            conn, path = _connect(url)
            conn.request("GET", path, headers={"User-Agent": UA, "Accept": "video/*,text/html;q=0.8,*/*;q=0.5",
                                               "Accept-Encoding": "identity"})
            res = conn.getresponse()
            if res.status in {301, 302, 303, 307, 308}:
                url = check_url(urljoin(url, res.getheader("Location") or ""))
                continue
            if res.status in {401, 403}:
                raise UserError("private", "That site refused to share the video.",
                                "It may need a login. " + SAVE_HINT)
            if res.status in {404, 410}:
                raise UserError("not_found", "Nothing was found at that link.", "Check that the video is still online.")
            if res.status != 200:
                raise UserError("site_error", f"That site returned an error ({res.status}).", "Try again in a minute.")
            total = int(res.getheader("Content-Length") or 0) if (res.getheader("Content-Length") or "").isdigit() else 0
            if total > limit:
                raise too_large()
            done = 0
            with open(dest, "wb") as out:
                while chunk := res.read(256 * 1024):
                    if cancelled():
                        raise Cancelled
                    done += len(chunk)
                    if done > limit:
                        raise too_large()
                    if time.monotonic() > deadline:
                        raise too_slow()
                    out.write(chunk)
                    on_progress(done / total if total else 0.5)
            return url, (res.getheader("Content-Type") or "").lower()
        except (OSError, http.client.HTTPException) as exc:
            log.info("Fetch failed: %s", type(exc).__name__)
            raise UserError("site_error", "The connection to that site failed.", "Try again, or upload the file.") from None
        finally:
            if conn:
                conn.close()
    raise UserError("site_error", "That link redirects too many times.", SAVE_HINT)


def too_large() -> UserError:
    return UserError("too_large", f"The linked video is larger than {config.MAX_VIDEO_MB} MB.",
                     "Try a shorter or lower-quality version.", 413)


def too_slow() -> UserError:
    return UserError("timeout", "The download took too long.", "Try again later, or upload the file.", 504)


def find_video_link(page: str, base: str) -> str | None:
    """Find a plain video file mentioned in a web page."""
    patterns = [
        r"<meta[^>]+(?:property|name)=[\"'](?:og:video(?::secure_url|:url)?|twitter:player:stream)[\"'][^>]+content=[\"']([^\"']+)",
        r"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]+(?:property|name)=[\"']og:video(?::secure_url|:url)?[\"']",
        r"<(?:video|source)[^>]+src=[\"']([^\"']+)",
        r"[\"'](https?://[^\"'\s<>]+\.(?:mp4|webm|mov)(?:\?[^\"'\s<>]*)?)[\"']",
    ]
    for pattern in patterns:
        for m in re.finditer(pattern, page, re.I):
            link = urljoin(base, html.unescape(m.group(1)))
            if link.startswith(("http://", "https://")) and ".m3u8" not in link and "/embed" not in link:
                return link
    return None


# --------------------------------------------------------------------------
# Known video sites
# --------------------------------------------------------------------------
def download_platform(url: str, site: str, folder: Path, on_progress, cancelled) -> tuple[Path, str]:
    try:
        import yt_dlp
    except ImportError:
        raise UserError("unsupported_link", f"{site} links are not set up on this server.", SAVE_HINT, 501) from None

    limit = config.MAX_VIDEO_MB * 1024 * 1024
    deadline = time.monotonic() + config.DOWNLOAD_TIMEOUT

    def hook(d: dict) -> None:
        if cancelled():
            raise Cancelled
        done, total = d.get("downloaded_bytes") or 0, d.get("total_bytes") or d.get("total_bytes_estimate") or 0
        if done > limit:
            raise too_large()
        if time.monotonic() > deadline:
            raise too_slow()
        on_progress(min(done / total, 1) if total else 0.5)

    options = {
        # Sound is not analysed, so prefer a picture-only stream. 720p keeps enough
        # detail for the detectors, which look at a 384 px crop. No merging = no ffmpeg needed.
        "format": "bv*[height<=720][ext=mp4][protocol^=http]/b[height<=720][ext=mp4]/bv*[height<=720]/b[height<=720]/bv*/b",
        "outtmpl": str(folder / "video.%(ext)s"),
        "noplaylist": True, "playlist_items": "1", "quiet": True, "no_warnings": True, "noprogress": True,
        "socket_timeout": 20, "retries": 2, "max_filesize": limit, "cachedir": False,
        "progress_hooks": [hook],
    }
    if config.COOKIES_FILE:
        options["cookiefile"] = config.COOKIES_FILE
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False)
            if info.get("_type") == "playlist":
                info = next((e for e in info.get("entries") or [] if e), None) or {}
            if not info:
                raise UserError("no_video", f"No video was found at that {site} link.", "Link to a single video post.")
            if info.get("is_live"):
                raise UserError("live", "Live streams cannot be checked.", "Wait until the recording is available.")
            if (info.get("duration") or 0) > config.MAX_LINK_SECONDS:
                raise UserError("too_long", f"That video is longer than {config.MAX_LINK_SECONDS // 60} minutes.",
                                "Upload a short clip of the part you want to check.")
            ydl.process_ie_result(info, download=True)
    except (UserError, Cancelled):
        raise
    except Exception as exc:
        # yt-dlp can wrap errors raised in the hook, so look underneath first.
        cause = exc
        while cause is not None:
            if isinstance(cause, (UserError, Cancelled)):
                raise cause
            cause = cause.__cause__ or cause.__context__
        reason = str(exc).lower()
        log.info("%s download failed: %s", site, re.sub(r"\[\S+\] \S+:|https?://\S+", "[link]", str(exc))[:300])  # not whose video
        if "not a bot" in reason or "captcha" in reason:
            raise UserError("site_blocked", f"{site} blocks downloads from this server.",
                            "Nothing is wrong with your link. Play the video and ask the Loupe phone app, "
                            "or save the video to your device and upload the file.") from None
        if any(w in reason for w in ("login", "log in", "sign in", "private", "cookies", "rate-limit")):
            raise UserError("private", f"{site} did not allow this video to be downloaded.",
                            "It may be private or need a login. " + SAVE_HINT) from None
        raise UserError("site_error", f"The video could not be downloaded from {site}.",
                        "Video sites often block automated downloads. " + SAVE_HINT) from None
    files = [p for p in folder.iterdir() if p.name.startswith("video.") and p.suffix != ".part"]
    if not files:
        raise too_large()  # yt-dlp silently skips files above max_filesize
    return max(files, key=lambda p: p.stat().st_size), str(info.get("title") or site)[:200]


def fetch_video(url: str, folder: Path, on_progress=lambda share: None, cancelled=lambda: False) -> tuple[Path, str]:
    """Download a link into `folder`. Returns (file, display name)."""
    url = check_url(url)
    host = urlsplit(url).hostname or ""
    if site := platform_for(host):
        if not config.ENABLE_SITES:
            raise UserError("sites_off", f"{site} links are not supported here.",
                            "Play the video and ask the Loupe phone app, or save the video and upload the file.")
        return download_platform(url, site, folder, on_progress, cancelled)

    dest = folder / "download"
    final, kind = safe_get(url, dest, on_progress, cancelled)
    if sniff(dest) is None and "html" in kind:
        # A normal web page: look for a video file in it, then fetch that with the same checks.
        page = dest.read_bytes()[:3_000_000].decode("utf-8", "ignore")
        link = find_video_link(page, final)
        if not link:
            raise UserError("no_video", "No downloadable video was found on that page.", SAVE_HINT)
        final, _ = safe_get(check_url(link), dest, on_progress, cancelled)
    found = sniff(dest)
    if found is None:
        raise UserError("no_video", "That link does not lead to a supported video.",
                        "MP4, MOV and WEBM files work. " + SAVE_HINT)
    return dest, (urlsplit(final).path.rsplit("/", 1)[-1] or host)[:200]
