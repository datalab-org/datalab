import store from "@/store/index.js";
import DataBlockBase from "@/components/datablocks/DataBlockBase.vue";
import { loadMermaid } from "@/utils/mermaid.js";

describe("IDs of elements in the page", () => {
  it("prefixes the ID of a block's element", () => {
    const block_id = "abcdefghijklmno";
    store.state.all_item_data.item = {
      blocks_obj: { [block_id]: { blocktype: "comment", title: "Notes", freeform_comment: "" } },
      display_order: [block_id],
      files: [],
      file_ObjectIds: [],
    };
    store.state.blocksInfos.comment = {
      id: "comment",
      attributes: { name: "Comment", description: "" },
    };
    cy.mount(DataBlockBase, {
      props: { item_id: "item", block_id },
      global: { plugins: [store], stubs: { "font-awesome-icon": true } },
    });
    cy.get(".data-block").should("have.attr", "id", `block-${block_id}`);
  });

  it("does not let a Mermaid diagram change how its IDs are generated", () => {
    cy.wrap(null).then({ timeout: 15000 }, async () => {
      const mermaid = await loadMermaid();
      const init = { deterministicIds: true, deterministicIDSeed: "seed", fontSize: 21 };
      await mermaid.render("test-diagram", `%%{init: ${JSON.stringify(init)}}%%\ngraph TD; A-->B`);
      const config = mermaid.mermaidAPI.getConfig();
      // Other settings can still be changed
      expect(config.fontSize).to.equal(21);
      expect(config.deterministicIds).to.not.equal(true);
      expect(config.deterministicIDSeed).to.not.equal("seed");
    });
  });
});
