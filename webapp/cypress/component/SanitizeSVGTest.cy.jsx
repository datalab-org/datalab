import { sanitizeSVG } from "@/utils/sanitize.js";

const NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"';
const EXTERNAL = "/files/other/part.svg";

describe("sanitizeSVG", () => {
  [
    ["use href", `<use href="${EXTERNAL}#p"/>`],
    ["use xlink:href", `<use xlink:href="${EXTERNAL}#p"/>`],
    ["use with leading whitespace", `<use href=" \n${EXTERNAL}#p"/>`],
    ["use with mixed case", `<USE HREF="${EXTERNAL}#p"/>`],
    ["use of a data URI", `<use href="data:image/svg+xml,part.svg#p"/>`],
    ["image", `<image href="${EXTERNAL}"/>`],
    ["gradient", `<linearGradient id="g" href="${EXTERNAL}#p"/>`],
    ["mask", `<rect mask="url(${EXTERNAL}#p)"/>`],
    ["quoted url", `<rect fill="url( '${EXTERNAL}#p' )"/>`],
    ["second url", `<rect filter="url(#a) url(${EXTERNAL}#p)"/>`],
    ["style", `<rect style="clip-path: url(${EXTERNAL}#p)"/>`],
    ["escaped style", `<rect style="mask: u\\72l(${EXTERNAL}#p)"/>`],
    ["image-set", `<rect style="background: image-set('${EXTERNAL}' 1x)"/>`],
  ].forEach(([name, element]) => {
    it(`removes external references: ${name}`, () => {
      const sanitized = sanitizeSVG(`<svg ${NS}>${element}<circle r="5"/></svg>`);
      expect(sanitized).to.contain("<circle");
      expect(sanitized).not.to.contain("part.svg");
    });
  });

  it("keeps references within the file, embedded images and links", () => {
    [
      '<use href="#shape"',
      '<use xlink:href="#shape"',
      'fill="url(#gradient)"',
      "fill=\"url( '#gradient' )\"",
      'style="fill: url(#gradient); stroke: red"',
      'clip-path="url(#clip)"',
      'href="data:image/png;base64,iVBORw0KGgo="',
      '<a href="https://example.org/">',
    ].forEach((expected) => {
      const markup = expected.startsWith("<use")
        ? `${expected}/>`
        : expected.startsWith("<a")
          ? `${expected}<circle r="5"/></a>`
          : expected.startsWith("href")
            ? `<image ${expected}/>`
            : `<rect ${expected}/>`;
      const doc = new DOMParser().parseFromString(
        sanitizeSVG(`<svg ${NS}>${markup}</svg>`),
        "text/html",
      );
      const original = new DOMParser().parseFromString(`<svg ${NS}>${markup}</svg>`, "text/html");
      expect(doc.querySelector("svg").innerHTML).to.equal(original.querySelector("svg").innerHTML);
    });
  });
});
