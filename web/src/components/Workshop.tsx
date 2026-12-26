import { type Ref, useEffect, useState } from "react";

export type Step = { text: string; state: "running" | "good" | "bad" };

/** Shows a model at work: what is happening now, and what it writes. The text and the progress line
 *  change many times a second, so they are set directly instead of through React. */
export function Workshop({
  steps,
  busy,
  paper,
  progress,
  empty,
}: {
  steps: Step[];
  busy: boolean;
  paper: Ref<HTMLPreElement>;
  progress: Ref<HTMLOListElement>;
  empty: string;
}) {
  return (
    <div className="workshop" data-busy={busy}>
      <ol ref={progress} aria-live="polite">
        {steps.map((step, i) => (
          <li key={i} data-state={step.state}>
            {step.text}
            {step.state === "running" && <Clock />}
          </li>
        ))}
      </ol>
      <pre ref={paper} role="region" aria-label="What the model writes" tabIndex={0} />
      {steps.length === 0 && <p className="workshop-empty">{empty}</p>}
    </div>
  );
}

/** Seconds since this step began, because some models think for minutes. */
function Clock() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const start = Date.now();
    const timer = setInterval(() => setSeconds(Math.round((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, []);
  // Hidden from screen readers, which would read out every second.
  return (
    <span className="clock" aria-hidden="true">
      {seconds >= 3 && `${seconds} s`}
    </span>
  );
}

/** Put text on the paper and keep its end in view. Without any text yet, show the thoughts. */
export function show(paper: HTMLPreElement | null, text: string, thoughts = "") {
  if (!paper) return;
  paper.dataset.thinking = String(!text && thoughts !== "");
  paper.textContent = text || thoughts;
  paper.scrollTop = paper.scrollHeight;
}
