// Finds publications as the user types, using the public Crossref REST API. DOIs that
// Crossref does not hold (e.g. arXiv, Zenodo) are looked up via doi.org instead.
// Requests are made directly from the browser, without credentials.

const CROSSREF_API_URL = "https://api.crossref.org";
const ROWS = 10; // suggestions shown
// Candidates fetched before filtering and re-ordering in the browser. Author
// searches fetch more, as an author's most cited (and co-authored) works are
// often not among the closest name matches.
const CANDIDATES = 100;
const AUTHOR_CANDIDATES = 500;
// Searches only suggest publications, not datasets, supplementary files, etc.
const SEARCH_FILTER = [
  "journal-article",
  "posted-content", // preprints
  "proceedings-article",
  "book",
  "book-chapter",
  "monograph",
  "edited-book",
  "dissertation",
  "report",
].map((type) => `type:${type}`);

const DOI_REGEX = /^(?:doi:\s*|(?:https?:\/\/)?(?:dx\.|www\.)?doi\.org\/)?(10\.\d{4,9}\/\S+)$/i;
const ARXIV_REGEX = /^(?:arxiv:\s*|(?:https?:\/\/)?arxiv\.org\/(?:abs|pdf)\/)(\d{4}\.\d{4,5})/i;

// Returns the bare DOI if the text is one (`10.1000/abc`, `doi:10.1000/abc`,
// `https://doi.org/10.1000/abc`) or an arXiv identifier or link, else null.
export function extractDOI(text) {
  const candidate = (text || "").trim();
  const arxiv = candidate.match(ARXIV_REGEX);
  if (arxiv) return `10.48550/arXiv.${arxiv[1]}`;
  return candidate.match(DOI_REGEX)?.[1] ?? null;
}

// Crossref gives titles as lists, doi.org (CSL JSON) as plain strings.
const first = (value) => (Array.isArray(value) ? value[0] : value);

// Titles can carry markup (<sub>, <i>...), entities and stray line breaks. The
// browser's own parser reads out the text: the parsed document is inert (it
// runs no scripts and loads nothing) and is never added to the page.
function plainText(html) {
  const text = new DOMParser().parseFromString(html || "", "text/html").body.textContent;
  return text.replace(/\s+/g, " ").trim();
}

// Converts a Crossref or doi.org record into the fields stored for a publication
// (see `Publication` in pydatalab's models), plus its citation count if known.
// `source` names the service the record came from.
function toPublication(work, source) {
  return {
    doi: work.DOI,
    title: plainText(first(work.title)) || null,
    authors: (work.author || []).map(({ family, given, name, literal }) =>
      family ? { family, given } : { name: name || literal },
    ),
    container_title: first(work["container-title"]) || work.publisher || null,
    year: work.issued?.["date-parts"]?.[0]?.[0] || null,
    volume: work.volume || null,
    issue: work.issue || null,
    page: work.page || null,
    source,
    citations: work["is-referenced-by-count"] ?? null,
  };
}

// "Curie", "Curie & Bragg" or "Curie et al."
export function formatAuthors(authors) {
  const names = (authors || []).map((a) => a.family || a.name).filter(Boolean);
  return names.length > 2 ? `${names[0]} et al.` : names.join(" & ");
}

const FIELD_QUERIES = {
  author: "query.author",
  title: "query.title",
  journal: "query.container-title",
};
const FIELD_REGEX = /(?:^|\s)(author|title|journal|year):\s*(?:"([^"]*)"?|(\S+))/gi;

// Splits a query such as `author:"John Goodenough" year:1980-1990 perovskite`
// into Crossref field queries, date filters and the `author:` names; any text
// left over becomes a general bibliographic query.
function parseQuery(query) {
  const fields = {};
  const filters = [];
  const authors = [];
  // browsers may swap typed quotes for "smart" ones
  const text = query.replace(/[“”]/g, '"').replace(FIELD_REGEX, (match, key, quoted, bare) => {
    const value = (quoted ?? bare).trim();
    key = key.toLowerCase();
    if (key === "year") {
      const years = value.match(/^(\d{4})(?:-(\d{4}))?$/);
      if (!years) return match;
      filters.push(`from-pub-date:${years[1]}`, `until-pub-date:${years[2] || years[1]}`);
    } else if (value) {
      if (key === "author") authors.push(value);
      const param = FIELD_QUERIES[key];
      fields[param] = fields[param] ? `${fields[param]} ${value}` : value;
    }
    return " ";
  });
  if (text.trim()) fields["query.bibliographic"] = text.trim();
  return { fields, filters, authors };
}

