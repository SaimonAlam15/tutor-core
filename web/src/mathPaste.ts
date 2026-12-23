// Turns maths copied from Word, Google Docs, web pages and PDFs into the $...$ LaTeX that
// MathText already renders with KaTeX, so x², √25 and ½ keep their shape in the question box.
//
// Sources and what they put on the clipboard:
// - Word: text/html with each equation as OMML inside <!--[if gte msEquation 12]> comments,
//   and superscript formatting as <sup>/<sub>.
// - Google Docs: text/html with <span style="vertical-align:super">.
// - Web pages: MathML (<math>), often with a TeX annotation (KaTeX, MathJax, Wikipedia).
// - PDF: text/plain only. Unicode ², √, ½ survive; a superscript drawn as a small "2" does not,
//   so x² arrives as "x2" and there is nothing to recover. The symbol buttons cover that case.

// Maths pieces are built between these markers, then merged and turned into $...$ at the end.
const OPEN = "\u0001";
const CLOSE = "\u0002";
const frag = (tex: string) => OPEN + tex + CLOSE;

const SUP: Record<string, string> = {
  "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8",
  "⁹": "9", "⁺": "+", "⁻": "-", "⁼": "=", "⁽": "(", "⁾": ")", "ⁿ": "n", "ⁱ": "i", "ˣ": "x",
};
const SUB: Record<string, string> = {
  "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8",
  "₉": "9", "₊": "+", "₋": "-", "₌": "=", "₍": "(", "₎": ")", "ₐ": "a", "ₑ": "e", "ₒ": "o",
  "ₓ": "x", "ₙ": "n",
};
const VULGAR: Record<string, [string, string]> = {
  "½": ["1", "2"], "⅓": ["1", "3"], "⅔": ["2", "3"], "¼": ["1", "4"], "¾": ["3", "4"],
  "⅕": ["1", "5"], "⅖": ["2", "5"], "⅗": ["3", "5"], "⅘": ["4", "5"], "⅙": ["1", "6"],
  "⅚": ["5", "6"], "⅐": ["1", "7"], "⅛": ["1", "8"], "⅜": ["3", "8"], "⅝": ["5", "8"],
  "⅞": ["7", "8"], "⅑": ["1", "9"], "⅒": ["1", "10"],
};
// Symbols written as LaTeX commands inside maths. Outside maths they stay as plain Unicode,
// which reads fine and which the tutor understands.
const MATH_SYMBOL: Record<string, string> = {
  "×": "\\times ", "÷": "\\div ", "±": "\\pm ", "∓": "\\mp ", "−": "-", "–": "-", "≤": "\\le ",
  "≥": "\\ge ", "≠": "\\ne ", "≈": "\\approx ", "∞": "\\infty ", "π": "\\pi ", "θ": "\\theta ",
  "α": "\\alpha ", "β": "\\beta ", "γ": "\\gamma ", "δ": "\\delta ", "Δ": "\\Delta ",
  "λ": "\\lambda ", "μ": "\\mu ", "σ": "\\sigma ", "Σ": "\\Sigma ", "φ": "\\phi ",
  "ω": "\\omega ", "°": "^{\\circ}", "·": "\\cdot ", "⋅": "\\cdot ", "∠": "\\angle ",
  "△": "\\triangle ", "∈": "\\in ", "∴": "\\therefore ", "→": "\\to ", "⇒": "\\Rightarrow ",
  "√": "\\sqrt{}", "∑": "\\sum ", "∏": "\\prod ", "∫": "\\int ", "′": "'", "%": "\\%",
  "#": "\\#", "&": "\\&", "$": "\\$", "{": "\\{", "}": "\\}", "_": "\\_", "^": "\\hat{}",
  "\\": "\\backslash ", "\u00a0": " ", "∪": "\\cup ", "∩": "\\cap ", "∅": "\\emptyset ",
  "ξ": "\\xi ", "∉": "\\notin ", "⊂": "\\subset ",
};
const FUNCTIONS = new Set([
  "sin", "cos", "tan", "cot", "sec", "csc", "log", "ln", "exp", "lim", "max", "min",
]);
const NARY: Record<string, string> = { "∑": "\\sum", "∏": "\\prod", "∫": "\\int", "∮": "\\oint" };

