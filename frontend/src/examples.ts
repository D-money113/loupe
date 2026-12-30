import type { Result } from "./types";

// Made-up results that show what each outcome looks like. No file was analysed.
const media = { kind: "image" as const, format: "JPEG", duration: null, fps: null };
const rest = { frames: [], preview: null, models_status: "ready" as const, seconds: 0 };
const CF = { name: "Community Forensics ViT", url: "https://huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT" };
const DT = { name: "Detectra v3", url: "https://huggingface.co/Vontra/detectra-v1" };

export const examples: { name: string; result: Result }[] = [
  {
    name: "AI",
    result: {
      ...rest,
      verdict: "high_ai", label: "High confidence: AI-generated", confidence: "high", ai_probability: 96,
      explanation: "The detection models found strong traces of AI generation in this image, and nothing in the file contradicts them.",
      media: { ...media, name: "castle-at-dusk.png", format: "PNG", width: 1024, height: 1024 },
      models: [{ ...CF, ai_probability: 97 }, { ...DT, ai_probability: 98 }],
      signals: [
        { id: "size", group: "file", lean: "ai", strength: "weak", weight: 0.35, title: "Size matches common AI output (1024 × 1024)", detail: "Several image generators produce exactly this size. So do some design tools and website exports." },
        { id: "too_clean", group: "pixels", lean: "ai", strength: "weak", weight: 0.3, title: "Smooth areas are unusually clean", detail: "Camera sensors normally leave a little grain in smooth areas. Its absence can mean AI generation, but also strong noise reduction or editing." },
        { id: "no_metadata", group: "camera", lean: "neutral", strength: "none", weight: 0, title: "No camera data", detail: "This is normal for screenshots and anything sent through a messaging app or social site, so it does not count either way." },
      ],
    },
  },
  {
    name: "Authentic",
    result: {
      ...rest,
      verdict: "high_authentic", label: "High confidence: Authentic", confidence: "high", ai_probability: 4,
      explanation: "The detection models found no sign of AI generation, and the file carries data from the camera that took it.",
      media: { ...media, name: "IMG_2041.jpg", width: 4032, height: 3024 },
      models: [{ ...CF, ai_probability: 5 }, { ...DT, ai_probability: 11 }],
      signals: [
        { id: "camera_exif", group: "camera", lean: "authentic", strength: "moderate", weight: -0.9, title: "Has detailed camera data", detail: "The file records a phone camera with matching exposure settings. Camera data can be faked, so it counts as moderate evidence.", quote: "Phone Camera 12, 1/250 s, ISO 64" },
        { id: "grain", group: "pixels", lean: "authentic", strength: "weak", weight: -0.2, title: "Has natural-looking grain", detail: "Smooth areas contain fine noise like that from a camera sensor. Generators can imitate this, so it counts for little." },
      ],
    },
  },
  {
    name: "Uncertain",
    result: {
      ...rest,
      verdict: "uncertain", label: "Uncertain", confidence: "low", ai_probability: 47,
      explanation: "The two detection models disagree about this image, so treat the percentage as a rough middle point.",
      media: { ...media, name: "forwarded-photo.jpg", width: 1080, height: 1350 },
      models: [{ ...CF, ai_probability: 14 }, { ...DT, ai_probability: 89 }],
      signals: [
        { id: "compressed", group: "pixels", lean: "neutral", strength: "none", weight: 0, title: "Compression hides the fine grain", detail: "The image was compressed enough to erase the sensor noise that this check looks for." },
        { id: "no_metadata", group: "camera", lean: "neutral", strength: "none", weight: 0, title: "No camera data", detail: "This is normal for screenshots and anything sent through a messaging app or social site, so it does not count either way." },
      ],
    },
  },
];
