import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { MathQuestionInput } from "../components/MathQuestionInput";
import { applyMathTool, convertPastedMaths, insertSymbol, insideMath } from "../mathPaste";

afterEach(cleanup);

const plain = (text: string) => convertPastedMaths("", text);

describe("plain text (PDFs)", () => {
  it("turns Unicode powers, roots and fractions into LaTeX", () => {
    expect(plain("Find x² + 3x³ when x = 2")).toBe("Find $x^{2}$ + $3x^{3}$ when x = 2");
    expect(plain("Work out √25 and √(x + 1)")).toBe("Work out $\\sqrt{25}$ and $\\sqrt{x + 1}$");
    expect(plain("∛8 = 2")).toBe("$\\sqrt[3]{8}$ = 2");
    expect(plain("Add ½ and ¾")).toBe("Add $\\frac{1}{2}$ and $\\frac{3}{4}$");
    expect(plain("Simplify 3⁄4")).toBe("Simplify $\\frac{3}{4}$");
  });

  it("pulls a bracketed base into the power", () => {
    expect(plain("Expand (x + 1)²")).toBe("Expand $(x + 1)^{2}$");
    expect(plain("2⁻³")).toBe("$2^{-3}$");
    expect(plain("aₙ₊₁ = 2aₙ")).toBe("$a_{n+1}$ = $2a_{n}$");
  });

  it("reads Word's linear form and PDF maths letters", () => {
    expect(plain("Solve x^2 = 16")).toBe("Solve $x^{2}$ = 16");
    expect(plain("2^(n+1)")).toBe("$2^{n+1}$");
    expect(plain("Solve 𝑥 − 4 = 2")).toBe("Solve x - 4 = 2");
  });

  it("cleans up text copied from a Pearson Edexcel textbook PDF", () => {
    // Real copy from Pure Mathematics Year 1, chapter 1: zero-width spaces around the maths
    // and a bar over the root drawn with underscores. The powers (5x2 = 5x²) are lost in the PDF.
    expect(plain("Examples of surds are \u200b√\u200b 2 \u200b, √\u200b 19 \u200band 5\u200b√\u200b 2 \u200b.")).toBe(
      "Examples of surds are $\\sqrt{2}$ , $\\sqrt{19}$ and 5$\\sqrt{2}$ .",
    );
    expect(plain("\u200b√___ \u200bx\u200b = \u200b4")).toBe("$\\sqrt{x}$ = 4");
    expect(plain("a 92= √ 9 = 3\n__\n_1")).toBe("a 92= $\\sqrt{9}$ = 3\n_1");
  });

  it("leaves text alone when nothing needs fixing", () => {
    expect(plain("Solve 3x + 5 = 20")).toBeNull();
    expect(plain("Already LaTeX: $x^2$")).toBeNull();
    expect(convertPastedMaths("", "")).toBeNull();
  });
});

describe("HTML (Word, Google Docs, web pages)", () => {
  it("reads <sup> and <sub>", () => {
    const html = "<p>Find x<sup>2</sup> + y<sub>1</sub><sup>3</sup></p>";
    expect(convertPastedMaths(html, "Find x2 + y13")).toBe("Find $x^{2}$ + $y_{1}^{3}$");
  });

  it("reads Google Docs superscript styling", () => {
    const html =
      '<meta charset="utf-8"><b style="font-weight:normal;" id="docs-internal-guid-1"><p dir="ltr">' +
      '<span style="font-size:11pt;">What is 5</span>' +
      '<span style="font-size:0.6em;vertical-align:super;">3</span>' +
      '<span style="font-size:11pt;">?</span></p></b>';
    expect(convertPastedMaths(html, "What is 53?")).toBe("What is $5^{3}$?");
  });

  it("reads Word equations (OMML) and skips their image fallback", () => {
    const html = `<html xmlns:m="http://schemas.microsoft.com/office/2004/12/omml"><body>
      <p class=MsoNormal>Simplify <!--[if gte msEquation 12]><m:oMath><m:f><m:fPr><m:ctrlPr/></m:fPr>
      <m:num><m:r><m:t>x</m:t></m:r><m:r><m:t>+1</m:t></m:r></m:num>
      <m:den><m:rad><m:radPr><m:degHide m:val="1"/></m:radPr><m:deg/><m:e><m:r><m:t>25</m:t></m:r></m:e></m:rad></m:den>
      </m:f><m:r><m:t>+</m:t></m:r><m:sSup><m:e><m:r><m:t>y</m:t></m:r></m:e><m:sup><m:r><m:t>2</m:t></m:r></m:sup></m:sSup>
      <m:d><m:dPr><m:begChr m:val="["/><m:endChr m:val="]"/></m:dPr><m:e><m:r><m:t>a</m:t></m:r></m:e></m:d>
      </m:oMath><![endif]--><![if !msEquation]><span><img width=60 height=30 src="file:///eq.png"></span><![endif]> please.</p>
      </body></html>`;
    expect(convertPastedMaths(html, "Simplify x+1/√25+y2[a] please.")).toBe(
      "Simplify $\\frac{x+1}{\\sqrt{25}}+{y}^{2}\\left[a\\right]$ please.",
    );
  });

  it("uses the TeX annotation from KaTeX and MathJax pages", () => {
    const html =
      '<span class="katex"><span class="katex-mathml"><math><semantics><mrow><msup><mi>x</mi><mn>2</mn></msup></mrow>' +
      '<annotation encoding="application/x-tex">x^2</annotation></semantics></math></span>' +
      '<span class="katex-html" aria-hidden="true">x2</span></span> is positive';
    expect(convertPastedMaths(html, "x2x2 is positive")).toBe("$x^2$ is positive");
  });

  it("converts bare MathML", () => {
    const html =
      "<math><mfrac><mn>1</mn><mn>2</mn></mfrac><mo>×</mo><msqrt><mn>16</mn></msqrt>" +
      "<mo>=</mo><mroot><mn>8</mn><mn>3</mn></mroot></math>";
    expect(convertPastedMaths(html, "1/2×√16=∛8")).toBe(
      "$\\frac{1}{2}\\times \\sqrt{16}=\\sqrt[3]{8}$",
    );
  });

  it("falls back to the plain text when the HTML has no maths markup", () => {
    expect(convertPastedMaths("<p><b>Find</b> x²</p>", "Find x²")).toBe("Find $x^{2}$");
  });
});

