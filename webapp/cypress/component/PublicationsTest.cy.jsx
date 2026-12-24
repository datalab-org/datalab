import PublicationSearch from "@/components/PublicationSearch.vue";
import PublicationsFormGroup from "@/components/PublicationsFormGroup.vue";
import { extractDOI } from "@/crossref.js";
import { DialogService } from "@/services/DialogService";
import { library } from "@fortawesome/fontawesome-svg-core";
import { faCaretDown } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome";

library.add(faCaretDown);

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

// the titles of the suggestions, in the order listed
const titles = () =>
  cy.get(".vs__dropdown-option span").then(($els) => [...$els].map((el) => el.textContent));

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
        volume: "12",
        page: "345-350",
      },
    },
  }).as("lookup");
});

describe("PublicationSearch", () => {
  beforeEach(() => {
    cy.mount(PublicationSearch, { props: { onSelect: cy.stub().as("onSelect") } });
  });

  it("does not search, or drop anything down, below three characters", () => {
    cy.get(".vs__dropdown-menu").should("not.exist");
    cy.get("input").type("ab");
    cy.get(".vs__dropdown-menu").should("not.exist");
    cy.wait(400); // eslint-disable-line cypress/no-unnecessary-waiting
    cy.get("@search.all").should("have.length", 0);
  });

  it("sends one debounced search for publications, ranked by relevance and citations", () => {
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
    cy.contains(".vs__dropdown-option", "Paper B").should("contain.text", "Smith · cited by 900");
  });

  it("emits the publication clicked, without its citation count, and clears the search", () => {
    cy.get("input").type("paper");
    cy.contains(".vs__dropdown-option", "Paper C").click();
    cy.get("@onSelect").should("have.been.calledOnceWith", {
      doi: "10.1000/C",
      title: "Paper C",
      authors: [person("C. P.", "Jones"), person("Jane", "Smith")],
      container_title: null,
      year: null,
      volume: null,
      issue: null,
      page: null,
      source: "Crossref",
    });
    cy.get("input").should("have.value", "");
    cy.get(".vs__dropdown-menu").should("not.exist");
  });

  it("routes field prefixes to Crossref field queries and filters", () => {
    cy.get("input").type('title:cathodes journal:"nature energy" year:1980-1990 perovskite');
    cy.wait("@search").then(({ request }) => {
      expect(request.query["query.title"]).to.equal("cathodes");
      expect(request.query["query.container-title"]).to.equal("nature energy");
      expect(request.query["query.bibliographic"]).to.equal("perovskite");
      expect(request.query.filter).to.include("from-pub-date:1980,until-pub-date:1990");
    });
  });

  it("sorts an author-only search by citations, from a larger pool", () => {
    cy.get("input").type("author:Smith");
    cy.wait("@search").its("request.query").should("include", { rows: "500" });
    titles().should("deep.equal", ["Paper B", "Paper C", "Paper A"]);
  });

  it("requires every author: name to match one author, in any order", () => {
    // curly quotes, as substituted by some browsers, are treated as plain ones
    cy.get("input").type("author:Smith author:“Clare Jones”");
    cy.wait("@search").its("request.query").should("include", {
      "query.author": "Smith Clare Jones",
    });
    titles().should("deep.equal", ["Paper C", "Paper A"]);
  });

  it("looks up a DOI directly, reducing markup in its title to text", () => {
    cy.get("input").type("https://doi.org/10.1000/A");
    cy.wait("@lookup")
      .its("request.url")
      .should("match", /\/works\/10\.1000%2FA$/);
    cy.get(".vs__dropdown-option")
      .should("have.length", 1)
      .and("contain.text", "Smith & Jones · J. Examples · 2021 · cited by 5");
    cy.get(".vs__dropdown-option span").should("have.text", "LixCoO2 (0<x<1) window.injected = 1");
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
    cy.get("input").type("https://arxiv.org/abs/1706.03762v7");
    cy.wait("@resolver").its("request.url").should("include", "/10.48550/arXiv.1706.03762");
    cy.contains(".vs__dropdown-option", "Vaswani · arXiv · 2017").click();
    cy.get("@onSelect")
      .its("firstCall.args.0")
      .should("include", { doi: "10.48550/arXiv.1706.03762", source: "doi.org" });
  });

  it("reports no match for an unregistered DOI, and failed searches", () => {
    cy.intercept("GET", "https://api.crossref.org/works/*", { statusCode: 404 });
    cy.intercept("GET", "https://doi.org/**", { statusCode: 404 });
    cy.intercept("GET", "https://api.crossref.org/works?*", { statusCode: 500 });
    cy.get("input").type("10.9999/unknown");
    cy.contains(".vs__dropdown-menu", "no matches found");
    cy.get("input").clear();
    cy.get("input").type("paper");
    cy.contains(".vs__dropdown-menu", "Crossref search failed");
  });

  it("keeps typing, spaces included, while the mouse rests on a suggestion", () => {
    cy.get("input").type("author:smith");
    cy.get(".vs__dropdown-option").first().trigger("mouseover");
    cy.get("input").type(" paper");
    cy.get("input").should("have.value", "author:smith paper");
    cy.get("@onSelect").should("not.have.been.called");
  });

  it("picks a suggestion with the arrow keys and Enter", () => {
    cy.get("input").type("author:smith");
    cy.get(".vs__dropdown-option").should("have.length", 3);
    // the first suggestion (Paper B) starts highlighted
    cy.get("input").type("{downarrow}");
    cy.get(".vs__dropdown-option--highlight").should("contain.text", "Paper C");
    cy.get("input").type("{enter}");
    cy.get("@onSelect").its("firstCall.args.0.doi").should("equal", "10.1000/C");
  });
});

