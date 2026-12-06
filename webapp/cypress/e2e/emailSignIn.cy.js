// This file was edited with the assistance of an AI model and requires human review from the contributor.
// E2E coverage for the page that emailed sign-in links open (`/login/confirm#token=...`): it
// only signs in once the button is clicked, and never sends the browser to the API itself.
// Real emailed links only work in the browser that requested them, which these tests cannot
// do without an SMTP server; they use the test-user tokens minted by `dev.seed-e2e-users`
// instead, which the API (in testing mode) accepts from any browser.

const API_URL = Cypress.config("apiUrl");
const email = "test-user@datalab.test";

describe("Email sign-in confirmation page", () => {
  beforeEach(() => {
    cy.clearAllCookies();
  });

  it("signs in only after the button is clicked, and removes the token from the URL", () => {
    cy.task("e2eLoginTokens", null, { timeout: 120000 }).then((tokens) => {
      cy.intercept("POST", `${API_URL}/login/email`).as("redeem");
      cy.visit(`/login/confirm#token=${tokens[email]}`);

      cy.location("hash").should("eq", "");
      cy.get("[data-testid=email-sign-in-other-browser]").should("be.visible");
      // Merely opening the page (as a link scanner would) does not sign in
      cy.request({ url: `${API_URL}/get-current-user/`, failOnStatusCode: false })
        .its("status")
        .should("eq", 401);

      cy.get("[data-testid=email-sign-in-button]").click();
      cy.wait("@redeem").its("response.statusCode").should("eq", 200);
      cy.location("pathname").should("not.include", "/login");
      cy.request(`${API_URL}/get-current-user/`).its("body.display_name").should("eq", email);
    });
  });

  it("shows the API's error for an invalid link", () => {
    cy.visit("/login/confirm#token=not-a-real-token");
    cy.get("[data-testid=email-sign-in-button]").click();
    cy.get("[data-testid=email-sign-in-error]").should("contain", "please request a new one");
    cy.location("pathname").should("eq", "/login/confirm");
  });

  it("sends links from older emails (`?token=` on any page) to the confirmation page", () => {
    cy.visit("/samples?token=legacy-token");
    cy.location("pathname").should("eq", "/login/confirm");
    cy.location("search").should("eq", "");
    cy.get("[data-testid=email-sign-in-button]").click();
    cy.get("[data-testid=email-sign-in-error]").should("contain", "please request a new one");
  });

  it("explains that an incomplete link cannot be used", () => {
    cy.visit("/login/confirm");
    cy.get("[data-testid=email-sign-in-error]").should("contain", "incomplete");
  });
});
