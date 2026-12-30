<div align="center">

<img src="frontend/public/icon.svg" width="72" alt="">

# Loupe

**Is it real, or made by AI?** Check a photo or video, or just ask your phone about what is on the screen.

[![Server](https://github.com/D-money113/loupe/actions/workflows/server.yml/badge.svg)](https://github.com/D-money113/loupe/actions/workflows/server.yml)
[![Android app](https://github.com/D-money113/loupe/actions/workflows/android.yml/badge.svg)](https://github.com/D-money113/loupe/actions/workflows/android.yml)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-0f4a33)](LICENSE)

[**Download for Android**](https://github.com/D-money113/loupe/releases/latest/download/loupe.apk) &nbsp;|&nbsp;
[**Set up on iPhone**](docs/iphone.md) &nbsp;|&nbsp;
[**Run your own server**](docs/server.md)

<img src="docs/images/screens.png" width="760" alt="The start page, an example result for an AI-generated image, and one for an authentic photo">

</div>

## What it does

- **Checks photos and videos** with two open detection models, file history (C2PA and AI labels), camera data and pixel analysis.
- **Explains itself.** You get a percentage, a confidence level, the reasons, and what to do next.
- **Works by voice on your phone.** Say "Is this real?" on Android, or "Hey Siri, reality check" on iPhone.
- **Stays private.** You run your own server. Files are deleted after each check, and there is no tracking.

## Get started

Loupe has two parts: a **server** that does the checking, and your **phone or browser**, which talks to it. There is no public
server, so set up your own first, or ask someone you trust for the address and key of theirs.

| Step | Guide | Time |
|---|---|---|
| 1. Run a server | [On your computer, Railway or Render](docs/server.md) | 10 to 20 minutes |
| 2. Use it on Android | [Install the app](docs/android.md) | 5 minutes |
| 2. Use it on iPhone or iPad | [Add the web app and the Siri shortcut](docs/iphone.md) | 5 minutes |

To try it on your own computer right away:

```bash
git clone https://github.com/D-money113/loupe.git && cd loupe
docker build -t loupe . && docker run --rm -p 8000:8000 loupe
```

Then open http://localhost:8000.

Want to charge for access? Loupe has optional [paid plans with shareable keys](docs/selling.md) built in, through Stripe.

## How accurate is it?

Tested on 600 pictures that were not used for tuning (300 AI pictures from 19 generators, 300 real photos):

| Truth | Called AI | Uncertain | Called likely authentic |
|---|---|---|---|
| AI pictures | 88% | 7% | **5%** |
| Real photos | **4%** | 9% | 87% |

**Expect worse in real life.** These AI pictures were clean originals. In an earlier test on a harder set, an earlier version caught only 63%
and called 27% "likely authentic". New generators, screenshots and compressed copies are harder still. Video and phone screens have not been
measured and are probably weaker. Never use a result as the only reason to accuse someone.
[How detection works, and its limits](docs/how-it-works.md)

## Take part

Ideas, bug reports and improvements are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) and the
[development guide](docs/development.md). Found a security problem? See [SECURITY.md](SECURITY.md).

## License and credit

Made by [D-money113](https://github.com/D-money113). Copyright © 2026 D-money113.

Loupe is free software under the [GNU AGPL-3.0](LICENSE). In short, you may use, change and share it, including commercially, if you
keep the credit described in [NOTICE](NOTICE) and publish the source code of your version under the same license, even if people only
use it over the internet. To use it in a closed product, open an issue to ask about a separate commercial license.

The detection models and libraries belong to their own authors: see [THIRD_PARTY.md](THIRD_PARTY.md).
