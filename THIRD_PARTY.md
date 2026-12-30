# Third-party components

These keep their own licenses. Loupe itself is under the AGPL-3.0.

| Component | License | Notes |
|---|---|---|
| [Community Forensics ViT](https://huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT) | MIT | Downloaded at first start |
| [Detectra v3](https://huggingface.co/Vontra/detectra-v1) | MIT | Downloaded at first start |
| [YuNet](https://huggingface.co/opencv/face_detection_yunet) | MIT | Downloaded at first start |
| Fira Sans | SIL Open Font License 1.1 | Subset, bundled in `static/fonts`. Copyright Mozilla Foundation, Telefonica S.A. and others. https://openfontlicense.org |
| React | MIT | Bundled in `static/app.js` |

## Pictures used for measuring

No pictures are included in Loupe. The scoring curves were set, and the accuracy was measured, on these sets:

| Set | License | Used for |
|---|---|---|
| [Rapidata preference sets](https://huggingface.co/Rapidata) | CDLA-Permissive-2.0 | AI pictures |
| [DOCCI](https://huggingface.co/datasets/google/docci) by Onoe et al. | CC BY 4.0 | Real photos |
| [Open Images](https://storage.googleapis.com/openimages/web/index.html) validation, only photos listed as CC BY 2.0 | CC BY 2.0 | Real photos |

Before December 30, 2026, the curves followed pictures from OpenFake (CC BY-NC 4.0). Those values were replaced.

## Training data of the models

The model authors chose the MIT license for the models. The pictures behind them have their own terms: the
[Community Forensics dataset](https://huggingface.co/datasets/OwensLab/CommunityForensics) is listed as CC BY 4.0, but its page also
says "for research purposes only". Whether that reaches a finished model is an open legal question, so ask a lawyer before selling.

Check the licenses yourself before commercial use, including those of the Python packages in `requirements.txt`.