describe("symbol buttons", () => {
  it("raises the word before the cursor to a power", () => {
    expect(applyMathTool("Solve 3x", 8, 8, "power")).toEqual({
      value: "Solve $3x^{}$",
      cursor: 11,
    });
  });

  it("wraps the selection in a root or makes it the numerator", () => {
    expect(applyMathTool("Find 25 now", 5, 7, "root").value).toBe("Find $\\sqrt{25}$ now");
    const frac = applyMathTool("3", 1, 1, "fraction");
    expect(frac.value).toBe("$\\frac{3}{}$");
    expect(frac.cursor).toBe(10);
  });

  it("adds subscripts, other roots and absolute values", () => {
    expect(applyMathTool("Find x", 6, 6, "subscript").value).toBe("Find $x_{}$");
    expect(applyMathTool("", 0, 0, "cuberoot")).toEqual({ value: "$\\sqrt[3]{}$", cursor: 10 });
    const nth = applyMathTool("Find 32", 5, 7, "nthroot");
    expect(nth.value).toBe("Find $\\sqrt[]{32}$");
    expect(nth.cursor).toBe(12); // in the index
    expect(applyMathTool("Solve -3", 6, 8, "abs").value).toBe("Solve $|-3|$");
  });

  it("inserts symbols as characters in text and as LaTeX inside maths", () => {
    expect(insertSymbol("x 5", 2, 2, "≤")).toEqual({ value: "x ≤5", cursor: 3 });
    expect(insertSymbol("$x $", 3, 3, "≤").value).toBe("$x \\le $");
  });

  it("adds no extra $ inside maths", () => {
    expect(insideMath("$x + ", 5)).toBe(true);
    expect(applyMathTool("$x + $", 5, 5, "root").value).toBe("$x + \\sqrt{}$");
  });
});

function Harness() {
  const [value, setValue] = useState("");
  return <MathQuestionInput aria-label="Your question" value={value} onChange={setValue} />;
}

describe("question box", () => {
  it("converts a paste and shows the preview", () => {
    render(<Harness />);
    const box = screen.getByLabelText("Your question") as HTMLTextAreaElement;
    fireEvent.paste(box, {
      clipboardData: {
        getData: (type: string) => (type === "text/plain" ? "What is √25 + 2³?" : ""),
      },
    });
    expect(box.value).toBe("What is $\\sqrt{25}$ + $2^{3}$?");
    expect(screen.getByText("How the tutor will see it:")).toBeInTheDocument();
    expect(document.querySelector(".math-preview .katex")).not.toBeNull();
  });

  it("inserts a fraction from the button with the cursor in the numerator", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const box = screen.getByLabelText("Your question") as HTMLTextAreaElement;
    await user.type(box, "Half is ");
    await user.click(screen.getByRole("button", { name: "Fraction" }));
    await user.keyboard("1");
    expect(box.value).toBe("Half is $\\frac{1}{}$");
  });

  it("every key inserts something that KaTeX renders, in text and inside maths", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const box = screen.getByLabelText("Your question") as HTMLTextAreaElement;
    await user.click(screen.getByRole("button", { name: "More" }));
    const keys = screen
      .getAllByRole("button")
      .filter((b) => b.classList.contains("math-tool") && !b.classList.contains("more"));
    expect(keys.length).toBe(24); // 3 main + 21 in More: update with the eval cases if this changes
    for (const key of keys) {
      for (const start of ["Find 2", "$x + $"]) {
        await user.clear(box);
        await user.type(box, start);
        if (start.endsWith("$")) box.setSelectionRange(start.length - 1, start.length - 1);
        await user.click(key);
        await user.keyboard("3");
        const name = key.getAttribute("aria-label");
        expect(box.value, `${name} after ${start}`).not.toBe(start);
        const preview = document.querySelector(".math-preview");
        expect(preview ? preview.querySelector(".katex-error") : null, `${name}: ${box.value}`).toBeNull();
      }
    }
  });

  it("opens more symbols", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    const box = screen.getByLabelText("Your question") as HTMLTextAreaElement;
    expect(screen.queryByRole("button", { name: "Pi" })).toBeNull();
    await user.type(box, "Area = ");
    await user.click(screen.getByRole("button", { name: "More" }));
    await user.click(screen.getByRole("button", { name: "Pi" }));
    await user.click(screen.getByRole("button", { name: "Power, like x²" }));
    expect(box.value).toBe("Area = $\\pi ^{}$");
    await user.keyboard("2");
    await user.click(screen.getByRole("button", { name: "Less" }));
    expect(screen.queryByRole("button", { name: "Pi" })).toBeNull();
  });
});
