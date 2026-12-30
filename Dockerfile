FROM python:3.12-slim

# yt-dlp needs a JavaScript runtime for YouTube; Deno is its default.
COPY --from=denoland/deno:bin /deno /usr/local/bin/deno

RUN useradd --create-home app
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=app backend/ .
RUN chown app /srv
USER app

# Bake the models into the image so the first check is fast.
RUN python scripts/download_models.py

ENV PORT=8000
EXPOSE 8000
# No access log, because the privacy policy says IP addresses are not logged.
# Keep a single process: jobs and rate limits live in memory. Use WORKERS to scale up.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --no-access-log"]
