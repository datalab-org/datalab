import DOIInput from "@/components/DOIInput.vue";
import { extractDOI } from "@/crossref.js";

const person = (given, family) => ({ given, family });
const work = (n, score, citations, author = []) => ({
  DOI: `10.1000/${n}`,
  title: [`Paper ${n}`],
  score,
  "is-referenced-by-count": citations,
  author,
});
const WORKS = [
  work("A", 30, 5, [person("Jane", "Smith"), person("Clare", "Jones")]),
  work("B", 20, 900, [person("J.", "Smith")]),
  work("C", 19, 40, [person("C. P.", "Jones"), person("Jane", "Smith")]),
  // a first initial must not stand in for the family name
  work("D", 18, 9999, [person("S.", "Brown"), person("J.", "Brown")]),
];

function mountDOIInput(props = {}) {
  const onUpdate = cy.stub().as("onUpdate");
  return cy
    .mount(DOIInput, { props: { "onUpdate:modelValue": onUpdate, ...props } })
    .then(({ wrapper }) => {
      // behave like `v-model`, so that what is typed or picked stays in the input
      onUpdate.callsFake((value) => wrapper.setProps({ modelValue: value }));
    });
}

// the titles of the suggestions, in the order listed
const titles = () =>
  cy.get(".dropdown-item span").then(($els) => [...$els].map((el) => el.textContent));

