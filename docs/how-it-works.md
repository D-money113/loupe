# How detection works

| Step | What it checks | Influence |
|---|---|---|
| File history | C2PA Content Credentials, IPTC/XMP "made by AI" labels, saved generation settings (Stable Diffusion, ComfyUI, Midjourney and others) | Decides the result when it says AI |
| Detection models | Two vision transformers trained to spot AI images. For video, they score 16 frames | Main evidence |
| Camera data | EXIF or phone recording data, signed camera credentials | Moderate, because it can be faked |
| Pixels | Sensor noise, 8-pixel frequency grid, generator-sized dimensions | Small, capped |
| Motion (video) | Movement that optical flow cannot explain, detail flicker, face landmark jitter | Small, capped |

Every check outputs log-odds, and [`fusion.py`](../backend/app/detectors/fusion.py) adds them up. Some rules are deliberate:

- **An alarm counts for a lot, silence for little**, because both models miss many AI pictures.
- **"High confidence: Authentic" needs camera evidence as well as calm models.** Finding no AI traces only earns "Likely authentic".
- If only the weaker model raises an alarm, the result is "Uncertain".
- Missing metadata never counts against a file. Messaging apps strip it from everything.
- Without the models, the app never gives a verdict.
- Scores stay between 3% and 97% unless the file itself declares AI use.

For a phone screen, the server first finds the photo or video among the text and buttons and crops to it. A screenshot has lost the
original metadata, so it never earns high confidence.

## Measured accuracy

600 pictures that were not used for tuning, December 30, 2026. The AI pictures come from Rapidata's preference sets, and the real photos
from DOCCI and Open Images ([licenses](../THIRD_PARTY.md)):

| Truth | Called AI | Uncertain | Called likely authentic |
|---|---|---|---|
| AI pictures | 265 (88.3%) | 21 (7%) | 14 (4.7%) |
| Real photos | 12 (4%) | 27 (9%) | 261 (87%) |

These AI pictures are clean originals from 19 generators, which is easier than what people meet online. An earlier test of version 1.0.0 on
400 pictures from another set, OpenFake, caught only 63% of AI pictures, called 27% "likely authentic", and wrongly flagged 1.5% of real
ones. The truth for your pictures may be anywhere between, or worse. Repeat the test with
`python scripts/evaluate.py --public test --count 300`. Measure it on your own pictures with `python scripts/evaluate.py folder/real folder/ai`.

## Limits

- **Detectors struggle with new generators.** An independent 2026 benchmark ([arXiv:2602.07814](https://arxiv.org/abs/2602.07814)) found
  that the best of 16 open methods averaged 75% accuracy.
- **The percentage is a rough estimate.** The model weights follow error rates measured on 600 other pictures. The smaller weights are hand-set.
- **Video is weaker than images**, and has not been measured. Both models were built for still images, and compression removes traces.
- **Sound is not checked**, and face swaps are only lightly covered. A real video with a cloned voice will look authentic.
- **Hidden watermarks such as Google's SynthID are not read.**
- **C2PA signers are not checked against a trust list**, so a camera claim is good evidence and not proof.
- Art, screenshots, small pictures and heavily edited photos give unreliable results.

## Privacy

Uploads and linked videos go to a temporary folder and are deleted when the check ends, including after errors. Phone screenshots
stay in memory and are never written to disk. Results from the website, with small previews, stay in memory for 15 minutes under a
random id. There is no tracking. On servers that sell keys, a small database holds each
customer's email address, plan, key fingerprints and monthly number of checks, never what was checked. An ended account is deleted
after 90 days. IP addresses stay in memory for up to a day and are not logged, if you start the server with `--no-access-log` as the
Docker image does. Otherwise there is no
database, and no third-party API. The server contacts Hugging Face to download the models, and any site
whose link someone pastes.
