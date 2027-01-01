import store from "@/store/index.js";
import MediaBlock from "@/components/datablocks/MediaBlock.vue";

describe("SVGs in media blocks", () => {
  it("are shown as images, without running scripts or loading other files", () => {
    let requested = 0;
    cy.intercept("GET", "**/files/other/part.svg", (req) => {
      requested += 1;
      req.reply({
        headers: { "content-type": "image/svg+xml" },
        body: `<svg xmlns="http://www.w3.org/2000/svg"><g id="p"><image href="/does-not-exist" onerror="window.top.svgScriptRan = true"/></g></svg>`,
      });
    });

    // Served with the same headers as the API
    cy.intercept("GET", "**/files/svg-file/drawing.svg", {
      headers: {
        "content-type": "image/svg+xml",
        "x-content-type-options": "nosniff",
        "content-security-policy": "sandbox",
      },
      body: `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" onload="window.top.svgScriptRan = true">
        <script>window.top.svgScriptRan = true</script>
        <image href="/does-not-exist" onerror="window.top.svgScriptRan = true"/>
        <use href="/files/other/part.svg#p"/>
        <circle cx="50" cy="50" r="50"/>
      </svg>`,
    }).as("svg");

    // The block reads its fields from the global store
    store.state.all_item_data.item = {
      files: [{ immutable_id: "svg-file", name: "drawing.svg", extension: ".svg" }],
      file_ObjectIds: ["svg-file"],
      blocks_obj: { block: { blocktype: "media", title: "Media", file_id: "svg-file" } },
      display_order: ["block"],
    };
    store.state.blocksInfos.media = {
      id: "media",
      attributes: { name: "Media", description: "", accepted_file_extensions: [".svg"] },
    };

    cy.mount(MediaBlock, {
      props: { item_id: "item", block_id: "block" },
      global: { plugins: [store], stubs: { "font-awesome-icon": true } },
    });

    cy.wait("@svg");
    // Allow time for an external file to load and for any scripts to run
    // eslint-disable-next-line cypress/no-unnecessary-waiting -- checking that nothing happens
    cy.wait(1000);
    cy.window().then((win) => {
      expect(requested, "requests for the second SVG").to.equal(0);
      expect(win.top.svgScriptRan, "script in either SVG").to.equal(undefined);
    });

    cy.get(".svg-wrapper svg").should("not.exist");
    cy.get('[data-testid="media-block-svg"]')
      .should("be.visible")
      .and(($img) => expect($img[0].naturalWidth).to.equal(200));
  });
});
