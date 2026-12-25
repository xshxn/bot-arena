import type { Ref } from "react";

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
          </li>
        ))}
      </ol>
      <pre ref={paper} role="region" aria-label="What the model writes" tabIndex={0} />
      {steps.length === 0 && <p className="workshop-empty">{empty}</p>}
    </div>
  );
}

/** Put text on the paper and keep its end in view. */
export function show(paper: HTMLPreElement | null, text: string) {
  if (!paper) return;
  paper.textContent = text;
  paper.scrollTop = paper.scrollHeight;
}
