"""HTTP API and static files.

POST   /api/analyze/file    raw file as the request body, name in the X-File-Name header
POST   /api/analyze/link    {"url": "..."}
POST   /api/screen          screenshot, answers directly (?format=text for a sentence to speak)
GET    /api/jobs/{id}       progress, then the result
DELETE /api/jobs/{id}       cancel
GET    /api/config          limits and model status, for the web page
GET    /api/health          for uptime checks
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import mimetypes
import re
import shutil
import tempfile
import threading
import urllib.parse
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config
from . import billing, policies
from .access import check_key, forget_old_visitors, identify, metered, require_owner
from .detectors.models import hub
from .errors import UserError
from .fetcher import check_url, fetch_video
from .jobs import Job, store
from .pipeline import HEIC, analyze
from .ratelimit import client_ip, limiter
from .screen import analyze_screen

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def tidy_up(stop: threading.Event) -> None:
    """Keep the promises in the privacy policy: forget old IP addresses and ended accounts."""
    while not stop.is_set():
        try:
            limiter.forget()
            forget_old_visitors()
            if billing.enabled():
                billing.accounts().tidy()
        except Exception as exc:
            logging.getLogger("loupe").warning("Tidying up failed: %s", type(exc).__name__)
        stop.wait(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    shutil.rmtree(config.TEMP_DIR, ignore_errors=True)  # leftovers from a crash
    config.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    hub.start()
    stop = threading.Event()
    threading.Thread(target=tidy_up, args=(stop,), daemon=True, name="tidy").start()
    yield
    stop.set()
    for job in list(store.jobs.values()):
        job.cancelled.set()
    store.pool.shutdown(wait=False, cancel_futures=True)
    shutil.rmtree(config.TEMP_DIR, ignore_errors=True)


# mimetypes does not know this one everywhere, and phones ignore a manifest with the wrong type
mimetypes.add_type("application/manifest+json", ".webmanifest")

app = FastAPI(title="Loupe", version="1.0.0", lifespan=lifespan)


@app.exception_handler(UserError)
async def show_user_error(request: Request, exc: UserError) -> JSONResponse:
    return JSONResponse({"error": exc.to_dict()}, status_code=exc.status)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    elif not request.url.path.startswith(("/docs", "/redoc")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; media-src blob:; "
            "style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'")
    return response


def new_folder() -> Path:
    config.TEMP_DIR.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(dir=config.TEMP_DIR))


@app.post("/api/analyze/file")
async def analyze_file(request: Request) -> JSONResponse:
    # The file IS the request body (no multipart form). That lets us count bytes
    # as they arrive and stop at the limit instead of buffering a huge upload.
    limiter.check(client_ip(request))
    holder = await check_key(request, free=True)
    store.check_capacity()
    limit = config.MAX_VIDEO_MB * 1024 * 1024
    too_big = UserError("too_large", f"Files can be up to {config.MAX_VIDEO_MB} MB.",
                        "Trim or compress the video first.", 413)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise too_big
    # In a header, not the address, because hosting companies keep logs of addresses.
    given = urllib.parse.unquote(request.headers.get("x-file-name", "")) or request.query_params.get("name", "")
    name = Path(given.replace("\\", "/")).name[:200] or "Uploaded file"

    folder = new_folder()
    path, size = folder / "upload", 0
    try:
        with open(path, "wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise too_big
                out.write(chunk)
        if size == 0:
            raise UserError("empty", "That file is empty.", "Choose another file.")
    except BaseException:  # includes the browser closing the connection
        shutil.rmtree(folder, ignore_errors=True)
        raise
    try:
        work = metered(holder, lambda j: analyze(path, name, j.update))
    except UserError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    job = store.submit(folder, work)
    return JSONResponse(job.to_dict(), status_code=202)


@app.post("/api/analyze/link")
async def analyze_link(request: Request) -> JSONResponse:
    if not config.ENABLE_LINKS:
        raise UserError("links_off", "Links are turned off on this server.", "Upload the file instead.", 403)
    limiter.check(client_ip(request))
    holder = await check_key(request, free=True)
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > 10_000:
            raise UserError("bad_url", "That link is too long.")
    try:
        url = json.loads(body)["url"]
        assert isinstance(url, str)
    except Exception:
        raise UserError("bad_url", "Paste a video link first.") from None
    url = check_url(url)
    store.check_capacity()

    folder = new_folder()

    def work(job: Job) -> dict:
        job.update("Downloading the video", 0.01)
        path, name = fetch_video(url, folder, lambda s: job.update("Downloading the video", 0.3 * s),
                                 job.cancelled.is_set)
        result = analyze(path, name, lambda stage, p: job.update(stage, 0.3 + 0.7 * p))
        result["media"]["source_url"] = url
        return result

    try:
        counted = metered(holder, work)
    except UserError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return JSONResponse(store.submit(folder, counted).to_dict(), status_code=202)


@app.post("/api/screen")
async def check_screen(request: Request) -> Response:
    """For phones: send a screenshot, get the answer in the same request.

    With ?format=text even errors come back as a plain sentence with status 200,
    because the iPhone shortcut simply reads out whatever it receives.
    """
    as_text = request.query_params.get("format") == "text"
    try:
        limiter.check(client_ip(request))
        holder = await check_key(request)
        store.check_capacity()
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > config.MAX_IMAGE_MB * 1024 * 1024:
                raise UserError("too_large", f"Screenshots can be up to {config.MAX_IMAGE_MB} MB.", "", 413)
        if not data:
            raise UserError("empty", "No screenshot arrived.", "Check the shortcut's request body.")
        screenshot = bytes(data)
        work = metered(holder, lambda j: analyze_screen(screenshot, j.update))
        job = store.submit(new_folder(), work)
        try:
            for _ in range(500):  # 50 seconds, below the usual 60-second phone timeout
                if job.finished:
                    break
                await asyncio.sleep(0.1)
        finally:
            job.cancelled.set()
            store.jobs.pop(job.id, None)  # nothing to collect later, so forget it now
        if job.error:
            raise UserError(job.error["code"], job.error["message"], job.error["hint"], 422)
        if not job.result:
            raise UserError("timeout", "The check took too long.", "Try again in a minute.", 504)
    except UserError as exc:
        if as_text:
            return PlainTextResponse(f"{exc.message} {exc.hint}".strip())
        raise
    return PlainTextResponse(job.result["spoken"]) if as_text else JSONResponse(job.result)


@app.get("/api/jobs/{job_id}")
async def get_job(request: Request) -> JSONResponse:
    job = store.get(request.path_params["job_id"])
    if job is None:
        raise UserError("expired", "This result is no longer available.",
                        "Results are removed after a few minutes. Run the check again.", 404)
    return JSONResponse(job.to_dict())


@app.delete("/api/jobs/{job_id}")
async def cancel_job(request: Request) -> JSONResponse:
    job = store.get(request.path_params["job_id"])
    if job:
        job.cancelled.set()
    return JSONResponse({"ok": True})


@app.get("/api/config")
async def get_config(request: Request) -> JSONResponse:
    return JSONResponse({
        "max_image_mb": config.MAX_IMAGE_MB, "max_video_mb": config.MAX_VIDEO_MB,
        "max_link_minutes": config.MAX_LINK_SECONDS // 60, "links": config.ENABLE_LINKS,
        "sites": config.ENABLE_SITES, "needs_key": config.REQUIRE_KEY or billing.enabled(),
        "plans": billing.public_plans(), "free_checks": config.FREE_CHECKS if billing.enabled() else 0, "support": config.SUPPORT_EMAIL,
        "policies": policies.names(), "refund_days": config.REFUND_DAYS, "source": config.SOURCE_URL,
        "heic": HEIC, "result_minutes": max(1, config.RESULT_TTL // 60), "models": hub.status(),
    })


# --- plans and accounts (only on servers that sell keys, see billing.py) -----------
async def read_json(request: Request) -> dict:
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > 10_000:
            raise UserError("bad_request", "That request is too long.")
    try:
        data = json.loads(body or b"{}")
        assert isinstance(data, dict)
        return data
    except Exception:
        raise UserError("bad_request", "That request could not be read.") from None


async def main_key(request: Request) -> billing.Holder:
    limiter.check(client_ip(request))
    holder = await identify(request)
    if not holder.account or holder.slot != 0:
        raise UserError("main_only", "Only the plan's main key can do that.", "Ask the person who bought the plan.", 403)
    return holder


@app.post("/api/plans/checkout")
async def start_checkout(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    data = await read_json(request)
    url = await asyncio.to_thread(billing.checkout, str(data.get("plan")), data.get("yearly") is True,
                                  data.get("agreed") is True, public_origin(request))
    return JSONResponse({"url": url})


@app.post("/api/plans/claim")
async def claim_keys(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    data = await read_json(request)
    return JSONResponse(await asyncio.to_thread(billing.claim, str(data.get("session"))))


@app.get("/api/account")
async def get_account(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    holder = await identify(request)
    if holder.owner:
        return JSONResponse({"owner": True, "customers": billing.accounts().customers() if billing.enabled() else [],
                             "missing": config.missing_seller_details() if billing.enabled() else []})
    return JSONResponse(await asyncio.to_thread(billing.accounts().describe, holder))


@app.post("/api/account/reset")
async def reset_key(request: Request) -> JSONResponse:
    holder = await main_key(request)
    slot = (await read_json(request)).get("slot")
    if not isinstance(slot, int) or isinstance(slot, bool):
        raise UserError("no_key", "That key does not exist.", "", 404)
    billing.accounts().reset(holder.account, slot)
    return JSONResponse(await asyncio.to_thread(billing.accounts().describe, holder))


@app.post("/api/account/portal")
async def open_portal(request: Request) -> JSONResponse:
    holder = await main_key(request)
    return JSONResponse({"url": await asyncio.to_thread(billing.portal, holder.account, public_origin(request))})


@app.post("/api/owner/gift")
async def gift_plan(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    await require_owner(request)
    data = await read_json(request)
    billing.accounts().gift(str(data.get("plan")), str(data.get("note") or "Gift"))
    return JSONResponse({"owner": True, "customers": billing.accounts().customers()})


@app.post("/api/owner/end-gift")
async def end_gift(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    await require_owner(request)
    billing.accounts().revoke_gift(str((await read_json(request)).get("id")))
    return JSONResponse({"owner": True, "customers": billing.accounts().customers()})


@app.post("/api/owner/delete")
async def delete_account(request: Request) -> JSONResponse:
    limiter.check(client_ip(request))
    await require_owner(request)
    billing.accounts().delete(str((await read_json(request)).get("id")))
    return JSONResponse({"owner": True, "customers": billing.accounts().customers()})


@app.get("/api/health")
async def health(request: Request) -> JSONResponse:
    return JSONResponse({"ok": True, "models": hub.status(),
                         "loaded": [r.spec.name for r in hub.runners], "problems": hub.errors})


def public_origin(request: Request) -> str:
    """Link previews need absolute addresses, so work out where this page lives."""
    if config.PUBLIC_URL:
        return config.PUBLIC_URL
    host = request.headers.get("host", "")
    if not re.fullmatch(r"[A-Za-z0-9.\-]+(:\d+)?|\[[0-9A-Fa-f:]+\](:\d+)?", host):
        return ""
    scheme = request.url.scheme
    if config.TRUSTED_PROXY_HOPS and request.headers.get("x-forwarded-proto") in {"http", "https"}:
        scheme = request.headers["x-forwarded-proto"]
    return f"{scheme}://{host}"


@app.api_route("/", methods=["GET", "HEAD"])
async def home(request: Request) -> HTMLResponse:
    page = (config.STATIC_DIR / "index.html").read_text("utf-8")
    return HTMLResponse(page.replace("{{ORIGIN}}", html.escape(public_origin(request), quote=True)),
                        headers={"Cache-Control": "no-cache"})


async def policy(request: Request) -> HTMLResponse:
    name = request.url.path.strip("/")
    if name not in policies.names():
        raise UserError("not_found", "This server does not have that page.", "", 404)
    return HTMLResponse(policies.page(name), headers={"Cache-Control": "no-cache"})


for _name in ("terms", "refunds", "privacy"):
    app.api_route(f"/{_name}", methods=["GET", "HEAD"])(policy)

if config.STATIC_DIR.is_dir():
    app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True), name="web")
