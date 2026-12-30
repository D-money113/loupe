"""A small in-memory job queue.

Nothing here touches a database. The media file is deleted the moment its
analysis ends, and the result disappears from memory after RESULT_TTL seconds.
Run ONE server process: jobs live in its memory (raise WORKERS for parallelism).
"""
from __future__ import annotations

import logging
import secrets
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import config
from .errors import Cancelled, UserError

log = logging.getLogger("loupe.jobs")


class Job:
    def __init__(self, folder: Path):
        self.id = secrets.token_urlsafe(16)  # unguessable: whoever has the id can read the result
        self.folder = folder
        self.status = "queued"
        self.stage = "Waiting for a free slot"
        self.progress = 0.0
        self.result: dict | None = None
        self.error: dict | None = None
        self.finished: float | None = None
        self.cancelled = threading.Event()

    def update(self, stage: str, progress: float) -> None:
        if self.cancelled.is_set():
            raise Cancelled
        self.stage, self.progress = stage, max(self.progress, min(progress, 0.99))

    def to_dict(self) -> dict:
        return {"id": self.id, "status": self.status, "stage": self.stage,
                "progress": round(self.progress, 3), "result": self.result, "error": self.error}


class JobStore:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()
        self.pool = ThreadPoolExecutor(config.WORKERS, thread_name_prefix="analysis")

    def check_capacity(self) -> None:
        with self.lock:
            waiting = sum(j.status == "queued" for j in self.jobs.values())
        if waiting >= config.MAX_QUEUED:
            raise UserError("busy", "Too many files are waiting right now.", "Try again in a minute.", 503)

    def submit(self, folder: Path, work: Callable[[Job], dict]) -> Job:
        self.purge()
        job = Job(folder)
        with self.lock:
            self.jobs[job.id] = job
        self.pool.submit(self._run, job, work)
        return job

    def _run(self, job: Job, work: Callable[[Job], dict]) -> None:
        try:
            if job.cancelled.is_set():
                raise Cancelled
            job.status = "running"
            job.result = work(job)
            job.progress, job.stage, job.status = 1.0, "Done", "done"
        except Cancelled:
            job.status = "cancelled"
        except UserError as exc:
            job.error, job.status = exc.to_dict(), "error"
        except Exception:
            log.exception("Analysis failed")
            job.error = {"code": "internal", "message": "The analysis failed unexpectedly.",
                         "hint": "Try again. If it keeps failing, try a different format."}
            job.status = "error"
        finally:
            shutil.rmtree(job.folder, ignore_errors=True)  # the privacy promise
            job.finished = time.monotonic()

    def get(self, job_id: str) -> Job | None:
        self.purge()
        with self.lock:
            return self.jobs.get(job_id)

    def purge(self) -> None:
        limit = time.monotonic() - config.RESULT_TTL
        with self.lock:
            for key in [k for k, j in self.jobs.items() if j.finished and j.finished < limit]:
                del self.jobs[key]


store = JobStore()
