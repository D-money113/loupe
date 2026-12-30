export type Verdict = "high_ai" | "likely_ai" | "uncertain" | "likely_authentic" | "high_authentic";

export interface Signal {
  id: string;
  group: string;
  title: string;
  detail: string;
  lean: "ai" | "authentic" | "neutral";
  strength: "strong" | "moderate" | "weak" | "none";
  weight: number;
  quote?: string; // words copied from the file
}

export interface Frame {
  time: number;
  thumb: string;
  ai_probability: number | null;
}

export interface Result {
  verdict: Verdict;
  label: string;
  confidence: "high" | "medium" | "low";
  ai_probability: number; // 0 to 100
  explanation: string;
  media: {
    kind: "image" | "video";
    name: string;
    format: string;
    width: number;
    height: number;
    duration: number | null;
    fps: number | null;
    source_url?: string;
  };
  signals: Signal[];
  models: { name: string; url: string; ai_probability: number }[];
  frames: Frame[];
  preview: string | null;
  models_status: "ready" | "partial" | "unavailable" | "loading";
  seconds: number;
}

export interface Job {
  id: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  stage: string;
  progress: number;
  result: Result | null;
  error: Problem | null;
}

export interface Problem {
  code: string;
  message: string;
  hint: string;
}

export interface Config {
  max_image_mb: number;
  max_video_mb: number;
  max_link_minutes: number;
  links: boolean;
  needs_key: boolean;
  heic: boolean;
  result_minutes: number;
  models: string;
}
