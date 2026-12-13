import TiptapInline from "@/components/TiptapInline.vue";
import { createStore } from "vuex";

// Build the stored form of a formula, as it would be returned by the API
function mathHtml(latex, type = "inline-math") {
  const tag = type === "inline-math" ? "span" : "div";
  const el = document.createElement(tag);
  el.setAttribute("data-type", type);
  el.setAttribute("data-latex", latex);
  return type === "inline-math" ? `<p>Text ${el.outerHTML}</p>` : el.outerHTML;
}

describe("TiptapInline - formulas", () => {
  function mountEditor(modelValue) {
    cy.window().then((win) => {
      cy.stub(win, "open").as("open");
      cy.stub(win, "prompt").as("prompt").returns(null);
    });
    cy.mount(TiptapInline, {
      props: { modelValue },
      global: { plugins: [createStore({})] },
    });
  }

  it("renders ordinary formulas and custom macros", () => {
    mountEditor(mathHtml("x \\in \\R^2 + \\frac{1}{2} \\textcolor{red}{y}"));
    cy.get(".ProseMirror .katex").should("exist");
    cy.get(".ProseMirror .katex .mfrac").should("exist");
    cy.get(".ProseMirror .katex-error").should("not.exist");
  });

  ["inline-math", "block-math"].forEach((type) => {
    ["javascript:void(0)", "data:text/html,test", "https://example.com"].forEach((url) => {
      it(`does not link to or open ${url} from ${type}`, () => {
        mountEditor(mathHtml(`\\href{${url}}{formula}`, type));
        cy.get(".ProseMirror .katex").should("exist").click();
        cy.get("@prompt").should("have.been.called");
        cy.get("@open").should("not.have.been.called");
        cy.get(".ProseMirror .katex a").should("not.exist");
      });
    });
  });

  it("does not let formulas set styles, attributes or load images", () => {
    mountEditor(
      mathHtml("\\htmlStyle{position:fixed}{a}") +
        mathHtml("\\htmlClass{injected-class}{b}") +
        mathHtml("\\htmlId{injected-id}{c}") +
        mathHtml("\\htmlData{injected=1}{d}") +
        mathHtml("\\includegraphics{https://example.com/image.png}"),
    );
    cy.get(".ProseMirror .katex").should("have.length", 5);
    cy.get('.ProseMirror .katex [style*="fixed"]').should("not.exist");
    cy.get(".ProseMirror .injected-class").should("not.exist");
    cy.get(".ProseMirror #injected-id").should("not.exist");
    cy.get(".ProseMirror [data-injected]").should("not.exist");
    cy.get(".ProseMirror .katex img").should("not.exist");
  });
});
