export type Line = { kind: "same" | "added" | "removed"; text: string; number: number };
export type Part = { lines: Line[]; hidden: boolean };

/** What changed between two texts, line by line: the fewest additions and removals that turn one
 *  into the other. `number` is the line's place in the new text, or in the old one if removed. */
export function diffLines(before: string, after: string): Line[] {
  const a = before.trimEnd().split("\n");
  const b = after.trimEnd().split("\n");
  // common[i][j]: how many lines a[i..] and b[j..] can share, in order
  const common = Array.from({ length: a.length + 1 }, () => new Uint16Array(b.length + 1));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      common[i][j] = a[i] === b[j] ? common[i + 1][j + 1] + 1 : Math.max(common[i + 1][j], common[i][j + 1]);
    }
  }
  const lines: Line[] = [];
  let i = 0;
  let j = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      lines.push({ kind: "same", text: b[j], number: j + 1 });
      i++;
      j++;
    } else if (i < a.length && (j === b.length || common[i + 1][j] >= common[i][j + 1])) {
      lines.push({ kind: "removed", text: a[i], number: i + 1 });
      i++;
    } else {
      lines.push({ kind: "added", text: b[j], number: j + 1 });
      j++;
    }
  }
  return lines;
}

/** Split into parts to show and parts to fold away: unchanged lines far from any change. */
export function fold(lines: Line[], context = 3): Part[] {
  const near = new Array<boolean>(lines.length).fill(false);
  lines.forEach((line, at) => {
    if (line.kind === "same") return;
    for (let i = Math.max(0, at - context); i <= Math.min(lines.length - 1, at + context); i++) near[i] = true;
  });
  const parts: Part[] = [];
  lines.forEach((line, at) => {
    const last = parts.at(-1);
    if (last && last.hidden === !near[at]) last.lines.push(line);
    else parts.push({ lines: [line], hidden: !near[at] });
  });
  // Folding away a line or two would save nothing.
  return parts.map((part) => (part.lines.length <= 2 ? { ...part, hidden: false } : part));
}

export type Token = { kind: "plain" | "word" | "text" | "comment"; text: string };

const PYTHON =
  /(#.*$)|("""|'''|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|\b(False|None|True|and|as|break|class|continue|def|elif|else|except|for|from|if|import|in|is|lambda|not|or|pass|raise|return|try|while|with|yield)\b/g;

/** Enough Python to color a line. It looks at one line at a time, so the inside of a longer
 *  description stays plain. */
export function tokens(line: string): Token[] {
  const found: Token[] = [];
  let done = 0;
  for (const match of line.matchAll(PYTHON)) {
    if (match.index > done) found.push({ kind: "plain", text: line.slice(done, match.index) });
    found.push({ kind: match[1] ? "comment" : match[2] ? "text" : "word", text: match[0] });
    done = match.index + match[0].length;
  }
  if (done < line.length) found.push({ kind: "plain", text: line.slice(done) });
  return found;
}
