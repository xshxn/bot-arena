"use client";

import { useEffect, useMemo, useState } from "react";
import { diffLines, fold, type Line, type Part, tokens } from "@/lib/diff";

type Code = Record<string, string>;
const loaded = new Map<string, Promise<Code>>();

/** The code of all versions of a bot. Downloaded once, when somebody first looks at it. */
function loadCode(bot: string): Promise<Code> {
  let code = loaded.get(bot);
  if (!code) {
    code = fetch(`/data/code/${bot}.json`).then((answer) => {
      if (!answer.ok) throw new Error(`code of ${bot}: HTTP ${answer.status}`);
      return answer.json();
    });
    code.catch(() => loaded.delete(bot)); // so it can be tried again
    loaded.set(bot, code);
  }
  return code;
}

const SIGNS = { same: " ", added: "+", removed: "−" };

/** What a version changed in the code of its parent. A first version is shown whole. */
export function CodeChange({ bot, version, parent }: { bot: string; version: number; parent: number | null }) {
  const [code, setCode] = useState<Code | null>(null);
  const [failed, setFailed] = useState(false);
  const [opened, setOpened] = useState<ReadonlySet<number>>(new Set());

  useEffect(() => {
    let gone = false;
    loadCode(bot).then(
      (result) => !gone && setCode(result),
      () => !gone && setFailed(true),
    );
    return () => {
      gone = true;
    };
  }, [bot]);

  const parts = useMemo<Part[]>(() => {
    if (!code) return [];
    if (parent !== null) return fold(diffLines(code[parent], code[version]));
    const lines = code[version].trimEnd().split("\n");
    return [{ hidden: false, lines: lines.map((text, i) => ({ kind: "same", text, number: i + 1 })) }];
  }, [code, version, parent]);

  if (failed) return <p>The code couldn&apos;t be loaded. Reload the page to try again.</p>;
  if (!code) return <p className="thought-state">Loading the code</p>;
  const count = (kind: Line["kind"]) => parts.flatMap((part) => part.lines).filter((line) => line.kind === kind).length;
  const hidden = parts.some((part, i) => part.hidden && !opened.has(i));
  return (
    <>
      <div className="code-head">
        {parent === null ? (
          <p>{count("same")} lines</p>
        ) : (
          <p>
            <b className="added">{count("added")} added</b> <b className="removed">{count("removed")} removed</b> since
            version {parent}
          </p>
        )}
        {hidden && (
          <button type="button" onClick={() => setOpened(new Set(parts.keys()))}>
            Show the whole file
          </button>
        )}
      </div>
      <div className="code" role="region" aria-label={`Code of version ${version}`} tabIndex={0}>
        <div>
          {parts.map((part, i) =>
            part.hidden && !opened.has(i) ? (
              <button key={i} type="button" className="fold" onClick={() => setOpened(new Set(opened).add(i))}>
                {part.lines.length} unchanged lines
              </button>
            ) : (
              part.lines.map((line) => (
                <div key={`${line.kind}${line.number}`} className="line" data-kind={line.kind}>
                  <span className="number">{line.number}</span>
                  <span className="sign">{SIGNS[line.kind]}</span>
                  <code>
                    {tokens(line.text).map((token, at) =>
                      token.kind === "plain" ? token.text : (
                        <span key={at} data-token={token.kind}>
                          {token.text}
                        </span>
                      ),
                    )}
                  </code>
                </div>
              ))
            ),
          )}
        </div>
      </div>
    </>
  );
}
