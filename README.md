# Loupe

A web app that estimates whether an image or video is AI-generated. Upload a file or paste a video link, and it
returns a percentage, a confidence level, and the reasons behind them.

**Results are estimates.** Read [How far to trust it](#how-far-to-trust-it) before relying on one.

**On your phone:** ask "Is this real?" about whatever is on the screen. See [PHONE.md](PHONE.md).

## Run it

You need Python 3.10 or newer. The web page is already built, so Node is not required.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_models.py  # optional: otherwise it happens on first start
uvicorn app.main:app --port 8000
```

Open http://localhost:8000. If the page says the models are not loaded, `http://localhost:8000/api/health` shows why.

**YouTube links** also need a JavaScript runtime for yt-dlp. Install [Deno](https://deno.com) and make sure `deno` is on
your PATH. The Docker image includes it.

### Docker

```bash
docker build -t loupe .
docker run --rm -p 8000:8000 loupe
```

## Deploy it

Use a host that runs a container as one long-lived process, such as Render, Railway, Fly.io, a Hugging Face Docker Space
or your own server. Plan for about 2 GB of memory.

- Set `TRUSTED_PROXY_HOPS=1` if the host puts one proxy in front, which most do. Otherwise all visitors share one rate limit.
- Set `PUBLIC_URL` to your address, so the preview image appears when someone shares the link.
- The app listens on `PORT`. For a Hugging Face Space, set `app_port: 8000` in the Space's README.
- Set `REQUIRE_KEY=true` and an `ACCESS_KEY` so strangers cannot use your server and run up the bill. Opening
  `https://YOUR-SERVER/#key=YOUR-KEY` once saves the key in that browser.
- Run **one** instance and one uvicorn worker. Jobs and rate limits live in memory.
- Serverless platforms such as Vercel do not fit: they cap upload size and run time, and share no memory between requests.
- Your proxy may have its own upload limit (nginx: `client_max_body_size 200m`).

All settings are in `.env.example`.

## How detection works

| Step | What it checks | Influence |
|---|---|---|
| File history | C2PA Content Credentials, IPTC/XMP "made by AI" labels, saved generation settings (Stable Diffusion, ComfyUI, Midjourney and others) | Decides the result when it says AI |
| Detection models | Two vision transformers trained to spot AI images. For video, they score 16 frames and the median counts | Main evidence |
| Camera data | EXIF or phone recording data, signed camera credentials | Moderate, because it can be faked |
| Pixels | Sensor noise, 8-pixel frequency grid, generator-sized dimensions | Small, capped |
| Motion (video) | Movement that optical flow cannot explain, detail flicker, face landmark jitter | Small, capped |

Every check outputs log-odds, and `backend/app/detectors/fusion.py` adds them up. Some rules are deliberate:

- **"High confidence: Authentic" needs camera evidence as well as calm models.** Detectors miss new generators, so finding
  no AI traces only earns "Likely authentic".
- An alarm from either model counts for a lot, and silence for little, because both miss many AI pictures.
- If only the weaker model raises an alarm, the result is "Uncertain".
- Missing metadata never counts against a file. Messaging apps strip it from everything.
- Without the models, the app never gives a verdict on pixel checks alone.
- Scores stay between 3% and 97% unless the file itself declares AI use.

## How far to trust it

Measured on 400 pictures that were not used for tuning (200 AI from recent generators, 200 real; OpenFake test split, December 2026):

| Truth | Called AI | Uncertain | Called likely authentic |
|---|---|---|---|
| AI pictures | 126 (63%) | 20 (10%) | **54 (27%)** |
| Real pictures | 3 (1.5%) | 12 (6%) | 185 (92.5%) |

So an "AI" result is usually right, but "Likely authentic" misses about one AI picture in four. The real pictures came from two photo
collections, so expect more false alarms on edited, filtered or screenshotted photos. Video and phone screens were not measured.
Run `scripts/evaluate.py` on your own pictures to check.

- **Open detectors are imperfect.** An independent 2026 benchmark of 16 detection methods ([arXiv:2602.07814](https://arxiv.org/abs/2602.07814))
  found that the best one, Community-Forensics, averaged 75% accuracy across 12 datasets. This app uses a model from that family. Accuracy varies
  a lot by generator, so test it on the kind of media you care about.
- **The percentage is a rough estimate.** The model weights follow measured error rates on 400 pictures. The smaller weights in
  `signal.py`, `temporal.py` and `fusion.py` are hand-set starting points. Tune them on labelled examples of your own if accuracy matters.
- **The two models have the same architecture** and may share training data, so their agreement is worth less than two separate opinions.
- **Video is weaker than images.** Both models were built for still images, and compression removes traces. Links are worse
  than original files, because video sites re-encode everything and drop metadata.
- **Sound is not checked**, and face swaps are only lightly covered. A real video with a cloned voice will look authentic.
- **Hidden watermarks such as Google's SynthID are not read.**
- **C2PA signers are not checked against a trust list.** A camera claim is therefore treated as good evidence, not proof.
- Art, screenshots, small pictures and heavily edited photos give unreliable results.

## Links

YouTube, TikTok, Instagram, Facebook, X, Vimeo, Reddit and a few others go through yt-dlp. Any other link works if it is a
direct MP4, MOV or WEBM file, or a page that contains one.

Video sites change often and may block servers. YouTube refused downloads from the Railway server when tested in December 2026. If links stop working, run `pip install -U "yt-dlp[default]"` first.
Instagram and private posts usually need `COOKIES_FILE`. Downloading may be against a site's terms, so check them before
running a public service, or set `ENABLE_LINKS=false`.

Links are a common way to attack servers, so private and internal addresses are refused, including after redirects.

## Privacy

Uploads and downloads go to a temporary folder and are deleted when the check ends, including after errors. Results, with small
preview images, stay in memory for 15 minutes under a random id. There is no database, tracking or third-party API. The server
contacts Hugging Face to download the models, and any site whose link someone pastes.

## Change it

```
backend/app/main.py          HTTP API
backend/app/pipeline.py      runs the checks in order
backend/app/fetcher.py       safe link downloads
backend/app/detectors/       models, metadata, signal, temporal, fusion
backend/static/              built web page (generated)
backend/app/screen.py        finds and checks the picture in a phone screenshot
android/                     Android app (Java, no libraries)
frontend/src/                React + TypeScript source
frontend/src/tokens.css      colours, font, corners and shadows (put your design system here)
frontend/og.html             source of the link preview image, public/og.png
```

```bash
cd backend && pip install -r requirements-dev.txt && pytest   # tests, no model download needed
cd backend && python scripts/evaluate.py folder/real folder/ai   # accuracy on your own labelled pictures
cd frontend && npm install && npm run typecheck && npm run build
```

To add a model that takes a normalised image and returns one logit, add a `ModelSpec` in `detectors/models.py`.

### API

If the server has a key, add `-H "Authorization: Bearer YOUR-KEY"` to the first two calls and the last one.

```bash
curl --data-binary @photo.jpg "http://localhost:8000/api/analyze/file?name=photo.jpg"
curl -d '{"url":"https://example.com/clip.mp4"}' http://localhost:8000/api/analyze/link
curl http://localhost:8000/api/jobs/JOB_ID     # repeat until status is "done"
curl --data-binary @screenshot.png "http://localhost:8000/api/screen?format=text"   # answers in one step
```
