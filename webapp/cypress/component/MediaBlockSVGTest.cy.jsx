// This file was edited with the assistance of an AI model and requires human review from the contributor.
import store from "@/store/index.js";
import MediaBlock from "@/components/datablocks/MediaBlock.vue";
import { sanitizeSVG } from "@/utils/sanitize.js";

const NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"';
const EXTERNAL = "/files/other/part.svg";

function mountMediaBlock(svg) {
  // Only the block's own request is stubbed, so that any made by the SVG itself are real
  cy.stub(window, "fetch")
    .callThrough()
    .withArgs(Cypress.sinon.match(/drawing\.svg/))
    .callsFake(() => Promise.resolve(new Response(svg)));

  // The block reads its fields from the global store
  store.state.all_item_data.item = {
    files: [{ immutable_id: "svg-file", name: "drawing.svg", extension: ".svg" }],
    blocks_obj: { block: { file_id: "svg-file" } },
  };
  store.state.blocksInfos.media = { attributes: { accepted_file_extensions: [".svg"] } };

  cy.mount(MediaBlock, {
    props: { item_id: "item", block_id: "block" },
    global: {
      plugins: [store],
      stubs: {
        DataBlockBase: {
          render() {
            return this.$slots.default();
          },
        },
        FileSelectDropdown: true,
      },
    },
  });
}

describe("SVGs in media blocks", () => {
  it("does not load or run content from a second SVG", () => {
    let requested = 0;
    // Both files share an origin with the app, as when the API is served under a path of its host
    cy.intercept("GET", `**${EXTERNAL}`, (req) => {
      requested += 1;
      req.reply({
        headers: { "content-type": "image/svg+xml" },
        body: `<svg ${NS}><g id="p"><image href="/does-not-exist" onerror="window.top.svgScriptRan = true; window.svgScriptRan = true"/><rect width="10" height="10"/></g></svg>`,
      });
    });

    mountMediaBlock(
      `<svg ${NS} viewBox="0 0 10 10"><use href="${EXTERNAL}#p"/><circle r="5"/></svg>`,
    );

    cy.get(".svg-content svg circle").should("exist");
    // Allow time for an external file to load and for its script to run
    // eslint-disable-next-line cypress/no-unnecessary-waiting -- checking that nothing happens
    cy.wait(1000);
    cy.window().then((win) => {
      expect(requested, "requests for the second SVG").to.equal(0);
      expect(win.svgScriptRan, "script in the second SVG").to.equal(undefined);
      expect(win.top.svgScriptRan, "script in the second SVG").to.equal(undefined);
    });
  });

  it("does not let an SVG cover the rest of the page", () => {
    cy.viewport(1000, 1000);
    mountMediaBlock(
      `<svg ${NS} style="position:fixed;top:0;left:0;width:100vw;height:3000px;max-height:none"><rect width="3000" height="3000"/></svg>`,
    );
    cy.get(".svg-content svg").should("exist");
    cy.get(".svg-wrapper").then(($wrapper) => {
      const { bottom, left } = $wrapper[0].getBoundingClientRect();
      const below = $wrapper[0].ownerDocument.elementFromPoint(left + 20, bottom + 5);
      expect(below, "element below the block").not.to.equal(null);
      expect($wrapper[0].contains(below)).to.equal(false);
    });
  });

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
