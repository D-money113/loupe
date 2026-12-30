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

export interface Plan {
  id: string;
  name: string;
  monthly: number; // cents
  yearly: number;
  keys: number;
  checks: number;
  blurb: string;
}

export interface Customer {
  id: string;
  email: string;
  plan: string;
  active: boolean;
  status: string;
  used: number;
  created: number;
  main_key: string;
}

export interface Account {
  owner?: boolean;
  customers?: Customer[];
  missing?: string[]; // settings the owner still has to fill in
  plan?: string;
  active?: boolean;
  used?: number;
  checks?: number;
  main?: boolean;
  gift?: boolean;
  keys?: string[];
  ending?: boolean;
  period_end?: number;
  email?: string;
}

export interface Config {
  plans: Plan[];
  free_checks: number;
  support: string;
  policies: string[];
  refund_days: number;
  sites: boolean;
  max_image_mb: number;
  max_video_mb: number;
  max_link_minutes: number;
  links: boolean;
  needs_key: boolean;
  source: string;
  heic: boolean;
  result_minutes: number;
  models: string;
}
