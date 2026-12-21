import {
  type ClipboardEvent,
  type ReactNode,
  type TextareaHTMLAttributes,
  useLayoutEffect,
  useRef,
} from "react";
import { MathText } from "../MathText";
import { type MathTool, applyMathTool, convertPastedMaths } from "../mathPaste";

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
};

const TOOLS: { tool: MathTool; label: string; icon: ReactNode }[] = [
  { tool: "power", label: "Power, like x²", icon: <>x²</> },
  { tool: "root", label: "Square root", icon: <>√</> },
  {
    tool: "fraction",
    label: "Fraction",
    icon: (
      <span className="frac-icon" aria-hidden="true">
        <span>a</span>
        <span>b</span>
      </span>
    ),
  },
];

/**
 * The question box: keeps maths pasted from Word, Google Docs, web pages and PDFs as $...$
 * LaTeX, has power/root/fraction buttons, and shows a preview of how the tutor will see it.
 */
export function MathQuestionInput({ value, onChange, maxLength, ...rest }: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const pendingCursor = useRef<number | null>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    if (el && pendingCursor.current !== null) {
      el.setSelectionRange(pendingCursor.current, pendingCursor.current);
      pendingCursor.current = null;
    }
  }, [value]);

  /** Replaces the textarea's text, keeping the browser's undo where it can. */
  function replaceWith(next: string, cursor: number) {
    const el = ref.current;
    if (!el) return;
    if (maxLength !== undefined && next.length > maxLength) next = next.slice(0, maxLength);
    // Only the changed middle part is replaced, so undo steps back over just this edit.
    let p = 0;
    while (p < value.length && p < next.length && value[p] === next[p]) p++;
    let q = 0;
    while (
      q < value.length - p &&
      q < next.length - p &&
      value[value.length - 1 - q] === next[next.length - 1 - q]
    )
      q++;
    el.focus();
    el.setSelectionRange(p, value.length - q);
    const inserted =
      typeof document.execCommand === "function" &&
      document.execCommand("insertText", false, next.slice(p, next.length - q));
    const cursorAt = Math.min(cursor, next.length);
    if (inserted && el.value === next) {
      el.setSelectionRange(cursorAt, cursorAt);
    } else {
      pendingCursor.current = cursorAt;
      onChange(next);
    }
  }

  function onPaste(e: ClipboardEvent<HTMLTextAreaElement>) {
    const text = convertPastedMaths(
      e.clipboardData.getData("text/html"),
      e.clipboardData.getData("text/plain"),
    );
    if (text === null) return; // nothing to fix: let the browser paste as usual
    e.preventDefault();
    const el = e.currentTarget;
    const start = el.selectionStart;
    replaceWith(value.slice(0, start) + text + value.slice(el.selectionEnd), start + text.length);
  }

  function applyTool(tool: MathTool) {
    const el = ref.current;
    if (!el) return;
    const edit = applyMathTool(value, el.selectionStart, el.selectionEnd, tool);
    replaceWith(edit.value, edit.cursor);
  }

  const hasMaths = /\$|\\\(|\\\[/.test(value);

  return (
    <div className="math-input">
      <div className="math-tools" role="toolbar" aria-label="Maths symbols">
        {TOOLS.map(({ tool, label, icon }) => (
          <button
            key={tool}
            type="button"
            className="math-tool"
            aria-label={label}
            title={label}
            // Keeps the cursor and selection in the question box.
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => applyTool(tool)}
          >
            {icon}
          </button>
        ))}
      </div>
      <textarea
        {...rest}
        ref={ref}
        value={value}
        maxLength={maxLength}
        onChange={(e) => onChange(e.target.value)}
        onPaste={onPaste}
      />
      {hasMaths && (
        <div className="math-preview" aria-live="polite">
          <p className="small muted">How the tutor will see it:</p>
          <MathText text={value} />
        </div>
      )}
    </div>
  );
}
