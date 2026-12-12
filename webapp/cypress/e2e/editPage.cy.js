const API_URL = Cypress.config("apiUrl");
console.log(API_URL);

let consoleSpy; // keeps track of every time an error is written to the console
Cypress.on("window:before:load", (win) => {
  consoleSpy = cy.spy(win.console, "error");
});

let item_ids = ["editable_sample", "component1", "component2", "slow_loading_sample"];

before(() => {
  cy.loginViaTestMagicLink("test-user@datalab.test");
});

after(() => {
  cy.logout();
});

before(() => {
  cy.visit("/");
  cy.removeAllTestSamples(item_ids, true);
});

after(() => {
  cy.visit("/");
  cy.removeAllTestSamples(item_ids, true);
});

describe("Edit Page", () => {
  beforeEach(() => {
    cy.loginViaTestMagicLink("test-user@datalab.test");
    cy.visit("/");
  });

  it("Loads the main page without any errors", () => {
    cy.findByText("About").should("exist");
    cy.findByText("Samples").should("exist");
    cy.findByText("Add an item").should("exist");

    cy.contains("Server Error. Sample list could not be retreived.").should("not.exist");
    expect(consoleSpy).not.to.be.called;
  });

  it("Adds a valid sample", () => {
    cy.createSample("editable_sample", "This is a sample name", "1990-01-07T00:00");
    // Find the columns by their header icon, as their position depends on which columns
    // are shown.
    cy.getIconColumnIndex("cubes").then((index) => {
      cy.get("tr>td").eq(index).should("be.empty"); // 0 blocks are present
    });
    cy.getIconColumnIndex("file").then((index) => {
      cy.get("tr>td").eq(index).should("be.empty"); // 0 files are present
    });
  });

  it("Add some more samples, to use as components", () => {
    cy.createSample("component1", "This is a component");
    cy.createSample("component2", "This is another component");
  });

  it("Checks editing the sample edit page", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();
    cy.findByLabelText("Name").should("have.value", "This is a sample name");
    cy.get('[data-testid="substance-block"]').click();
    cy.findByLabelText("Chemical formula").type("NaCoO2", { force: true });

    cy.findByText("Unsaved changes");
    cy.get(".fa-save").click();
    cy.contains("Unsaved changes").should("not.exist");
    cy.findByText("Home").click();

    cy.get('[data-testid="search-input"]').clear().type("editable_sample");
    cy.findByText("editable_sample");
    cy.findByText("This is a sample name");
    cy.findByText("1990-01-07");
    cy.get("body").should("contain.html", "NaCoO<sub>2</sub>");
  });

  it("adds a chemical formula to component1", () => {
    cy.findByText("component1").click();
    cy.get('[data-testid="substance-block"]').click();
    cy.findByLabelText("Chemical formula").type("Na2O", { force: true });

    cy.findByText("Unsaved changes");
    cy.wait(100).then(() => cy.get(".fa-save").click());
    cy.contains("Unsaved changes").should("not.exist");
  });

  it("adds some synthesis information", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();
    cy.expandIfCollapsed("[data-testid=synthesis-block]");
    cy.get("#synthesis-information .vs__search").first().type("component1");
    cy.get(".vs__dropdown-menu").contains(".badge", "component1").click();
    cy.get("#synthesis-information tbody > tr").should("have.length", 2);
    cy.findByText("Unsaved changes");

    cy.get("#synthesis-information").contains("component1");
    cy.get("#synthesis-information").contains("Na2O");

    cy.get("svg.add-row-button").click();
    cy.get("#synthesis-information .vs__search").first().type("component2");
    cy.get(".vs__dropdown-menu").contains(".badge", "component2").click();

    cy.get("#synthesis-information").contains("component2");

    cy.get("#synthesis-information tr:nth-of-type(1) td:nth-of-type(2)").type(10);
    cy.get("#synthesis-information tr:nth-of-type(1) td:nth-of-type(3)").clear().type("mL");
    cy.get("#synthesis-information tr:nth-of-type(2) td:nth-of-type(2)").type(0.001);
    cy.get("#synthesis-information tr:nth-of-type(2) td:nth-of-type(3)").clear().type("kg");

    // save the synthesis information and make sure unsaved changes goes away
    cy.contains("Unsaved changes");
    cy.wait(100).then(() => cy.get(".fa-save").click());
    cy.contains("Unsaved changes").should("not.exist");

    cy.get("#synthesis-information tr:nth-of-type(2) td:nth-of-type(3) input")
      .clear()
      .type("pints");
    cy.contains("Unsaved changes");
    cy.wait(100).then(() => cy.get(".fa-save").click());
    cy.contains("Unsaved changes").should("not.exist");

    cy.reload();

    cy.get("#synthesis-information tbody tr:nth-of-type(1) td:nth-of-type(2) input").should(
      "have.value",
      10,
    );
    cy.get("#synthesis-information tbody tr:nth-of-type(1) td:nth-of-type(3) input").should(
      "have.value",
      "mL",
    );
    cy.get("#synthesis-information tbody tr:nth-of-type(2) td:nth-of-type(2) input").should(
      "have.value",
      0.001,
    );
    cy.get("#synthesis-information tbody tr:nth-of-type(2) td:nth-of-type(3) input").should(
      "have.value",
      "pints",
    );
  });

  it("deletes synthesis components and re-adds them", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) .close").click();
    cy.get("#synthesis-information tbody > tr").should("have.length", 2);
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input").should(
      "have.value",
      0.001,
    );
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(3) input").should(
      "have.value",
      "pints",
    );

    cy.get("#synthesis-information tbody > tr:nth-of-type(1) .close").click();
    cy.get("#synthesis-information tbody > tr").should("have.length", 1);

    cy.get("svg.add-row-button").click();
    cy.get("#synthesis-information .vs__search").first().type("component2");
    cy.get(".vs__dropdown-menu").contains(".badge", "component2").click();
    cy.get("#synthesis-information tbody > tr").should("have.length", 2);
    cy.get("#synthesis-information").contains("component2");
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input").should(
      "have.value",
      "",
    ); // should be reset, not a previous value

    cy.get("svg.add-row-button").click();
    cy.get("#synthesis-information .vs__search").first().type("component1");
    cy.get(".vs__dropdown-menu").contains(".badge", "component1").click();
    cy.get("#synthesis-information tbody > tr").should("have.length", 3);
    cy.get("#synthesis-information").contains("component1");
    cy.get("#synthesis-information").contains("Na2O");
    cy.get("#synthesis-information tbody > tr:nth-of-type(2) td:nth-of-type(2) input").should(
      "have.value",
      "",
    ); // should be reset, not a previous value
  });

  it("tries to add a non-numeric value into quantity", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input").type(
      "100.001",
    );
    cy.get(
      "#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input.red-border",
    ).should("not.exist");
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input")
      .clear()
      .type("1");
    cy.get(
      "#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input.red-border",
    ).should("not.exist");
    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input")
      .clear()
      .type("word");
    cy.get(
      "#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input.red-border",
    ).should("exist");

    cy.get("#synthesis-information tbody > tr:nth-of-type(2) td:nth-of-type(2) input")
      .clear()
      .type("$");
    cy.get(
      "#synthesis-information tbody > tr:nth-of-type(2) td:nth-of-type(2) input.red-border",
    ).should("exist");

    cy.get("#synthesis-information tbody > tr:nth-of-type(1) td:nth-of-type(2) input")
      .clear()
      .type("1");
    cy.get("#synthesis-information tbody > tr:nth-of-type(2) td:nth-of-type(2) input")
      .clear()
      .type("1");
  });

  it("Add some blocks to the sample and checks unsaved warning behavior", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.get('[data-testid="add-block-button-top"]').click();
    cy.get('[data-testid="add-block-dropdown"]').contains("Comment").click();

    cy.contains("Unsaved changes").should("not.exist");

    cy.get('[data-testid="add-block-button-top"]').click();
    cy.get('[data-testid="add-block-dropdown"]').contains("Comment").click();

    cy.contains("Unsaved changes").should("not.exist");

    cy.get(".datablock-content [contenteditable]").eq(0).type("the first comment box");
    cy.contains("Unsaved changes");

    // click update block icon and make sure unsaved changes warning goes away
    cy.get('.datablock-header [aria-label="updateBlock"]').eq(0).click();
    cy.contains("Unsaved changes").should("not.exist");
    cy.get(".datablock-content [contenteditable]").eq(0).contains("the first comment box");

    cy.get(".datablock-content [contenteditable]")
      .eq(0)
      .type("\nThe first comment box; further changes.");
    cy.contains("Unsaved changes");

    cy.get('[data-testid="block-description"]').first().find(".ProseMirror").click();

    cy.get('[data-testid="block-description"]')
      .first()
      .find(".ProseMirror")
      .type("The second comment box");
    cy.contains("Unsaved changes");
    cy.get('.datablock-header [aria-label="updateBlock"]').eq(1).click();
    cy.wait(500).then(() => {
      cy.contains("Unsaved changes"); // unsaved changes warning should still exist since first block is still edited
    });
    cy.get('.datablock-header [aria-label="updateBlock"]').eq(0).click();
    cy.contains("Unsaved changes").should("not.exist");
    cy.get('[data-testid="block-description"]').first().find(".ProseMirror").click();

    cy.get('[data-testid="block-description"]')
      .first()
      .find(".ProseMirror")
      .type("\nThe second comment box; further changes");

    cy.findByLabelText("Name").type("name change");
    cy.contains("Unsaved changes");

    cy.get(".fa-save").click();
    cy.contains("Unsaved changes").should("not.exist");

    cy.findByText("Home").click();
    cy.get('[data-testid="search-input"]').clear().type("editable_sample");
    cy.getIconColumnIndex("cubes").then((index) => {
      cy.get("[data-testid=sample-table] tr:nth-of-type(1) > td").eq(index).contains(2); // 2 blocks are present
    });
  });

  it("Clicks the upload buttons and checks that the modals are shown", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.findByText("Upload files").click();
    cy.get(".uppy-Dashboard-AddFiles-title").should("contain.text", "Drop files here,");
    cy.get(".uppy-Dashboard-AddFiles-title").should("contain.text", "browse files");
    cy.get(".uppy-Dashboard-AddFiles-title").should("contain.text", "or import from:");
    cy.get("body").type("{esc}");

    cy.findByText("Add files from server").click();
    cy.findByText("Select files to add").should("exist");
  });

  it("Uploads an XRD file, makes an XRD block and checks that the plot works", () => {
    cy.uploadFileViaAPI("editable_sample", "example_data/XRD/example_bmb.xye");

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.get('[data-testid="add-block-button-top"]').click();
    cy.get('[data-testid="add-block-dropdown"]').contains("Powder XRD").click();

    cy.findByText("Select and order files").should("exist");
    cy.get(".multi-file-selector").contains("example_data_XRD_example_bmb.xye").dblclick();
    cy.get(".multi-file-selector").within(() => {
      cy.contains("Selected Files (Ordered):")
        .next("ul")
        .contains("example_data_XRD_example_bmb.xye")
        .should("exist");
    });
    cy.contains("label", "X axis").should("exist");
    cy.contains("label", "Y axis").should("exist");

    // Get initial wavelength value (should be default 1.5406)
    cy.contains("label", "Wavelength (Å)").next("input").should("have.value", "1.5406");

    // Change the wavelength - use separate commands to avoid DOM detachment
    cy.contains("label", "Wavelength (Å)").next("input").clear();
    cy.contains("label", "Wavelength (Å)").next("input").type("2.0").blur();

    // Re-query the element to verify the change took effect
    cy.contains("label", "Wavelength (Å)").next("input").should("have.value", "2.0");
  });

  it("Uploads a fake PNG image, make a Media block and checks that the image is shown", () => {
    let test_fname = "test_image.png";
    cy.createTestPNG(test_fname);
    cy.uploadFileViaAPI("editable_sample", test_fname);

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.addBlockFromTopDropdown("Media").within(() => {
      cy.findByText("Select a file").should("exist");
      cy.get("select.file-select-dropdown").select(test_fname);
    });

    // Check that the img with id "media-block-img" is present
    cy.get('img[data-testid="media-block-img"]').should("exist");
  });

  it("Uploads a fake SVG, creates a Media block, and verifies sanitization", () => {
    let test_fname = "test_image.svg";
    cy.createTestSVG(test_fname);
    cy.uploadFileViaAPI("editable_sample", test_fname);

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.addBlockFromTopDropdown("Media").within(() => {
      cy.findByText("Select a file").should("exist");
      cy.get("select.file-select-dropdown").select(test_fname);
    });

    // Check that the SVG is displayed
    cy.get(".svg-wrapper").should("exist");
    cy.get('[data-testid="test-svg"]').should("exist");
    cy.get('[data-testid="test-circle"]').should("exist");

    // Verify that malicious content has been stripped
    cy.get(".svg-content").within(() => {
      // Script tags should be removed
      cy.get("script").should("not.exist");
      // Event handlers should be removed (check that rect exists but without onclick)
      cy.get("rect").should("exist").and("not.have.attr", "onclick");
      cy.get("rect").should("not.have.attr", "onerror");
    });
  });

  it("Uploads an Raman data file, makes a Raman block and checks that the plot is shown", () => {
    cy.uploadFileViaAPI("editable_sample", "example_data/raman/labspec_raman_example.txt");

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.addBlockFromTopDropdown("Raman spectroscopy").within(() => {
      cy.findByText("Select a file").should("exist");
      cy.get("select.file-select-dropdown").select("example_data_raman_labspec_raman_example.txt");
    });
    cy.contains("label", "X axis").should("exist");
    cy.contains("label", "Y axis").should("exist");
  });

  it("Tests the bottom 'Add a block' button without files", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.scrollTo("bottom");

    cy.get("#bottomAddBlockDropdown").should("exist");
    cy.get("#bottomAddBlockDropdown").click();
    cy.get('[data-testid="add-block-dropdown-bottom"]').should("be.visible");

    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("All block types").should("exist");

    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("Comment").click();

    cy.wait(500);
    cy.get(".data-block").should("exist");
  });

  it("Tests the bottom 'Add a block' button with suggested blocks", () => {
    cy.uploadFileViaAPI("editable_sample", "example_data/XRD/example_bmb.xye");

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.scrollTo("bottom");

    cy.get("#bottomAddBlockDropdown").click();
    cy.get('[data-testid="add-block-dropdown-bottom"]').should("be.visible");

    // Should show suggested header
    cy.get('[data-testid="add-block-dropdown-bottom"]')
      .contains("Suggested based on your files")
      .should("exist");

    // Check that XRD is in the suggested section (appears before the divider)
    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("Powder XRD").should("exist");

    // Should also show "All block types" header
    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("All block types").should("exist");
  });

  it("Creates a block from the bottom dropdown suggested section", () => {
    cy.uploadFileViaAPI("editable_sample", "example_data/raman/labspec_raman_example.txt");

    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.scrollTo("bottom");

    cy.get("#bottomAddBlockDropdown").click();

    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("Raman spectroscopy").click();

    cy.wait(1000);
    cy.get(".data-block").should("exist");
    cy.findAllByText("Select a file").should("exist");
  });

  it("Verifies bottom and top 'Add a block' dropdowns work independently", () => {
    cy.get('[data-testid="search-input"]').type("editable_sample");
    cy.findByText("editable_sample").click();

    cy.get("#navbarDropdown").click();
    cy.get('[data-testid="add-block-dropdown"]').should("be.visible");

    cy.scrollTo("bottom");

    cy.get("#bottomAddBlockDropdown").click();
    cy.get('[data-testid="add-block-dropdown-bottom"]').should("be.visible");

    cy.get('[data-testid="add-block-dropdown-bottom"]').contains("Comment").click();

    cy.wait(500);
    cy.get('[data-testid="add-block-dropdown-bottom"]').should("not.be.visible");
  });

  it("Only allows adding blocks once the item has loaded", () => {
    cy.createSample("slow_loading_sample");
    // Slow down loading the item, so that the page is used before it has loaded
    cy.intercept({ method: "GET", url: /get-item-data/ }, (req) => {
      req.on("response", (res) => res.setDelay(3000));
    });
    cy.get('[data-testid="search-input"]').type("slow_loading_sample");
    cy.findByText("slow_loading_sample").click();

    cy.get('[data-testid="add-block-button-top"]').should("have.class", "disabled");
    cy.get('[data-testid="add-block-button-top"]')
      .parent()
      .should("have.attr", "title", "Loading the item…");

    // Blocks chosen as soon as possible were previously lost, as they were picked
    // before the item had loaded; now the clicks wait for the dropdown to be enabled
    cy.get('[data-testid="add-block-button-top"]').click();
    cy.get('[data-testid="add-block-dropdown"]').contains("Comment").click();
    cy.get('[data-testid="add-block-button-top"]').click();
    cy.get('[data-testid="add-block-dropdown"]').contains("Comment").click();
    cy.get('.datablock-header [aria-label="updateBlock"]').should("have.length", 2);
  });
});
