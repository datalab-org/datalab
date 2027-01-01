import QRScannerModal from "@/components/QRScannerModal.vue";
import { API_URL } from "@/resources.js";
import { checkScannedLink } from "@/scanned_links.js";
import { QrcodeCapture } from "vue-qrcode-reader";

describe("QRScannerModal", () => {
  function scan(...values) {
    cy.mount(QRScannerModal, {
      // There is no camera in the tests, so results are emitted by the image upload instead
      global: { stubs: { QrcodeStream: true } },
      props: { modelValue: true },
    }).then(({ wrapper }) => {
      wrapper.findComponent(QrcodeCapture).vm.$emit(
        "detect",
        values.map((rawValue) => ({ rawValue })),
      );
    });
    cy.get(".modal-body li").should("have.length", values.length);
  }

  [
    "https://purl.example.org/test:ABCDEF",
    "http://localhost:5001/items/test:ABCDEF?redirect-to-ui=true",
    // QR codes are often written in upper case, as this makes them smaller
    "HTTPS://PURL.EXAMPLE.ORG/TEST:ABCDEF",
  ].forEach((value) => {
    it(`links to ${value}`, () => {
      scan(value);
      cy.get(".modal-body li a").should("have.text", value).and("have.attr", "href", value);
    });
  });

  [
    "sample-1",
    "test:ABCDEF",
    "/items/test:ABCDEF",
    "javascript:void(0)",
    "JavaScript:void(0)",
    "java\nscript:void(0)",
    " javascript:void(0)",
    "data:text/html,test",
  ].forEach((value) => {
    it(`shows ${JSON.stringify(value)} as plain text`, () => {
      scan(value);
      cy.get(".modal-body li span").should("have.text", value);
      cy.get(".modal-body li a").should("not.exist");
    });
  });

  it("handles links and plain text in the same scan", () => {
    scan("sample-1", "https://purl.example.org/test:ABCDEF");
    cy.get(".modal-body li").eq(0).find("a").should("not.exist");
    cy.get(".modal-body li").eq(1).find("a").should("exist");
  });

  it("warns about links to other sites, but keeps them clickable", () => {
    scan("https://example.org/items/test:ABCDEF");
    cy.get("[data-testid=scanned-link-warning]").should("contain.text", "example.org");
    cy.get(".modal-body li a").should("exist");
  });

  it("names unexpected parameters", () => {
    scan(`${API_URL}/items/test:ABCDEF?at=abc&other=1`);
    cy.get("[data-testid=scanned-link-warning]").should("contain.text", "parameters: other.");
  });

  it("does not warn about normal links or plain text", () => {
    scan(`${API_URL}/items/test:ABCDEF?redirect-to-ui=true&at=abc`, "sample-1");
    cy.get("[data-testid=scanned-link-warning]").should("not.exist");
  });
});

describe("checkScannedLink", () => {
  const app = "https://datalab.example.org";
  const options = {
    appUrl: `${app}/`,
    apiUrl: "https://api.example.org/datalab",
    resolverUrl: "https://purl.example.org",
  };
  const warningFor = (text, extra = {}) => checkScannedLink(text, { ...options, ...extra }).warning;

  [
    `${app}/items/test:ABCDEF`,
    `${app}/items/test:ABCDEF?at=abc`,
    `${app}/items/test%3AABCDEF`,
    `${app}/edit/sample-1`,
    `${app}/collections/my_collection`,
    "https://api.example.org/datalab/items/test:ABCDEF?redirect-to-ui=true&at=abc",
    "https://purl.example.org/test:ABCDEF?at=abc",
    "HTTPS://PURL.EXAMPLE.ORG/TEST:ABCDEF",
  ].forEach((text) => {
    it(`accepts ${text}`, () => expect(warningFor(text)).to.equal(null));
  });

  [
    "https://example.com/items/test:ABCDEF",
    // Addresses that only look like the expected ones
    "https://purl.example.org.example.com/test:ABCDEF",
    "https://purl.example.org@example.com/test:ABCDEF",
    "https://user@purl.example.org/test:ABCDEF",
    "http://purl.example.org/test:ABCDEF",
    "https://purl.example.org:8443/test:ABCDEF",
    // Pages that are not entries
    "https://purl.example.org/",
    "https://api.example.org/datalab/logout",
    "https://api.example.org/datalab/login/email?token=abc",
    "https://api.example.org/datalab/items/../logout",
    "https://api.example.org/datalab/items/..%2Flogout",
    "https://api.example.org/datalab/items/%zz",
    `${app}/samples`,
  ].forEach((text) => {
    it(`does not recognise ${text}`, () =>
      expect(warningFor(text)).to.contain("not a link to an entry"));
  });

  it("reports each unexpected parameter once", () => {
    expect(warningFor(`${app}/items/test:ABCDEF?token=abc&at=abc&x=1&x=2`)).to.contain(
      "parameters: token, x.",
    );
  });

  it("only accepts resolver links if a resolver is set", () => {
    // `null` rather than `undefined`, which would use the setting of the app
    expect(warningFor("https://purl.example.org/test:ABCDEF", { resolverUrl: null })).to.contain(
      "not a link to an entry",
    );
  });
});
