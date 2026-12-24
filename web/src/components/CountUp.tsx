"use client";

import { useEffect, useRef } from "react";
import { prefersCalm } from "@/lib/match";

/** Counts up to a number the first time it is seen. The real number is in the page from the start,
 *  so it is also right without JavaScript. */
export function CountUp({
  value,
  decimals = 0,
  prefix = "",
}: {
  value: number;
  decimals?: number;
  prefix?: string;
}) {
  const show = (n: number) =>
    prefix +
    n.toLocaleString("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  const box = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const element = box.current;
    if (!element || prefersCalm()) return;
    let frame = 0;
    const watcher = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      watcher.disconnect();
      const began = performance.now();
      const step = (now: number) => {
        const done = Math.min(1, (now - began) / 1400);
        element.textContent = show(value * (1 - (1 - done) ** 4));
        if (done < 1) frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    });
    watcher.observe(element);
    return () => {
      watcher.disconnect();
      cancelAnimationFrame(frame);
      element.textContent = show(value);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);

  return <span ref={box}>{show(value)}</span>;
}