const nameTokens = (name) =>
  (name || "")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "") // strip accents
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean);

// Crossref's author query matches works with *any* word of the name, so
// `author:"Author Lastname"` also returns every other Lastname. This requires
// all the words to belong to one author, one of them being the family name;
// the rest may match on initials ("A Lastname" ~ "A. M. Lastname").
function workHasAuthor(work, name) {
  const wanted = nameTokens(name);
  const matches = (w, t) =>
    t === w || (w.length === 1 && t.startsWith(w)) || (t.length === 1 && w.startsWith(t));
  return (work.author || []).some((author) => {
    const family = nameTokens(author.family || author.name);
    const all = [...nameTokens(author.given), ...family];
    return (
      wanted.some((w) => family.includes(w)) && wanted.every((w) => all.some((t) => matches(w, t)))
    );
  });
}

const citations = (work) => work["is-referenced-by-count"] || 0;

// Crossref ranks purely on text match, so weight its score by citation count.
// Cubing the relative score keeps a clearly better text match on top, so that
// citations mostly decide between comparable matches.
function rankByRelevanceAndCitations(works) {
  const best = Math.max(...works.map((work) => work.score), 1);
  const rank = (work) => (work.score / best) ** 3 * (1 + 0.5 * Math.log10(1 + citations(work)));
  return works.sort((a, b) => rank(b) - rank(a));
}

// Crossref is asked first, as it also knows the citation count; DOIs registered
// elsewhere are resolved through doi.org, which covers every registration agency.
async function lookupDOI(doi, signal) {
  let response = await fetch(`${CROSSREF_API_URL}/works/${encodeURIComponent(doi)}`, { signal });
  if (response.ok) return [toPublication((await response.json()).message, "Crossref")];
  if (response.status !== 404) throw new Error(`Crossref lookup failed (${response.status})`);

  response = await fetch(`https://doi.org/${encodeURI(doi)}`, {
    headers: { Accept: "application/vnd.citationstyles.csl+json" },
    signal,
  });
  if (response.status === 404) return [];
  if (!response.ok) throw new Error(`DOI lookup failed (${response.status})`);
  // doi.org reports DOIs in capitals: keep the form that was asked for
  return [toPublication({ ...(await response.json()), DOI: doi }, "doi.org")];
}

// Returns up to ten publications (see `toPublication`) matching the query. A DOI is looked up exactly; anything else is searched, narrowed to
// any `author:` names, and ordered by citations (author-only searches) or by
// relevance weighted by citations (anything else).
export async function searchCrossref(query, { signal } = {}) {
  const doi = extractDOI(query);
  if (doi) return lookupDOI(doi, signal);

  const { fields, filters, authors } = parseQuery(query);
  if (Object.keys(fields).length === 0) return [];
  const params = new URLSearchParams({
    ...fields,
    rows: authors.length ? AUTHOR_CANDIDATES : CANDIDATES,
    select:
      "DOI,title,author,issued,container-title,volume,issue,page,score,is-referenced-by-count",
    filter: [...SEARCH_FILTER, ...filters].join(","),
  });
  const response = await fetch(`${CROSSREF_API_URL}/works?${params}`, { signal });
  if (!response.ok) throw new Error(`Crossref search failed (${response.status})`);
  const works = (await response.json()).message.items.filter((work) =>
    authors.every((name) => workHasAuthor(work, name)),
  );
  const authorOnly = Object.keys(fields).every((field) => field === "query.author");
  const ranked = authorOnly
    ? works.sort((a, b) => citations(b) - citations(a))
    : rankByRelevanceAndCitations(works);
  return ranked.slice(0, ROWS).map((work) => toPublication(work, "Crossref"));
}