describe("DOIInput", () => {
  beforeEach(() => {
    cy.intercept("GET", "https://api.crossref.org/works?*", {
      body: { message: { items: WORKS } },
    }).as("search");
    cy.intercept("GET", "https://api.crossref.org/works/*", {
      body: {
        message: {
          ...WORKS[0],
          title: [
            "Li<sub>x</sub>CoO<sub>2</sub>\n (0&lt;x&lt;1) <script>window.injected = 1</script>",
          ],
          "container-title": ["J. Examples"],
          issued: { "date-parts": [[2021]] },
        },
      },
    }).as("lookup");
  });

  it("keeps free text, without searching below three characters", () => {
    mountDOIInput();
    cy.get("input").type("ab");
    cy.get("@onUpdate").should("have.been.calledWith", "ab");
    cy.wait(400); // eslint-disable-line cypress/no-unnecessary-waiting
    cy.get("@search.all").should("have.length", 0);
  });

  it("sends one debounced search for publications, ranked by relevance and citations", () => {
    mountDOIInput();
    cy.get("input").type("paper");
    cy.wait("@search").then(({ request }) => {
      expect(request.query["query.bibliographic"]).to.equal("paper");
      expect(request.query.rows).to.equal("100");
      expect(request.query.filter).to.include("type:journal-article").and.not.include("dataset");
    });
    cy.get("@search.all").should("have.length", 1);
    // A is much the best match, so stays first; the weaker matches are then
    // ordered by their citations as well (D is cited far more than C)
    titles().should("deep.equal", ["Paper A", "Paper B", "Paper D", "Paper C"]);
    cy.contains(".dropdown-item", "Paper B").should("contain.text", "Smith · cited by 900");
  });

  it("stores the DOI of a clicked suggestion", () => {
    mountDOIInput();
    cy.get("input").type("paper");
    cy.contains(".dropdown-item", "Paper C").click();
    cy.get("input").should("have.value", "10.1000/C");
    cy.get(".dropdown-menu").should("not.exist");
  });

  it("routes field prefixes to Crossref field queries and filters", () => {
    mountDOIInput();
    cy.get("input").type('title:cathodes journal:"nature energy" year:1980-1990 perovskite');
    cy.wait("@search").then(({ request }) => {
      expect(request.query["query.title"]).to.equal("cathodes");
      expect(request.query["query.container-title"]).to.equal("nature energy");
      expect(request.query["query.bibliographic"]).to.equal("perovskite");
      expect(request.query.filter).to.include("from-pub-date:1980,until-pub-date:1990");
    });
  });

  it("sorts an author-only search by citations, from a larger pool", () => {
    mountDOIInput();
    cy.get("input").type("author:Smith");
    cy.wait("@search").its("request.query").should("include", { rows: "500" });
    titles().should("deep.equal", ["Paper B", "Paper C", "Paper A"]);
  });

  it("requires every author: name to match one author, in any order", () => {
    mountDOIInput();
    // curly quotes, as substituted by some browsers, are treated as plain ones
    cy.get("input").type("author:Smith author:“Clare Jones”");
    cy.wait("@search").its("request.query").should("include", {
      "query.author": "Smith Clare Jones",
    });
    titles().should("deep.equal", ["Paper C", "Paper A"]);
  });

  it("looks up a DOI directly", () => {
    mountDOIInput();
    cy.get("input").type("https://doi.org/10.1000/A");
    cy.wait("@lookup")
      .its("request.url")
      .should("match", /\/works\/10\.1000%2FA$/);
    cy.get(".dropdown-item")
      .should("have.length", 1)
      .and("contain.text", "Smith & Jones · J. Examples · 2021 · cited by 5");
    // markup in titles is reduced to its text, and nothing in it is run
    cy.get(".dropdown-item span").should("have.text", "LixCoO2 (0<x<1) window.injected = 1");
    cy.window().its("injected").should("be.undefined");
  });

  it("resolves DOIs that Crossref does not hold through doi.org", () => {
    cy.intercept("GET", "https://api.crossref.org/works/*", { statusCode: 404 });
    cy.intercept("GET", "https://doi.org/**", (req) => {
      expect(req.headers.accept).to.include("application/vnd.citationstyles.csl+json");
      req.reply({
        DOI: "10.48550/ARXIV.1706.03762",
        title: "Attention Is All You Need",
        author: [person("Ashish", "Vaswani")],
        issued: { "date-parts": [[2017]] },
        publisher: "arXiv",
      });
    }).as("resolver");
    mountDOIInput();
    cy.get("input").type("https://arxiv.org/abs/1706.03762v7");
    cy.wait("@resolver").its("request.url").should("include", "/10.48550/arXiv.1706.03762");
    cy.contains(".dropdown-item", "Vaswani · arXiv · 2017").click();
    cy.get("input").should("have.value", "10.48550/arXiv.1706.03762");
  });

  it("reports no match for an unregistered DOI, and failed searches", () => {
    cy.intercept("GET", "https://api.crossref.org/works/*", { statusCode: 404 });
    cy.intercept("GET", "https://doi.org/**", { statusCode: 404 });
    cy.intercept("GET", "https://api.crossref.org/works?*", { statusCode: 500 });
    mountDOIInput();
    cy.get("input").type("10.9999/unknown");
    cy.contains(".dropdown-menu", "No matches");
    cy.get("input").clear();
    cy.get("input").type("paper");
    cy.contains(".dropdown-menu", "Crossref search failed");
    cy.get("input").should("have.value", "paper");
  });

  it("keeps typing, spaces included, while the mouse rests on a suggestion", () => {
    mountDOIInput();
    cy.get("input").type("author:smith");
    cy.get(".dropdown-item").first().trigger("mouseover");
    cy.get("input").type(" paper{enter}");
    cy.get("input").should("have.value", "author:smith paper");
  });

  it("picks a suggestion with the arrow keys and Enter", () => {
    mountDOIInput();
    cy.get("input").type("author:smith");
    cy.get(".dropdown-item").should("have.length", 3);
    cy.get("input").type("{downarrow}{downarrow}");
    cy.get(".dropdown-item.active").should("contain.text", "Paper C");
    cy.get("input").type("{enter}");
    cy.get("input").should("have.value", "10.1000/C");
  });
});

it("extractDOI reads DOIs, doi.org links and arXiv identifiers, but not other text", () => {
  const DOI = "10.1021/jacs.7b08891";
  [DOI, `doi:${DOI}`, `DOI: ${DOI}`, `https://doi.org/${DOI}`, `dx.doi.org/${DOI}`].forEach(
    (text) => expect(extractDOI(text)).to.equal(DOI),
  );
  ["arXiv:1706.03762", "https://arxiv.org/abs/1706.03762v7"].forEach((text) =>
    expect(extractDOI(text)).to.equal("10.48550/arXiv.1706.03762"),
  );
  ["", "perovskite solar", `see ${DOI} for details`, "author:smith"].forEach((text) =>
    expect(extractDOI(text)).to.equal(null),
  );
});
