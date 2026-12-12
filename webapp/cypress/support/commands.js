// ***********************************************
// This example commands.js shows you how to
// create various custom commands and overwrite
// existing commands.
//
// For more comprehensive examples of custom
// commands please read more here:
// https://on.cypress.io/custom-commands
// ***********************************************
//
//
// -- This is a parent command --
// Cypress.Commands.add("login", (email, password) => { ... })
//
//
// -- This is a child command --
// Cypress.Commands.add("drag", { prevSubject: 'element'}, (subject, options) => { ... })
//
//
// -- This is a dual command --
// Cypress.Commands.add("dismiss", { prevSubject: 'optional'}, (subject, options) => { ... })
//
//
// -- This will overwrite an existing command --
// Cypress.Commands.overwrite("visit", (originalFn, url, options) => { ... })

import "@testing-library/cypress/add-commands";

// Alternatively you can use CommonJS syntax:
// require('./commands')
// Items created without an explicit date are dated when they are created, which may have been
// on the previous (UTC) day if the test runs across midnight, so accept either date. This is
// evaluated when each check runs, rather than once when the spec file is loaded.
function recentDatesPattern() {
  const now = Date.now();
  const dates = [now, now - 24 * 60 * 60 * 1000].map((t) => new Date(t).toISOString().slice(0, 10));
  return new RegExp(dates.join("|"));
}
const API_URL = Cypress.config("apiUrl");

Cypress.Commands.add(
  "createSample",
  (item_id, name = null, date = null, generate_id_automatically = false) => {
    cy.findByText("Add an item").click();
    cy.get('[data-testid="create-item-form"]').within(() => {
      cy.findByText("Add new item").should("exist");
      cy.findByLabelText("ID:").type(item_id);
      cy.findByLabelText("Name:").clear();
      if (name) {
        cy.findByLabelText("Name:").type(name);
      }
      if (date) {
        cy.findByLabelText("Date Created:").type(date);
      }
      if (generate_id_automatically) {
        cy.findByLabelText("generate automatically").click();
      }
      cy.findByText("Submit").click();
    });
  },
);

Cypress.Commands.add("verifySample", (item_id, name = null, date = null) => {
  cy.get("[data-testid=sample-table]")
    .contains(new RegExp(`^\\s*${item_id}\\s*$`))
    .parents("tr")
    .within(() => {
      if (date) {
        cy.contains(date.slice(0, 8));
      } else {
        cy.contains(recentDatesPattern());
      }
      if (name) {
        cy.contains(name);
      }
    });
});

Cypress.Commands.add("selectItemCheckbox", (type, item_id) => {
  cy.get(`[data-testid=${type}-table]`)
    .contains(new RegExp("^" + item_id + "$", "g"))
    .parents("tr")
    .find("input[type='checkbox']")
    .click();
});

Cypress.Commands.add("deleteItems", (type, items_id) => {
  cy.log("search for and delete: " + items_id);
  items_id.forEach((item_id) => {
    cy.selectItemCheckbox(type, item_id);
  });

  cy.get('[data-testid="selected-dropdown"]').click();
  cy.get('[data-testid="delete-selected-button"]').click();

  cy.findByText("Confirm Deletion").should("exist");
  cy.get('[data-testid="dialog-modal-confirm-button"]').click();

  items_id.forEach((item_id) => {
    cy.get(`[data-testid=${type}-table]`)
      .contains(new RegExp("^" + item_id + "$", "g"))
      .should("not.exist");
  });
});

Cypress.Commands.add("deleteCollectionViaAPI", (collection_id) => {
  cy.log("search for and delete: " + collection_id);
  cy.request({
    method: "DELETE",
    url: API_URL + "/collections/" + collection_id,
    failOnStatusCode: false,
  });
});

Cypress.Commands.add("deleteSampleViaAPI", (item_id) => {
  cy.log("search for and delete: " + item_id);
  cy.request({
    method: "POST",
    url: API_URL + "/delete-sample/",
    body: { item_id: item_id },
    failOnStatusCode: false,
  });
});

Cypress.Commands.add("createTagViaAPI", (data) => {
  // data: { name, description?, color?, scope?, owner? }. `scope` defaults to "user"
  // (a user-defined tag owned by the logged-in user); pass scope: "global" (as an
  // admin) for a tag every user can use, or scope: "group" with `owner` set to a group's
  // immutable_id (as an admin or a manager of that group). Returns the new tag's id.
  return cy
    .request({
      method: "PUT",
      url: API_URL + "/tags",
      body: { data },
      failOnStatusCode: false,
    })
    .then((response) => response.body?.data?.immutable_id ?? null);
});

