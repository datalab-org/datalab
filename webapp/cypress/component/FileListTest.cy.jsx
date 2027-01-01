import { createStore } from "vuex";

import FileList from "@/components/FileList.vue";

const ITEM_ID = "test-item";
const VIEW_MODE_STORAGE_KEY = "datalab-file-list-view";

const files = [
  { immutable_id: "f1", name: "pattern.xy", last_modified: "2026-12-01T10:00:00", size: 2048 },
  { immutable_id: "f2", name: "cycle.mpr", last_modified: "2026-12-01T10:00:00" },
  { immutable_id: "f3", name: "notes.pdf", last_modified: "2026-12-01T10:00:00" },
];

const blocksObj = {
  b1: { block_id: "b1", blocktype: "xrd", title: "XRD pattern", file_id: "f1" },
  b2: {
    block_id: "b2",
    blocktype: "cycle",
    title: "",
    file_ids: ["f2"],
    comparison_file_ids: ["f1"],
  },
};

function mountFileList() {
  const store = createStore({
    state: {
      all_item_data: {
        [ITEM_ID]: { files, blocks_obj: blocksObj, display_order: ["b1", "b2"] },
      },
    },
    getters: { isAdminSuperUserModeActive: () => false },
    mutations: { setFileSelectModalOpenStatus() {} },
  });
  const stored_files = Object.fromEntries(files.map((file) => [file.immutable_id, file]));
  cy.mount(FileList, {
    props: { item_id: ITEM_ID, stored_files },
    global: {
      plugins: [store],
      stubs: { "font-awesome-icon": true },
      config: { globalProperties: { $API_URL: "http://api.test" } },
    },
  });
}

describe("FileList", () => {
  beforeEach(() => {
    window.localStorage.removeItem(VIEW_MODE_STORAGE_KEY);
  });

  it("shows the blocks each file is attached to in the list view", () => {
    mountFileList();
    cy.get("[data-testid=file-list-item]").should("have.length", 3);
    cy.contains("[data-testid=file-list-item]", "pattern.xy").within(() => {
      cy.get("[data-testid=block-link-badge]").should("have.length", 2);
      cy.get("[data-testid=block-link-badge]").first().should("have.text", "XRD pattern");
      cy.get("[data-testid=block-link-badge]")
        .last()
        .should("contain.text", "cycle")
        .and("contain.text", "(comparison)")
        .and("have.attr", "href", "#b2");
    });
    cy.contains("[data-testid=file-list-item]", "notes.pdf")
      .find("[data-testid=block-link-badge]")
      .should("not.exist");
  });

  it("scrolls to the block when its badge is clicked", () => {
    mountFileList();
    cy.document().then((doc) => {
      const target = doc.createElement("div");
      target.id = "b1";
      doc.body.appendChild(target);
      cy.spy(target, "scrollIntoView").as("scroll");
    });
    cy.contains("[data-testid=block-link-badge]", "XRD pattern").click();
    cy.get("@scroll").should("have.been.calledOnce");
    cy.location("hash").should("equal", "");
  });

  it("groups files by block, collapsed by default, with unassigned files last", () => {
    mountFileList();
    cy.get("[data-testid=file-list-view-by-block]").click();
    cy.get("[data-testid=file-block-group]").should("have.length", 3);
    cy.get("[data-testid=file-list-item]").should("not.exist");
    cy.get("[data-testid=file-block-group]").eq(0).should("contain.text", "XRD pattern");
    cy.get("[data-testid=file-block-group]").eq(1).should("contain.text", "2 files");
    cy.get("[data-testid=file-block-group]")
      .eq(2)
      .should("contain.text", "Unassigned")
      .and("contain.text", "1 file");
  });

  it("expands a group and marks comparison files", () => {
    mountFileList();
    cy.get("[data-testid=file-list-view-by-block]").click();
    cy.get("[data-testid=file-block-group]")
      .eq(1)
      .within(() => {
        cy.get("[data-testid=file-block-group-toggle]").click();
        cy.get("[data-testid=file-list-item]").should("have.length", 2);
        cy.contains("[data-testid=file-list-item]", "pattern.xy")
          .should("contain.text", "comparison")
          .find("[data-testid=block-link-badge]")
          .should("have.length", 1)
          .and("have.text", "XRD pattern");
      });
  });

  it("remembers the chosen view", () => {
    mountFileList();
    cy.get("[data-testid=file-list-view-by-block]").click();
    cy.window().then((win) => {
      expect(win.localStorage.getItem(VIEW_MODE_STORAGE_KEY)).to.equal("by-block");
    });
    mountFileList();
    cy.get("[data-testid=file-block-group]").should("have.length", 3);
  });
});
