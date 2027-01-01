// This file was edited with the assistance of an AI model and requires human review from the contributor.
// Tests for the page that emailed links open, using the tokens of the test users.

const API_URL = Cypress.config("apiUrl");
const email = "test-user@datalab.test";
const otherEmail = "admin-user@datalab.test";

const currentUserName = () => cy.request(`${API_URL}/get-current-user/`).its("body.display_name");

describe("Email sign-in page", () => {
  it("only signs in once confirmed, and removes the token from the URL", () => {
    cy.task("e2eLoginTokens", null, { timeout: 120000 }).then((tokens) => {
      cy.visit(`/login/confirm#token=${tokens[email]}`);
      cy.contains(`Sign in as ${email}?`);
      cy.location("hash").should("eq", "");
      cy.request({ url: `${API_URL}/get-current-user/`, failOnStatusCode: false })
        .its("status")
        .should("eq", 401);

      cy.get("[data-testid=email-sign-in-button]").click();
      cy.get("[data-testid=sample-table]").should("exist");
      currentUserName().should("eq", email);
    });
  });

  it("asks before switching from another account, including for links to other pages", () => {
    cy.loginViaTestMagicLink(email);
    cy.task("e2eLoginTokens").then((tokens) => {
      // The format of links sent by older versions
      cy.visit(`/samples?token=${tokens[otherEmail]}`);
      cy.location("pathname").should("eq", "/login/confirm");
      cy.location("search").should("eq", "");
      cy.get("[data-testid=email-sign-in-other-user]")
        .should("contain", `You are signed in as ${email}`)
        .and("contain", `sign you in as ${otherEmail}`);
      cy.contains("a", "Stay signed in").should("have.attr", "href", "/");
      currentUserName().should("eq", email);

      cy.get("[data-testid=email-sign-in-button]").should("contain", "Switch account").click();
      cy.get("[data-testid=sample-table]").should("exist");
      currentUserName().should("eq", otherEmail);
    });
  });

  it("reports invalid links", () => {
    cy.visit("/login/confirm#token=not-a-token");
    cy.get("[data-testid=email-sign-in-error]").should("contain", "not valid");
    cy.get("[data-testid=email-sign-in-button]").should("not.exist");

    // Reads like a real token, but was not issued by the server
    const payload = btoa(JSON.stringify({ email, intent: "login" }));
    cy.visit(`/samples?token=a.${payload}.b`);
    cy.get("[data-testid=email-sign-in-button]").click();
    cy.get("[data-testid=email-sign-in-error]").should("contain", "please request a new one");
  });
});