Cypress.Commands.add("deleteTagByNameViaAPI", (name) => {
  // Best-effort cleanup: delete every tag with this name (requires admin auth).
  cy.request({ method: "GET", url: API_URL + "/tags", failOnStatusCode: false }).then(
    (response) => {
      const tags = response.body?.data ?? [];
      tags
        .filter((tag) => tag.name === name)
        .forEach((tag) => {
          cy.request({
            method: "DELETE",
            url: API_URL + "/tags/" + tag.immutable_id,
            failOnStatusCode: false,
          });
        });
    },
  );
});

Cypress.Commands.add("getCurrentUserIdViaAPI", () => {
  // The immutable_id of the logged-in user.
  return cy
    .request({ method: "GET", url: API_URL + "/get-current-user/" })
    .then((response) => response.body.immutable_id);
});

Cypress.Commands.add("createGroupViaAPI", (data) => {
  // data: { group_id, display_name, description?, managers? } (managers: user immutable_ids).
  // Requires admin auth. Returns the new group's immutable_id.
  return cy
    .request({ method: "PUT", url: API_URL + "/groups", body: data })
    .then((response) => response.body.group_immutable_id);
});

Cypress.Commands.add("deleteGroupByGroupIdViaAPI", (groupId) => {
  // Best-effort cleanup: delete the group with this (human-readable) group_id, which also
  // deletes its tags. Requires admin auth.
  cy.request({ method: "GET", url: API_URL + "/groups", failOnStatusCode: false }).then(
    (response) => {
      const groups = response.body?.data ?? [];
      groups
        .filter((group) => group.group_id === groupId)
        .forEach((group) => {
          cy.request({
            method: "DELETE",
            url: API_URL + "/groups/" + (group.immutable_id || group._id),
            failOnStatusCode: false,
          });
        });
    },
  );
});

Cypress.Commands.add("uploadFileViaAPI", (itemId, path) => {
  cy.log("Upload a test file via the API: " + path);
  cy.fixture(path, "binary")
    .then(Cypress.Blob.binaryStringToBlob)
    .then((blob) => {
      const formData = new FormData();
      formData.append("relativePath", "null");
      formData.append("name", path);
      formData.append("type", "application/octet-stream");
      formData.append("size", blob.size.toString());
      formData.append("item_id", itemId);
      formData.append("replace_file", "null");
      formData.append("files[]", blob, path);

      return cy.request({
        method: "POST",
        url: API_URL + "/upload-file/",
        body: formData,
        headers: { "Content-Type": "multipart/form-data" },
        form: false,
      });
    });
});

Cypress.Commands.add("searchAndSelectItem", (search_text, selector, clickPlus = false) => {
  // searches in the dropdown for the first real item with the given name, looking for a badge
  // if clickPlus, then also click the add row button before looking for the search bar
  if (clickPlus) {
    cy.get("#synthesis-information svg.add-row-button").click();
  }
  cy.get(selector).first().type(search_text);
  cy.get(".vs__dropdown-menu").contains(".badge", search_text).click();
});

Cypress.Commands.add("createEquipment", (item_id, name = null, date = null) => {
  cy.get('[data-testid="add-equipment-button"]').click();

  cy.get('[data-testid="create-equipment-form"]').within(() => {
    cy.findByText("Add equipment").should("exist");
    cy.findByLabelText("Name:").clear();
    cy.findByLabelText("ID:").type(item_id);
    if (name) {
      cy.findByLabelText("Name:").type(name);
    }
    if (date) {
      cy.findByLabelText("Date Created:").type(date);
    }
    cy.findByText("Submit").click();
  });
});

Cypress.Commands.add("verifyEquipment", (item_id, name = null, date = null, location = null) => {
  cy.get("[data-testid=equipment-table]")
    .contains(new RegExp(`^\\s*${item_id}\\s*$`))
    .parents("tr")
    .within(() => {
      if (date) {
        cy.contains(date.slice(0, 8));
      } else {
        cy.contains(recentDatesPattern());
      }
      if (name) {
        cy.contains(name);
      }
      if (location) {
        cy.contains(location);
      }
    });
});

