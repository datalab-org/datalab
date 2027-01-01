// This file was edited with the assistance of an AI model and requires human review from the contributor.
import ThemeSwitcher from "@/components/ThemeSwitcher.vue";
import { THEMES, activeTheme, findCustomAccent, initTheme, setTheme } from "@/theme.js";
import "@/styles/theme.css";

const root = document.documentElement;

function sheetFrom(css) {
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(css);
  return sheet;
}

// The colour that a CSS value resolves to on the page, as [r, g, b]
function resolve(value) {
  const element = document.createElement("div");
  element.style.color = value;
  document.body.append(element);
  const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  context.fillStyle = getComputedStyle(element).color;
  context.fillRect(0, 0, 1, 1);
  element.remove();
  return [...context.getImageData(0, 0, 1, 1).data].slice(0, 3);
}

function contrast(a, b) {
  const [light, dark] = [a, b]
    .map((value) =>
      resolve(value)
        .map((c) => c / 255)
        .map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)),
    )
    .map(([r, g, b]) => 0.2126 * r + 0.7152 * g + 0.0722 * b)
    .sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

describe("themes", () => {
  before(() => initTheme());

  // The other component tests expect the classic theme, which is that of a page without any
  afterEach(() => {
    setTheme("classic");
    localStorage.removeItem("datalab-theme");
    root.style.removeProperty("--custom-accent-color");
  });

  it("switches theme and remembers the choice", () => {
    cy.mount(ThemeSwitcher);
    cy.get("[data-testid=theme-dark]").click();
    cy.get("[data-testid=theme-dark]").should("have.attr", "aria-pressed", "true");
    cy.get("html").should("have.attr", "data-theme", "dark");
    cy.then(() => expect(localStorage.getItem("datalab-theme")).to.equal("dark"));

    // The classic theme is the absence of the others
    cy.get("[data-testid=theme-classic]").click();
    cy.get("[data-testid=theme-dark]").should("have.attr", "aria-pressed", "false");
    cy.get("html").should("not.have.attr", "data-theme");
    cy.then(() => expect(getComputedStyle(root).getPropertyValue("--color-text")).to.equal(""));
  });

  it("follows the system by default", () => {
    const expected = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    setTheme("auto");
    expect(activeTheme.value).to.equal(expected);
    expect(root.dataset.theme).to.equal(expected);
  });

  it("finds the colour that a deployment gives to the navigation links", () => {
    const find = (css) => findCustomAccent(sheetFrom(css));
    expect(find("#app { color: red } #nav a { color: #0000cd !important; }")).to.equal(
      "rgb(0, 0, 205)",
    );
    expect(find("#nav a { text-transform: uppercase; }")).to.equal(null);
    expect(find("#nav a:hover { color: red; }")).to.equal(null);
    // An explicit accent colour takes precedence
    expect(find("#nav a { color: red; } :root { --custom-accent-color: blue; }")).to.equal(null);
  });

  ["light", "dark"].forEach((name) => {
    it(`has enough contrast in the ${name} theme, whatever the accent colour`, () => {
      setTheme(name);
      [null, "#0000cd", "#2b3380", "rgb(0, 107, 104)", "#ffff00", "#000000", "#ffffff"].forEach(
        (accent) => {
          if (accent) root.style.setProperty("--custom-accent-color", accent);
          const pairs = [
            ["--color-accent", "--color-surface"],
            ["--color-nav", "--color-surface"],
            ["--color-on-brand", "--color-brand"],
            ["--color-text", "--color-surface-alt"],
            ["--color-text-secondary", "--color-surface-alt"],
            ["--color-text-muted", "--color-surface"],
            ["--color-danger", "--color-surface"],
            ["--color-success", "--color-surface"],
            ["--color-warning", "--color-surface"],
            ["--color-info", "--color-surface"],
          ];
          pairs.forEach(([text, background]) => {
            expect(
              contrast(`var(${text})`, `var(${background})`),
              `${text} on ${background} with accent ${accent}`,
            ).to.be.at.least(4.5);
          });
        },
      );
    });
  });

  it("offers every theme", () => {
    cy.mount(ThemeSwitcher);
    THEMES.forEach((name) => cy.get(`[data-testid=theme-${name}]`).should("be.visible"));
  });
});
