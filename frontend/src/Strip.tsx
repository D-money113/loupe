import type { Verdict } from "./types";

export const tone = (v: Verdict) => (v.endsWith("_ai") ? "ai" : v.endsWith("_authentic") ? "authentic" : "neutral");

const STEPS = 25;

/**
 * The gauge. Darkrooms judge a print against a strip of graded colour patches;
 * this one runs from authentic (green) to AI-generated (magenta), and the patch
 * that matches the result stands out from the strip.
 */
export function Strip({ value, verdict }: { value: number; verdict: Verdict }) {
  const at = Math.min(STEPS - 1, Math.floor((value / 100) * STEPS));
  return (
    <div className="strip" role="img" aria-label={`${value}% likely AI-generated, on a scale from authentic to AI-generated`}>
      <div className="patches">
        {Array.from({ length: STEPS }, (_, i) => {
          const p = (i / (STEPS - 1)) * 2 - 1; // -1 authentic ... +1 AI
          const x = Math.abs(p);
          const t = (x * x * (3 - 2 * x)).toFixed(3); // eased, so there is no hard corner in the middle
          const end = p < 0 ? "authentic" : "ai";
          // Only lightness and colourfulness change. The hue of each side stays fixed.
          const shade = `oklch(calc(var(--mid-l) + (var(--${end}-l) - var(--mid-l)) * ${t}) max(0.018, var(--${end}-c) * ${t}) var(--${end}-h))`;
          return <span key={i} className={i === at ? `patch at ${tone(verdict)}` : "patch"} style={{ background: shade }} />;
        })}
      </div>
      <div className="ends"><span>Authentic</span><span>AI-generated</span></div>
    </div>
  );
}