const SUP_RUN = new RegExp(`[${Object.keys(SUP).join("")}]+`, "g");
const SUB_RUN = new RegExp(`[${Object.keys(SUB).join("")}]+`, "g");
const VULGAR_CHAR = new RegExp(`[${Object.keys(VULGAR).join("")}]`, "g");

/** Escapes text for use inside LaTeX maths and swaps maths symbols for their commands. */
function mathText(text: string): string {
  let out = "";
  for (const ch of text.normalize("NFKC")) out += MATH_SYMBOL[ch] ?? ch;
  return out;
}

function mapRun(run: string, table: Record<string, string>): string {
  return Array.from(run, (ch) => table[ch] ?? ch).join("");
}

/** Runs fn on the parts of s that are outside maths pieces. */
function outside(s: string, fn: (text: string) => string): string {
  return s
    .split(new RegExp(`(${OPEN}[^${CLOSE}]*${CLOSE})`))
    .map((part, i) => (i % 2 === 1 ? part : fn(part)))
    .join("");
}

/** Plain text (PDFs, or anything without useful HTML): Unicode maths characters to LaTeX. */
function convertPlain(text: string): string {
  let s = text
    .replace(/\r\n?/g, "\n")
    // PDFs (e.g. Pearson textbooks) scatter zero-width spaces around maths, and draw some
    // symbols with private-use glyphs that would only show as empty boxes.
    .replace(/[\u200b-\u200d\u2060\ufeff\u00ad\ue000-\uf8ff]/g, "")
    // Lines of underscores are the bar over a root or a fraction line, drawn as text.
    .replace(/√\s*_{2,}/g, "√")
    .replace(/^[ \t]*_{2,}[ \t]*$\n?/gm, "");
  // 3⁄4 with the fraction slash, then ½ and friends.
  s = s.replace(/(\d+)\u2044(\d+)/g, (_, a, b) => frag(`\\frac{${a}}{${b}}`));
  s = s.replace(VULGAR_CHAR, (ch) => frag(`\\frac{${VULGAR[ch][0]}}{${VULGAR[ch][1]}}`));
  s = s.replace(SUP_RUN, (run) => frag(`^{${mathText(mapRun(run, SUP))}}`));
  s = s.replace(SUB_RUN, (run) => frag(`_{${mathText(mapRun(run, SUB))}}`));
  // √25, √x, √(x + 1), ∛8, ∜16.
  s = s.replace(/([√∛∜])\s*(\([^()]*\)|[\p{L}\p{N}.]+)/gu, (_, root: string, arg: string) => {
    const inner = arg.startsWith("(") ? arg.slice(1, -1) : arg;
    const index = root === "∛" ? "[3]" : root === "∜" ? "[4]" : "";
    return frag(`\\sqrt${index}{${mathText(inner.trim())}}`);
  });
  // Math italic letters from PDFs (𝑥 → x), ligatures, full-width digits; the − minus sign.
  s = outside(s, (part) => part.normalize("NFKC").replace(/\u2212/g, "-"));
  // Linear forms that Word and calculators use: x^2, x^(n+1), x^{n+1}. Skipped when the text
  // already has $ or a backslash, since it may be LaTeX already.
  if (/[$\\]/.test(text)) return s;
  s = outside(s, (part) =>
    part.replace(/\^(\d+|[A-Za-z]|\([^()]*\)|\{[^{}]*\})/g, (_, exp: string) => {
      const inner = /^[({]/.test(exp) ? exp.slice(1, -1) : exp;
      return frag(`^{${mathText(inner)}}`);
    }),
  );
  return s;
}

/** Index where the base of a superscript starts: a word/number, or a bracketed group. */
function baseStart(s: string): number {
  let i = s.length;
  if (s.endsWith(")")) {
    let depth = 0;
    for (i = s.length - 1; i >= 0; i--) {
      if (s[i] === ")") depth++;
      else if (s[i] === "(" && --depth === 0) break;
    }
    return i < 0 ? s.length : i;
  }
  while (i > 0 && /[\p{L}\p{N}.]/u.test(s[i - 1])) i--;
  // A full stop or decimal point at the start belongs to the sentence, not the number.
  while (i < s.length && s[i] === ".") i++;
  return i;
}

/** Merges neighbouring maths pieces, pulls the base of x² into its piece, and adds the $. */
function finish(s: string): string {
  let out = "";
  let lastPieceEnd = -1;
  for (const [i, part] of s.split(new RegExp(`${OPEN}([^${CLOSE}]*)${CLOSE}`)).entries()) {
    if (i % 2 === 0) {
      out += part;
      continue;
    }
    let tex = part;
    if (lastPieceEnd === out.length) {
      // Joins the piece just before: x^{2} then _{1}, or \sqrt{x} then ^{2}.
      out = out.slice(0, -1);
    } else if (/^[\^_]/.test(tex)) {
      const start = baseStart(out);
      const base = out.slice(start);
      tex = (base ? mathText(base) : "{}") + tex;
      out = out.slice(0, start) + "$";
    } else {
      out += "$";
    }
    out += tex + "$";
    lastPieceEnd = out.length;
  }
  return out;
}

// ---------- OMML (Word equations) ----------

const childEls = (el: Element) => Array.from(el.children);
const omName = (el: Element) => el.localName.replace(/^m:/, "");
const omChild = (el: Element, name: string) => childEls(el).find((c) => omName(c) === name);
const omVal = (el: Element | undefined, name: string): string | null => {
  const prop = el && childEls(el).find((c) => omName(c) === name);
  return prop ? (prop.getAttribute("m:val") ?? "") : null;
};

function omml(el: Element | undefined): string {
  if (!el) return "";
  const name = omName(el);
  const kids = () => childEls(el).filter((c) => !omName(c).endsWith("pr")).map(omml).join("");
  const part = (n: string) => omml(omChild(el, n));
  switch (name) {
    case "r":
      return childEls(el)
        .filter((c) => c.localName === "m:t" || c.localName === "w:t")
        .map((t) => {
          const text = t.textContent ?? "";
          return FUNCTIONS.has(text) ? `\\${text} ` : mathText(text);
        })
        .join("");
    case "f":
      return `\\frac{${part("num")}}{${part("den")}}`;
    case "ssup":
      return `{${part("e")}}^{${part("sup")}}`;
    case "ssub":
      return `{${part("e")}}_{${part("sub")}}`;
    case "ssubsup":
      return `{${part("e")}}_{${part("sub")}}^{${part("sup")}}`;
    case "rad": {
      const deg = part("deg");
      return deg ? `\\sqrt[${deg}]{${part("e")}}` : `\\sqrt{${part("e")}}`;
    }
    case "d": {
      const pr = omChild(el, "dpr");
      const beg = omVal(pr, "begchr") ?? "(";
      const end = omVal(pr, "endchr") ?? ")";
      const sep = omVal(pr, "sepchr") ?? ",";
      const delim = (c: string) =>
        c === "" ? "." : c === "{" ? "\\{" : c === "}" ? "\\}" : c === "|" ? "|" : c;
      const items = childEls(el).filter((c) => omName(c) === "e").map(omml);
      return `\\left${delim(beg)}${items.join(sep)}\\right${delim(end)}`;
    }
    case "nary": {
      const chr = omVal(omChild(el, "narypr"), "chr") ?? "∫";
      const sub = part("sub");
      const sup = part("sup");
      return `${NARY[chr] ?? mathText(chr)}${sub ? `_{${sub}}` : ""}${sup ? `^{${sup}}` : ""} ${part("e")}`;
    }
    case "func":
      return `${part("fname")}${part("e")}`;
    case "bar":
      return `\\overline{${part("e")}}`;
    case "acc":
      return `\\hat{${part("e")}}`;
    default:
      return name.endsWith("pr") ? "" : kids();
  }
}

function ommlToLatex(source: string): string {
  // The HTML parser ignores "/>" on unknown tags, which would swallow the following siblings.
  const xml = source.replace(/<([\w:]+)([^<>]*?)\/>/g, "<$1$2></$1>");
  const doc = new DOMParser().parseFromString(`<body>${xml}</body>`, "text/html");
  const maths = Array.from(doc.body.getElementsByTagName("*")).filter(
    (el) => el.localName === "m:omath",
  );
  return maths.map((m) => omml(m)).join(" \\quad ");
}

// ---------- MathML (web pages, KaTeX, MathJax) ----------

function texAnnotation(el: Element): string | null {
  const note = Array.from(el.getElementsByTagName("annotation")).find(
    (a) => a.getAttribute("encoding") === "application/x-tex",
  );
  const tex = note?.textContent?.trim();
  return tex ? tex.replace(/^\\displaystyle\s*/, "").replace(/^\{\\displaystyle (.*)\}$/s, "$1") : null;
}

function mathml(el: Element | undefined): string {
  if (!el) return "";
  const kids = childEls(el);
  const all = () => kids.map(mathml).join("");
  const text = el.textContent?.trim() ?? "";
  switch (el.localName) {
    case "mi":
      if (text.length > 1) return FUNCTIONS.has(text) ? `\\${text} ` : `\\mathrm{${mathText(text)}}`;
      return mathText(text);
    case "mn":
    case "mo":
      return mathText(text);
    case "mtext":
    case "ms":
      return text ? `\\text{${mathText(text)}}` : " ";
    case "mspace":
      return " ";
    case "msup":
      return `{${mathml(kids[0])}}^{${mathml(kids[1])}}`;
    case "msub":
      return `{${mathml(kids[0])}}_{${mathml(kids[1])}}`;
    case "msubsup":
      return `{${mathml(kids[0])}}_{${mathml(kids[1])}}^{${mathml(kids[2])}}`;
    case "munder":
      return `{${mathml(kids[0])}}_{${mathml(kids[1])}}`;
    case "mover":
      return `{${mathml(kids[0])}}^{${mathml(kids[1])}}`;
    case "munderover":
      return `{${mathml(kids[0])}}_{${mathml(kids[1])}}^{${mathml(kids[2])}}`;
    case "mfrac":
      return `\\frac{${mathml(kids[0])}}{${mathml(kids[1])}}`;
    case "msqrt":
      return `\\sqrt{${all()}}`;
    case "mroot":
      return `\\sqrt[${mathml(kids[1])}]{${mathml(kids[0])}}`;
    case "mfenced": {
      const open = el.getAttribute("open") ?? "(";
      const close = el.getAttribute("close") ?? ")";
      const sep = el.getAttribute("separators") ?? ",";
      return `\\left${open || "."}${kids.map(mathml).join(sep)}\\right${close || "."}`;
    }
    case "mtable":
      return `\\begin{matrix}${kids.map(mathml).join(" \\\\ ")}\\end{matrix}`;
    case "mtr":
      return kids.map(mathml).join(" & ");
    case "semantics":
      return mathml(kids[0]);
    case "annotation":
    case "annotation-xml":
    case "mphantom":
      return "";
    default:
      return all();
  }
}

const mathElementToLatex = (el: Element) => texAnnotation(el) ?? mathml(el);

// ---------- HTML walk ----------

const BLOCK = new Set([
  "p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "section",
  "article", "blockquote", "pre",
]);
const SKIP = new Set(["script", "style", "head", "title", "meta", "link", "img", "svg", "button"]);

/** Collapses an element's text for use inside a superscript or subscript. */
function flatText(el: Element): string {
  return (el.textContent ?? "").replace(/\s+/g, " ").trim();
}

function convertHtml(html: string): string {
  const doc = new DOMParser().parseFromString(html, "text/html");
  let out = "";
  let skipping = false; // inside Word's <![if !msEquation]> image fallback

  const walk = (node: Node) => {
    if (node.nodeType === Node.COMMENT_NODE) {
      const data = (node as Comment).data;
      if (/^\[if gte msEquation/.test(data)) out += frag(ommlToLatex(data));
      else if (/^\[if !msEquation\]/.test(data)) skipping = true;
      else if (/^\[endif\]/.test(data)) skipping = false;
      return;
    }
    if (skipping) return;
    if (node.nodeType === Node.TEXT_NODE) {
      out += (node.textContent ?? "").replace(/[\s\u00a0]+/g, " ");
      return;
    }
    if (node.nodeType !== Node.ELEMENT_NODE) return;
    const el = node as Element;
    const tag = el.localName;
    if (SKIP.has(tag) || el.getAttribute("aria-hidden") === "true") return;
    const style = (el.getAttribute("style") ?? "").replace(/\s/g, "").toLowerCase();
    if (tag === "math") {
      out += frag(mathElementToLatex(el));
    } else if (el.classList.contains("katex") || tag === "mjx-container") {
      const math = el.getElementsByTagName("math")[0];
      out += math ? frag(mathElementToLatex(math)) : flatText(el);
    } else if (tag === "sup" || style.includes("vertical-align:super")) {
      out += frag(`^{${mathText(flatText(el))}}`);
    } else if (tag === "sub" || style.includes("vertical-align:sub")) {
      out += frag(`_{${mathText(flatText(el))}}`);
    } else if (tag === "br") {
      out += "\n";
    } else {
      const block = BLOCK.has(tag);
      if (block) out += "\n";
      el.childNodes.forEach(walk);
      if (block) out += "\n";
      else if (tag === "td" || tag === "th") out += " ";
    }
  };

  doc.body.childNodes.forEach(walk);
  // Unicode ², √ and ½ can still be in the text around the markup.
  return outside(out, convertPlain)
    .split("\n")
    .map((line) => line.trim())
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** True when the HTML holds something only the HTML can tell us (it is not just styled text). */
function hasMathMarkup(html: string): boolean {
  return /<(sup|sub|math|mjx-container)\b|msEquation|vertical-align:\s*(super|sub)|class="[^"]*\bkatex\b/i.test(
    html,
  );
}

/**
 * Converts clipboard contents into question text with $...$ maths.
 * Returns null when the plain text needs no change, so the browser's own paste (and undo) runs.
 */
export function convertPastedMaths(html: string, plain: string): string | null {
  let result: string;
  if (html && hasMathMarkup(html)) result = finish(convertHtml(html));
  else if (plain) result = finish(convertPlain(plain));
  else return null;
  return result === plain ? null : result;
}

// ---------- Symbol buttons ----------

export type MathTool =
  | "power"
  | "subscript"
  | "root"
  | "cuberoot"
  | "nthroot"
  | "fraction"
  | "abs";

export interface Edit {
  value: string;
  cursor: number;
}

/** True when position is inside $...$ maths (an odd number of unescaped $ before it). */
export function insideMath(value: string, position: number): boolean {
  const dollars = value.slice(0, position).match(/(?<!\\)\$/g);
  return (dollars?.length ?? 0) % 2 === 1;
}

// For each tool: whether it takes the word before the cursor as its base, and the LaTeX before
// and after the cursor, given that base (the selection, the word before the cursor, or "").
const TOOLS: Record<MathTool, { takesBase: boolean; build: (base: string) => [string, string] }> = {
  power: { takesBase: true, build: (b) => [`${b || "{}"}^{`, "}"] },
  subscript: { takesBase: true, build: (b) => [`${b || "{}"}_{`, "}"] },
  fraction: { takesBase: true, build: (b) => (b ? [`\\frac{${b}}{`, "}"] : ["\\frac{", "}{}"]) },
  root: { takesBase: false, build: (b) => (b ? [`\\sqrt{${b}}`, ""] : ["\\sqrt{", "}"]) },
  cuberoot: { takesBase: false, build: (b) => (b ? [`\\sqrt[3]{${b}}`, ""] : ["\\sqrt[3]{", "}"]) },
  nthroot: { takesBase: false, build: (b) => ["\\sqrt[", `]{${b}}`] },
  abs: { takesBase: false, build: (b) => (b ? [`|${b}|`, ""] : ["|", "|"]) },
};

/**
 * Applies a symbol button at the selection. The cursor lands where the student types next:
 * the power for x², inside the root, or the denominator of a fraction.
 */
export function applyMathTool(value: string, start: number, end: number, tool: MathTool): Edit {
  const inMath = insideMath(value, start);
  let before = value.slice(0, start);
  const after = value.slice(end);
  let base = value.slice(start, end);
  if (!base && TOOLS[tool].takesBase) {
    const from = inMath ? start : baseStart(before);
    base = before.slice(from);
    before = before.slice(0, from);
  }
  const [open, close] = TOOLS[tool].build(base && !inMath ? mathText(base) : base);
  const dollar = inMath ? "" : "$";
  const head = dollar + open;
  return { value: before + head + close + dollar + after, cursor: before.length + head.length };
}

/** Inserts a symbol such as ≤ or π: as the character in text, or its LaTeX inside maths. */
export function insertSymbol(value: string, start: number, end: number, symbol: string): Edit {
  const text = insideMath(value, start) ? (MATH_SYMBOL[symbol] ?? symbol) : symbol;
  return { value: value.slice(0, start) + text + value.slice(end), cursor: start + text.length };
}
