import store from "@/store/index.js";
import { API_URL } from "@/resources.js";
import CycleBlock from "@/components/datablocks/CycleBlock.vue";

const FILE_ID = "0123456789abcdef01234567";

describe("CycleBlock", () => {
  const mount = (bdf_url) => {
    const block_id = "abcdefghijklmno";
    store.state.all_item_data.item = {
      blocks_obj: { [block_id]: { blocktype: "cycle", title: "Cycling", bdf_url } },
      display_order: [block_id],
      files: [],
      file_ObjectIds: [],
    };
    store.state.blocksInfos.cycle = {
      id: "cycle",
      attributes: { name: "Cycle", description: "", accepted_file_extensions: [".csv"] },
    };
    cy.mount(CycleBlock, {
      props: { item_id: "item", block_id },
      global: { plugins: [store], stubs: { "font-awesome-icon": true } },
    });
    cy.get(".data-block").should("exist");
  };

  it("links to the exported file", () => {
    const url = `/files/${FILE_ID}/my data (1).bdf.csv`;
    mount(url);
    cy.contains("a", "Export CSV (BDF)").should("have.attr", "href", API_URL + url);
  });

  [undefined, null, "/", "/info", `/files/${FILE_ID}/../../info`, ".example.org/x"].forEach(
    (url) => {
      it(`does not link to ${url}`, () => {
        mount(url);
        cy.contains("Export CSV (BDF)").should("not.exist");
      });
    },
  );
});
