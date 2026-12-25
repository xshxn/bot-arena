"use client";

import { type Ref, useEffect, useImperativeHandle, useRef, useState } from "react";

type Options = Record<string, string | ((token: string) => void)>;
type Api = {
  render(box: HTMLElement, options: Options): string;
  reset(id: string): void;
  remove(id: string): void;
};
declare global {
  interface Window {
    turnstile?: Api;
  }
}

export type TurnstileHandle = { reset(): void };

const SCRIPT = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
let script: Promise<Api> | null = null;

function loadApi(): Promise<Api> {
  script ??= new Promise((resolve, reject) => {
    const tag = document.createElement("script");
    tag.src = SCRIPT;
    tag.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("no turnstile")));
    tag.onerror = () => {
      script = null;
      reject(new Error("no turnstile"));
    };
    document.head.append(tag);
  });
  return script;
}

/** Cloudflare's check that a visitor is a person. Most people never have to click anything. */
export function Turnstile({ sitekey, onToken, ref }: { sitekey: string; onToken: (token: string) => void; ref: Ref<TurnstileHandle> }) {
  const box = useRef<HTMLDivElement>(null);
  const widget = useRef<{ api: Api; id: string } | null>(null);
  const [blocked, setBlocked] = useState(false);
  const tell = useRef(onToken);
  tell.current = onToken;

  useImperativeHandle(ref, () => ({ reset: () => widget.current?.api.reset(widget.current.id) }), []);

  useEffect(() => {
    let gone = false;
    loadApi().then(
      (api) => {
        if (gone || !box.current) return;
        const id = api.render(box.current, {
          sitekey,
          action: "create-bot", // the server checks this
          theme: "dark",
          callback: (token) => tell.current(token),
          "expired-callback": () => tell.current(""),
          "error-callback": () => tell.current(""),
        });
        widget.current = { api, id };
      },
      () => !gone && setBlocked(true),
    );
    return () => {
      gone = true;
      widget.current?.api.remove(widget.current.id);
      widget.current = null;
    };
  }, [sitekey]);

  return (
    <>
      <div ref={box} className="person-check" />
      {blocked && <p className="builder-error">The check that you&apos;re a person was blocked. Allow challenges.cloudflare.com and reload.</p>}
    </>
  );
}
