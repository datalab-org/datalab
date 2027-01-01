const ITEM_ID = "files_by_block_sample";
const FIRST_IMAGE = "files_by_block_first.png";
const SECOND_IMAGE = "files_by_block_second.png";
const QUEUED_IMAGE = "files_by_block_queued.png";
const VIEW_MODE_STORAGE_KEY = "datalab-file-list-view";

function openTestSample() {
  cy.visit("/");
  cy.get('[data-testid="search-input"]').type(ITEM_ID);
  cy.findByText(ITEM_ID).click();
  cy.findByText("Upload files").should("exist");
}

function addFileToUploadDashboard(fname) {
  cy.get(".uppy-Dashboard--modal").should("have.attr", "aria-hidden", "false");
  cy.get(".uppy-Dashboard-input").first().selectFile(`cypress/fixtures/${fname}`, {
    force: true,
  });
  cy.get(".uppy-Dashboard-Item").should("contain.text", fname);
}

function startUploadAndWait() {
  cy.intercept("POST", "**/upload-file/").as("uploadFile");
  cy.get(".uppy-StatusBar-actionBtn--upload").click();
  cy.wait("@uploadFile");
}

function showFilesByBlock() {
  cy.get('[data-testid="file-list-view-by-block"]').click();
}

function fileGroup(label) {
  return cy.contains('[data-testid="file-block-group"]', label);
}

before(() => {
  cy.loginViaTestMagicLink("test-user@datalab.test");
  cy.visit("/");
  cy.removeAllTestSamples([ITEM_ID], true);
  [FIRST_IMAGE, SECOND_IMAGE, QUEUED_IMAGE].forEach((fname) => cy.createTestPNG(fname));
});

after(() => {
  cy.loginViaTestMagicLink("test-user@datalab.test");
  cy.visit("/");
  cy.removeAllTestSamples([ITEM_ID], true);
  cy.logout();
});

describe("Files organised by block", () => {
  beforeEach(() => {
    cy.loginViaTestMagicLink("test-user@datalab.test");
    cy.window().then((win) => win.localStorage.removeItem(VIEW_MODE_STORAGE_KEY));
  });

  it("creates the test sample", () => {
    cy.visit("/");
    cy.createSample(ITEM_ID, "Sample for files by block");
  });

  it("uploads a file from a block picker and attaches it to that block", () => {
    openTestSample();
    cy.addBlockFromTopDropdown("Media").then(($block) => {
      const blockId = $block.attr("id");
      cy.wrap($block).find('[data-testid="block-file-upload-button"]').click();
      cy.get(".uppy-Dashboard-note").should("contain.text", "first accepted file");
      addFileToUploadDashboard(FIRST_IMAGE);
      startUploadAndWait();

      cy.get(`[id="${blockId}"]`)
        .find("select.file-select-dropdown option:selected")
        .should("have.text", FIRST_IMAGE);
      cy.get('img[data-testid="media-block-img"]').should("exist");

      cy.contains('[data-testid="file-list-item"]', FIRST_IMAGE)
        .find(`[data-testid="block-link-badge"][href="#${blockId}"]`)
        .should("exist");

      showFilesByBlock();
      fileGroup("1 file").within(() => {
        cy.get('[data-testid="file-block-group-toggle"]').click();
        cy.contains('[data-testid="file-list-item"]', FIRST_IMAGE).should("exist");
      });
      cy.contains('[data-testid="file-block-group"]', "Unassigned").should("not.exist");
    });
  });

  it("keeps the block selection after a reload, as the attachment is saved", () => {
    openTestSample();
    cy.get("select.file-select-dropdown option:selected").should("have.text", FIRST_IMAGE);
    cy.contains('[data-testid="file-list-item"]', FIRST_IMAGE)
      .find('[data-testid="block-link-badge"]')
      .should("have.length", 1);
  });

  it("does not attach a file queued from a block but uploaded from the main button", () => {
    openTestSample();
    cy.get('[data-testid="block-file-upload-button"]').click();
    addFileToUploadDashboard(QUEUED_IMAGE);
    cy.get("body").type("{esc}");
    cy.get(".uppy-Dashboard--modal").should("have.attr", "aria-hidden", "true");

    cy.findByText("Upload files").click();
    cy.get(".uppy-Dashboard-note").should("not.exist");
    cy.get(".uppy-Dashboard-Item").should("contain.text", QUEUED_IMAGE);
    startUploadAndWait();

    cy.contains('[data-testid="file-list-item"]', QUEUED_IMAGE).should("exist");
    cy.get("select.file-select-dropdown option:selected").should("have.text", FIRST_IMAGE);
    cy.contains('[data-testid="file-list-item"]', QUEUED_IMAGE)
      .find('[data-testid="block-link-badge"]')
      .should("not.exist");

    showFilesByBlock();
    fileGroup("Unassigned").within(() => {
      cy.get('[data-testid="file-block-group-toggle"]').click();
      cy.contains('[data-testid="file-list-item"]', QUEUED_IMAGE).should("exist");
    });
  });

  it("moves a file back to unassigned when its block selects another file", () => {
    openTestSample();
    cy.get('[data-testid="block-file-upload-button"]').click();
    addFileToUploadDashboard(SECOND_IMAGE);
    startUploadAndWait();
    cy.get("select.file-select-dropdown option:selected").should("have.text", SECOND_IMAGE);

    showFilesByBlock();
    fileGroup("Unassigned")
      .should("contain.text", "2 files")
      .within(() => {
        cy.get('[data-testid="file-block-group-toggle"]').click();
        cy.contains('[data-testid="file-list-item"]', FIRST_IMAGE).should("exist");
      });
  });

  it("moves the files of a deleted block back to unassigned", () => {
    openTestSample();
    cy.get(".delete-block-button").click();
    cy.get('[data-testid="dialog-modal-confirm-button"]').click();
    cy.get(".delete-block-button").should("not.exist");

    showFilesByBlock();
    cy.get('[data-testid="file-block-group"]').should("have.length", 1);
    fileGroup("Unassigned").should("contain.text", "3 files");
  });
});
