import {
  type ClipboardEvent,
  type ReactNode,
  type TextareaHTMLAttributes,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { MathText } from "../MathText";
import { type MathTool, applyMathTool, convertPastedMaths, insertSymbol } from "../mathPaste";

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
};

const FRACTION_ICON = (
  <span className="frac-icon" aria-hidden="true">
    <span>a</span>
    <span>b</span>
  </span>
);

// The hardest things to type, always shown.
const MAIN_TOOLS: { tool: MathTool; label: string; icon: ReactNode }[] = [
  { tool: "power", label: "Power, like x²", icon: <>x²</> },
  { tool: "root", label: "Square root", icon: <>√</> },
  { tool: "fraction", label: "Fraction", icon: FRACTION_ICON },
];

// Behind "More": a tool inserts maths with the cursor inside it, a symbol inserts itself.
type Key = { label: string; icon: string } & ({ tool: MathTool } | { symbol: string });
const MORE: { group: string; keys: Key[] }[] = [
  {
    group: "Operations",
    keys: [
      { symbol: "×", label: "Times", icon: "×" },
      { symbol: "÷", label: "Divide", icon: "÷" },
      { symbol: "±", label: "Plus or minus", icon: "±" },
    ],
  },
  {
    group: "Compare",
    keys: [
      { symbol: "≤", label: "Less than or equal to", icon: "≤" },
      { symbol: "≥", label: "Greater than or equal to", icon: "≥" },
      { symbol: "≠", label: "Not equal to", icon: "≠" },
      { symbol: "≈", label: "Approximately equal to", icon: "≈" },
    ],
  },
  {
    group: "Geometry",
    keys: [
      { symbol: "π", label: "Pi", icon: "π" },
      { symbol: "θ", label: "Theta", icon: "θ" },
      { symbol: "°", label: "Degrees", icon: "°" },
      { symbol: "∠", label: "Angle", icon: "∠" },
      { symbol: "△", label: "Triangle", icon: "△" },
    ],
  },
  {
    group: "Structure",
    keys: [
      { tool: "subscript", label: "Subscript, like x₁", icon: "x₁" },
      { tool: "cuberoot", label: "Cube root", icon: "∛" },
      { tool: "nthroot", label: "nth root", icon: "ⁿ√" },
      { tool: "abs", label: "Absolute value", icon: "|x|" },
    ],
  },
  {
    group: "Sets",
    keys: [
      { symbol: "∪", label: "Union", icon: "∪" },
      { symbol: "∩", label: "Intersection", icon: "∩" },
      { symbol: "∈", label: "Is an element of", icon: "∈" },
      { symbol: "∅", label: "Empty set", icon: "∅" },
      { symbol: "ξ", label: "Universal set", icon: "ξ" },
    ],
  },
];

// Keeps the cursor and selection in the question box when a key is pressed.
const keepFocus = (e: { preventDefault: () => void }) => e.preventDefault();

/**
 * The question box: keeps maths pasted from Word, Google Docs, web pages and PDFs as $...$
 * LaTeX, has power/root/fraction buttons, and shows a preview of how the tutor will see it.
 */
export function MathQuestionInput({ value, onChange, maxLength, ...rest }: Props) {
  const ref = useRef<HTMLTextAreaElement>(null);
  const pendingCursor = useRef<number | null>(null);
  const [showMore, setShowMore] = useState(false);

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

  function press(key: { tool: MathTool } | { symbol: string }) {
    const el = ref.current;
    if (!el) return;
    const { selectionStart: start, selectionEnd: end } = el;
    const edit =
      "tool" in key
        ? applyMathTool(value, start, end, key.tool)
        : insertSymbol(value, start, end, key.symbol);
    replaceWith(edit.value, edit.cursor);
  }

  const hasMaths = /\$|\\\(|\\\[/.test(value);

  return (
    <div className="math-input">
      <div className="math-tools" role="toolbar" aria-label="Maths symbols">
        {MAIN_TOOLS.map(({ tool, label, icon }) => (
          <button
            key={tool}
            type="button"
            className="math-tool"
            aria-label={label}
            title={label}
            onMouseDown={keepFocus}
            onClick={() => press({ tool })}
          >
            {icon}
          </button>
        ))}
        <button
          type="button"
          className="math-tool more"
          aria-expanded={showMore}
          aria-controls="math-more"
          onMouseDown={keepFocus}
          onClick={() => setShowMore((v) => !v)}
        >
          {showMore ? "Less" : "More"}
        </button>
      </div>
      {showMore && (
        <div id="math-more" className="math-more">
          {MORE.map(({ group, keys }) => (
            <div key={group} className="math-group" role="group" aria-label={group}>
              <span className="small muted">{group}</span>
              <div className="math-tools">
                {keys.map((key) => (
                  <button
                    key={key.label}
                    type="button"
                    className="math-tool"
                    aria-label={key.label}
                    title={key.label}
                    onMouseDown={keepFocus}
                    onClick={() => press(key)}
                  >
                    {key.icon}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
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
