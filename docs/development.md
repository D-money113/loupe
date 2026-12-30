# Development

```
backend/app/main.py          HTTP API
backend/app/pipeline.py      runs the checks in order
backend/app/screen.py        finds and checks the picture in a phone screenshot
backend/app/fetcher.py       safe link downloads
backend/app/access.py        who may run checks
backend/app/billing.py       paid plans and keys, through Stripe
backend/app/detectors/       models, metadata, signal, temporal, fusion
backend/static/              built web page (generated from frontend/, committed so users do not need Node)
frontend/src/                React + TypeScript source
frontend/src/tokens.css      colours, font, corners and shadows
android/                     Android app (Java, no libraries)
```

## Run and test

```bash
cd backend && pip install -r requirements-dev.txt && pytest       # no model download needed
cd frontend && npm install && npm run typecheck && npm run build  # commit backend/static afterwards
cd android && gradle testDebugUnitTest assembleDebug              # needs the Android SDK and Gradle 8.14
```

For live work on the page, run `npm run dev` in `frontend` next to `uvicorn app.main:app --reload` in `backend`.

## Add or tune a model

A model that takes a normalised image and returns one logit needs only a `ModelSpec` in
[`detectors/models.py`](../backend/app/detectors/models.py). Its `curve` turns the raw score into log-odds. Set it from measured
rates, using `python scripts/evaluate.py --public tune --count 300 --each` and `scripts/fit_curves.py`. Then report the result of
`--public test`, which uses other pictures.

## API

If the server has a key, add `-H "Authorization: Bearer YOUR-KEY"`.

```bash
curl -H "X-File-Name: photo.jpg" --data-binary @photo.jpg http://localhost:8000/api/analyze/file
curl -d '{"url":"https://example.com/clip.mp4"}' http://localhost:8000/api/analyze/link
curl http://localhost:8000/api/jobs/JOB_ID                                             # repeat until status is "done"
curl --data-binary @screenshot.png "http://localhost:8000/api/screen?format=text"      # answers in one step
```

## Run it for others

- Run **one** instance and one uvicorn worker. Jobs and rate limits live in memory. Raise `WORKERS` for more checks at once.
- Set `TRUSTED_PROXY_HOPS` to the number of proxies in front of the app, or all visitors share one rate limit.
- Links are a common way to attack servers, so private and internal addresses are refused, including after redirects.
- Downloading from video sites may be against their terms. Set `ENABLE_LINKS=false` to turn links off.
- If you changed the code, set `SOURCE_URL` to your own public copy. The license requires you to offer it.

## Publish a release

1. Add a section for the new version to `CHANGELOG.md`.
2. On GitHub, open **Actions > Release > Run workflow** and type the version, such as `1.0.1`. The workflow builds the APK and
   publishes it. Pushing a tag such as `v1.0.1` does the same.

Without a signing key, every release is signed with a throwaway key, and people must remove the old app before updating. To fix
that, create a key once, keep a backup, and add it to the repository's Actions secrets:

```bash
keytool -genkeypair -v -keystore loupe.keystore -alias loupe -keyalg RSA -keysize 4096 -validity 10000
base64 -w0 loupe.keystore      # the value for KEYSTORE_BASE64
```

Secrets: `KEYSTORE_BASE64`, `KEYSTORE_PASSWORD` and `KEY_ALIAS` (`loupe`). Never commit the key.