Cypress.Commands.add("removeAllTestSamples", (item_ids, check_sample_table) => {
  // as contains matches greedily, if any IDs have matching substrings they must be added in the appropriate order
  item_ids = item_ids || [
    "editable_sample",
    "component1",
    "component2",
    "testAcopy",
    "component1",
    "component2",
    "component3",
    "component4",
    "testBcopy_copy",
    "testBcopy",
    "testB",
    "testA",
    "sdlkfjs",
    "w343t",
    "dfow4_112",
    "122.rwre",
    "56oer09gser9sdfd0s9dr333e",
    "12345678910",
    "test1",
    "test2",
    "test3",
    "test4",
    "7",
    "XX",
    "yyy",
    "test102_unique",
    "test103_unique",
    "test101_unique2",
    "test101_unique",
    "component1",
    "component2",
    "component3",
    "component4",
    "baseA_copy",
    "baseB_copy2",
    "baseB_copy",
    "test101",
    "test102",
    "test103",
    "test104",
    "test_1",
    "test_2",
    "test_3",
    "test_4",
    "test_5",
    "test_6",
    "test_7",
    "test1",
    "test2",
    "test3",
    "test4",
    "baseA",
    "baseB",
    "testA",
    "testB",
    "testC",
  ];
  item_ids.forEach((item_id) => {
    cy.deleteSampleViaAPI(item_id);
  });
  if (check_sample_table) {
    cy.visit("/").then(() => {
      cy.get("[data-testid=sample-table] > tbody > tr").should("have.length", 0);
    });
  }
});

Cypress.Commands.add("createTestPNG", (fname) => {
  const canvas = document.createElement("canvas");
  canvas.width = 100;
  canvas.height = 100;

  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "#ff0000";
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  const base64 = canvas.toDataURL("image/png").split(",")[1];
  const filePath = `cypress/fixtures/${fname}`;

  return cy.writeFile(filePath, base64, "base64").then(() => {});
});

Cypress.Commands.add("createTestSVG", (fname) => {
  // Create an SVG with malicious content that should be stripped by DOMPurify
  const svgContent = `<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" data-testid="test-svg">
  <!-- This script should be stripped by DOMPurify -->
  <script type="text/javascript">
    alert('XSS Attack!');
    console.log('This script should not execute');
  </script>

  <!-- Event handlers should also be stripped -->
  <rect x="10" y="10" width="80" height="80" fill="blue" onclick="alert('onclick XSS')" onerror="alert('onerror XSS')" />

  <!-- Valid SVG content that should remain -->
  <circle cx="100" cy="100" r="50" fill="red" data-testid="test-circle" />
  <text x="100" y="180" text-anchor="middle" fill="black">Test SVG</text>
</svg>`;

  const filePath = `cypress/fixtures/${fname}`;
  return cy.writeFile(filePath, svgContent).then(() => {});
});

Cypress.Commands.add("removeAllTestCollections", (collection_ids, check_collection_table) => {
  collection_ids.forEach((collection_id) => {
    cy.deleteCollectionViaAPI(collection_id);
  });

  if (check_collection_table) {
    cy.visit("/collections").then(() => {
      // The test ID of the collection table is still 'sample table'
      cy.get("[data-testid=sample-table] > tbody > tr").should("have.length", 0);
    });
  }
});

// Creates a collection via the "Create new collection" modal. Assumes the
// caller is already on the /collections page.
Cypress.Commands.add("createCollection", (collection_id, title = null) => {
  cy.get('[data-testid="add-collection-button"]').click();
  cy.get("#collection-id").type(collection_id);
  if (title) {
    cy.get("#title").type(title);
  }
  cy.get(".modal-footer input[type=submit]:visible").click();
});

Cypress.Commands.add("createStartingMaterial", (item_id, name = null, date = null) => {
  cy.findByText("Add a starting material").click();

  cy.get('[data-testid="create-item-form"]').within(() => {
    cy.findByText("Add new item").should("exist");
    cy.findByLabelText("ID:").type(item_id);
    if (name) {
      cy.findByLabelText("Name:").type(name);
    }
    if (date) {
      cy.findByLabelText("Date Created:").type(date);
    }
    cy.findByText("Submit").click();
  });
});

Cypress.Commands.add("verifyStartingMaterial", (item_id, name = null, date = null) => {
  cy.get("[data-testid=starting_materials-table]")
    .contains(new RegExp(`^\\s*${item_id}\\s*$`))
    .parents("tr")
    .within(() => {
      if (date) {
        cy.contains(date.slice(0, 8));
      } else {
        cy.contains(recentDatesPattern());
      }
      if (name) {
        cy.contains(name);
      }
    });
});

Cypress.Commands.add("expandIfCollapsed", (selector) => {
  cy.get(selector)
    .find("[data-testid=collapse-arrow]")
    .parents(".datablock-header")
    .then(($header) => {
      if (!$header.hasClass("expanded")) {
        cy.wrap($header).find("[data-testid=collapse-arrow]").click();
      }
    });
});

/**
 * Login as one of the e2e test users (see `E2E_TEST_USERS` in `pydatalab/tasks.py`), using a
 * login token minted by `invoke dev.seed-e2e-users`; the API must be running in testing mode.
 * @param {string} email - Email address of the test user (default: test-user@datalab.test)
 */
