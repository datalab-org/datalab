import store from "@/store/index.js";
import SampleGraphExportModal from "@/components/SampleGraphExportModal.vue";

const blockNode = (id, blocktype, parent) => ({
  data: { id, name: blocktype, type: "blocks", shape: "rectangle", parent_item_id: parent },
});

// The item graph as returned by the API for a sample made from a starting material,
// where both have data blocks. Block nodes are keyed by their block ID.
const graphWithBlocks = {
  nodes: [
    { data: { id: "SAMPLE1", name: "My Sample", type: "samples", special: true } },
    { data: { id: "SM1", name: "Shared Material", type: "starting_materials", special: false } },
    blockNode("blockid123", "comment", "SAMPLE1"),
    blockNode("blockid456", "xrd", "SAMPLE1"),
    blockNode("blockid789", "media", "SM1"),
  ],
  edges: [
    { data: { id: "SM1->SAMPLE1", source: "SM1", target: "SAMPLE1", value: 1 } },
    { data: { id: "SAMPLE1->blockid123", source: "SAMPLE1", target: "blockid123", value: 1 } },
    { data: { id: "SAMPLE1->blockid456", source: "SAMPLE1", target: "blockid456", value: 1 } },
    { data: { id: "SM1->blockid789", source: "SM1", target: "blockid789", value: 1 } },
  ],
};

describe("SampleGraphExportModal", () => {
  beforeEach(() => {
    // Requests to the API are skipped unless a user is logged in
    store.commit("setCurrentUserID", "111111111111111111111111");

    cy.intercept("GET", "**/item-graph/SAMPLE1*", { body: graphWithBlocks }).as("getGraph");
    cy.intercept("POST", "**/items/SAMPLE1/export", {
      statusCode: 202,
      body: { status: "success", task_id: "task1", status_url: "/exports/task1/status" },
    }).as("startExport");
    // The progress modal follows the export once it has started
    cy.intercept("GET", "**/exports/task1/**", { body: { status: "processing" } });

    cy.mount(SampleGraphExportModal, {
      global: { plugins: [store] },
      props: { itemId: "SAMPLE1" },
    }).then(({ wrapper }) => wrapper.vm.show());
    // Bootstrap's modal z-index is not loaded in component tests, so hide the backdrop
    // overlay that would otherwise cover the modal and block interactions
    cy.get("#dummyDivForModalBackground").invoke("css", "display", "none");
    cy.wait("@getGraph");
  });

  it("offers related items but not data blocks", () => {
    cy.get("#sample-SM1").should("be.checked");
    cy.get("#sample-blockid123").should("not.exist");
    cy.get("#sample-blockid789").should("not.exist");
    cy.contains("button", "Export Selected (1)").should("not.be.disabled");
  });

  it("only sends item IDs as related items", () => {
    cy.contains("button", "Export Selected (1)").click();

    cy.wait("@startExport")
      .its("request.body")
      .should("deep.include", { include_related: true, related_item_ids: ["SM1"] });
  });
});
