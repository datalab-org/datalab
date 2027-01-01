// This file was edited with the assistance of an AI model and requires human review from the contributor.
// E2E coverage for accounts that have not yet been approved by an admin: the web app should
// explain why there is nothing to see, except on items shared with an access token (`at`).

const API_URL = Cypress.config("apiUrl");
const item_id = "awaiting_approval_token_sample";

let refcode;
let accessToken;

function deleteSample() {
  cy.request({
    method: "POST",
    url: API_URL + "/delete-sample/",
    body: { item_id },
    failOnStatusCode: false,
  });
}

function visitAsUnverified(url) {
  // The real account is active, so only its reported status is changed here; refusing the
  // requests themselves is covered by the server tests
  cy.intercept("GET", `${API_URL}/get-current-user/`, (req) => {
    req.continue((res) => {
      res.body.account_status = "unverified";
    });
  }).as("currentUser");
  cy.visit(url);
  cy.wait("@currentUser");
}

before(() => {
  cy.loginViaTestMagicLink("test-user@datalab.test");
  deleteSample();
  cy.request({
    method: "POST",
    url: API_URL + "/new-sample/",
    body: { new_sample_data: { type: "samples", item_id, name: "Sample for token access" } },
  }).then((response) => {
    refcode = response.body.sample_list_entry.refcode;
    cy.request({
      method: "POST",
      url: API_URL + `/items/${refcode}/issue-access-token`,
    }).then((tokenResponse) => {
      accessToken = tokenResponse.body.token;
    });
  });
});

after(() => {
  cy.loginViaTestMagicLink("test-user@datalab.test");
  deleteSample();
});

describe("Accounts awaiting approval", () => {
  beforeEach(() => {
    cy.loginViaTestMagicLink("test-user@datalab.test");
  });

  it("shows a notice in place of the page, and the page once approved", () => {
    visitAsUnverified("/samples");
    cy.findByTestId("awaiting-approval").contains("waiting to be approved");
    cy.get("#userDropdown").should("be.visible");
    cy.findByTestId("navbar-navigation").should("not.exist");
    cy.location("pathname").should("eq", "/samples");

    cy.intercept("GET", `${API_URL}/get-current-user/`, (req) => req.continue());
    cy.reload();
    cy.findByTestId("navbar-navigation").should("exist");
    cy.findByTestId("awaiting-approval").should("not.exist");
  });

  it("still shows items that are shared with an access token", () => {
    visitAsUnverified(`/items/${refcode}?at=${accessToken}`);
    cy.get(".navbar-brand-name").should("contain", item_id);
    cy.findByTestId("awaiting-approval").should("not.exist");
  });
});