Cypress.Commands.add("loginViaTestMagicLink", (email = "test-user@datalab.test") => {
  cy.task("e2eLoginTokens", null, { timeout: 120000 }).then((tokens) => {
    const token = tokens[email];
    if (!token) {
      throw new Error(
        `No login token for ${email}; is it in E2E_TEST_USERS in pydatalab/tasks.py?`,
      );
    }
    cy.request({
      method: "GET",
      url: API_URL + `/login/email?token=${token}`,
      followRedirect: false,
      failOnStatusCode: false,
    }).then((response) => {
      if (response.status >= 400) {
        throw new Error(
          `Login as ${email} failed (${response.status}): ${JSON.stringify(response.body)}. ` +
            "Is the API in testing mode, and using the same database and secret key as " +
            "`invoke dev.seed-e2e-users` (i.e., the settings in pydatalab/.env)?",
        );
      }
    });
  });
});

Cypress.Commands.add("logout", () => {
  cy.visit("/logout");
});

Cypress.Commands.add("deleteSample", (item_id) => {
  cy.get('[data-testid="search-input"]').clear();
  cy.get('[data-testid="search-input"]').type(item_id);
  cy.selectItemCheckbox("sample", item_id);
  cy.get('[data-testid="selected-dropdown"]').click();
  cy.get('[data-testid="delete-selected-button"]').click();
  cy.findByText("Confirm Deletion").should("exist");
  cy.get('[data-testid="dialog-modal-confirm-button"]').click();
  cy.get("[data-testid=sample-table]")
    .contains(new RegExp("^" + item_id + "$", "g"))
    .should("not.exist");
  cy.get('[data-testid="search-input"]').clear();
});

/**
 * Get a map of column header text to column index for DataTable tests
 * @param {Object} columnMap - Optional mapping of custom keys to column labels for unnamed columns
 * @returns {Cypress.Chainable<Object>} Object mapping column header text (and custom keys) to index
 * @example
 * // Basic usage - only maps named columns
 * cy.getColumnIndices().then((columnIndices) => {
 *   cy.get("td").eq(columnIndices["Name"]).should("contain.text", "Sample 1");
 * });
 *
 * // With custom keys for unnamed columns
 * cy.getColumnIndices({ checkbox: 0, barcode: 3, nblocks: 8 }).then((columnIndices) => {
 *   cy.get("td").eq(columnIndices["barcode"]).should("exist");
 * });
 */
Cypress.Commands.add("getColumnIndices", (columnMap = {}) => {
  const columnIndices = { ...columnMap };
  return cy
    .get(".p-datatable-column-header-content")
    .each((header, index) => {
      const headerText = header.text().trim();
      if (headerText) {
        columnIndices[headerText] = index;
      }
    })
    .then(() => columnIndices);
});

/**
 * Get the index of the DataTable column whose header shows the given FontAwesome icon.
 * For icon-only headers (e.g. blocks, files) that `getColumnIndices` cannot find by name.
 * @param {string} icon - The icon name, e.g. "cubes" for the `fa-cubes` icon
 * @returns {Cypress.Chainable<number>} The column index, or -1 if no header shows the icon
 * @example
 * cy.getIconColumnIndex("cubes").then((index) => {
 *   cy.get("tr>td").eq(index).should("be.empty");
 * });
 */
Cypress.Commands.add("getIconColumnIndex", (icon) => {
  return cy
    .get(".p-datatable-thead th")
    .then(($headers) => $headers.toArray().findIndex((th) => th.querySelector(`.fa-${icon}`)));
});

/**
 * Add a block to the current item via the top "Add a block" dropdown and yield
 * that block, identified by the ID the API hands back. Callers can then scope
 * their assertions to the new block rather than indexing across every block on
 * the item: each block renders its contents (file selects included) once its own
 * data has loaded, so the global ordering of those elements is racy.
 * @param {string} blockName - Label of the block type in the dropdown, e.g. "Media"
 * @returns {Cypress.Chainable<JQuery<HTMLElement>>} The new `.data-block` element
 * @example
 * cy.addBlockFromTopDropdown("Media").within(() => {
 *   cy.get("select.file-select-dropdown").select("test_image.png");
 * });
 */
Cypress.Commands.add("addBlockFromTopDropdown", (blockName) => {
  cy.intercept("POST", "**/add-data-block/").as("addDataBlock");
  cy.get('[data-testid="add-block-button-top"]').click();
  cy.get('[data-testid="add-block-dropdown"]').contains(blockName).click();
  return cy.wait("@addDataBlock").then((interception) => {
    // The block element carries the block ID as its DOM id, which may start with
    // a digit, so match on the attribute rather than with an `#id` selector.
    const blockId = interception.response.body.new_block_obj.block_id;
    return cy.get(`[id="${blockId}"]`);
  });
});