describe("PublicationsFormGroup", () => {
  const EXISTING = {
    doi: "10.1000/existing",
    title: "An existing paper",
    authors: [person("Marie", "Curie"), person("W. L.", "Bragg"), { name: "The Consortium" }],
    container_title: "Journal of Examples",
    year: 2020,
    volume: "7",
    issue: "2",
    page: "100-110",
    source: "Crossref",
  };

  function mountFormGroup(publications) {
    const onUpdate = cy.stub().as("onUpdate");
    cy.mount(PublicationsFormGroup, {
      props: { modelValue: publications, "onUpdate:modelValue": onUpdate },
      global: { components: { "font-awesome-icon": FontAwesomeIcon } },
    }).then(({ wrapper }) => {
      onUpdate.callsFake((value) => wrapper.setProps({ modelValue: value }));
    });
  }

  it("shows each publication as a badge, with its details and link on clicking", () => {
    mountFormGroup([EXISTING]);
    cy.get(".card").should("not.exist");
    cy.get(".collapse-arrow").should("have.css", "transform").and("not.equal", "none");
    cy.contains(".badge", "Curie et al. 2020").click();
    // the badge's caret turns from pointing right to pointing down
    cy.get(".badge.expanded .collapse-arrow").should("have.css", "transform", "none");
    cy.get(".card")
      .should("contain.text", "An existing paper")
      .and("contain.text", "Marie Curie, W. L. Bragg, The Consortium")
      .and("contain.text", "Journal of Examples 7 (2), 100-110 (2020)")
      .and("contain.text", "Details from Crossref");
    cy.get(".card a").should("have.attr", "href", "https://doi.org/10.1000/existing");
    // the link is only as wide as its text, not the whole card
    cy.get(".card a").then(($a) => expect($a.width()).to.be.lessThan($a.parent().width() / 2));
    cy.contains(".badge", "Curie et al. 2020").click();
    cy.get(".card").should("not.exist");
  });

  it("closes the details and the search on Escape or a click elsewhere", () => {
    mountFormGroup([EXISTING]);
    cy.contains(".badge", "Curie et al. 2020").click();
    cy.get(".card").click(); // a click inside keeps it open
    cy.get(".card").should("exist");
    cy.get("html").click("bottomRight");
    cy.get(".card").should("not.exist");

    cy.contains(".badge", "Curie et al. 2020").click();
    cy.contains(".badge", "Add").click();
    cy.get("body").type("{esc}");
    cy.get(".card").should("not.exist");
    cy.get("input").should("not.exist");

    // the search is dismissed by a click elsewhere too, typed text and all
    cy.contains(".badge", "Add").click();
    cy.get("input").type("ab");
    cy.get("html").click("bottomRight");
    cy.get("input").should("not.exist");

    // "elsewhere" includes the label and the empty space beside the badges
    cy.contains(".badge", "Curie et al. 2020").click();
    cy.contains(".badge", "Add").click();
    cy.get("#publications-label").parent().click("topRight"); // beside the label
    cy.get(".card").should("not.exist");
    cy.get("input").should("not.exist");
  });

  it("adds a publication found by searching, and does not add it twice", () => {
    mountFormGroup([EXISTING]);
    cy.contains(".badge", "Add").click();
    cy.get("input").should("be.focused").type("10.1000/A");
    cy.get(".vs__dropdown-option").click();
    cy.get("input").should("not.exist");
    cy.get(".badge-light").should("have.length", 2);
    // the details stay closed until the new badge is clicked
    cy.get(".card").should("not.exist");
    cy.contains(".badge", "Smith & Jones 2021").click();
    cy.get(".card")
      .should("contain.text", "LixCoO2")
      .and("contain.text", "J. Examples 12, 345-350 (2021)");
    cy.get("@onUpdate")
      .its("lastCall.args.0.1")
      .should("include", { doi: "10.1000/A", year: 2021 });

    cy.contains(".badge", "Add").click();
    cy.get("input").type("10.1000/A");
    cy.get(".vs__dropdown-option").click();
    cy.get(".badge-light").should("have.length", 2);
  });

  it("removes a publication with its ×, only once confirmed", () => {
    const confirm = cy.stub(DialogService, "confirm").resolves(false);
    mountFormGroup([EXISTING]);
    cy.get("[aria-label='Remove publication']").click();
    cy.wrap(confirm).should("have.been.calledOnce");
    cy.get(".badge-light").should("have.length", 1);
    cy.get(".card").should("not.exist"); // the × does not open the details

    cy.then(() => confirm.resolves(true));
    cy.get("[aria-label='Remove publication']").click();
    cy.get("@onUpdate").should("have.been.calledWith", []);
    cy.get(".badge-light").should("not.exist");
  });

  it("copes with an item that has no publications field", () => {
    mountFormGroup(undefined);
    cy.contains(".badge", "Add").should("exist");
    cy.get(".badge-light").should("not.exist");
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
