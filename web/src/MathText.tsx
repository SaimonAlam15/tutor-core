import katex from "katex";
import "katex/dist/katex.min.css";
import { Fragment, type ReactNode } from "react";

// The tutor writes LaTeX: inline $...$ and display $$...$$ (prompts/tutor_policy_v0_1.md, rule 10).
// \(...\) and \[...\] are accepted too. Everything else is plain text, with **bold** supported.
const MATH = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|\$([^$\n]+?)\$/g;

function renderMath(tex: string, display: boolean, key: number): ReactNode {
  // throwOnError: false shows bad LaTeX in red instead of crashing; trust stays off (no \href etc.)
  const html = katex.renderToString(tex.trim(), { displayMode: display, throwOnError: false });
  return <span key={key} dangerouslySetInnerHTML={{ __html: html }} />;
}

function renderText(text: string, key: number): ReactNode {
  const parts = text.split(/\*\*(.+?)\*\*/g);
  return (
    <Fragment key={key}>
      {parts.map((part, i) => (i % 2 === 1 ? <strong key={i}>{part}</strong> : part))}
    </Fragment>
  );
}

export function MathText({ text, className }: { text: string; className?: string }) {
  const nodes: ReactNode[] = [];
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(MATH)) {
    if (m.index > last) nodes.push(renderText(text.slice(last, m.index), key++));
    const [, display, bracket, paren, inline] = m;
    nodes.push(renderMath(display ?? bracket ?? paren ?? inline, Boolean(display ?? bracket), key++));
    last = m.index + m[0].length;
  }
  if (last < text.length) nodes.push(renderText(text.slice(last), key++));
  return <div className={className ?? "math-text"}>{nodes}</div>;
}
