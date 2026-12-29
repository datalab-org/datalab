import store from "@/store/index.js";
import { API_URL } from "@/resources.js";
import { getItemByRefcode, getItemData } from "@/server_fetch_utils.js";
import { apiUrl } from "@/utils/api_url.js";

const base = new URL(API_URL).pathname.replace(/\/$/, "");
const pathOf = (url) => new URL(url).pathname.slice(base.length);

describe("URLs of API routes", () => {
  it("leaves valid IDs readable by the server", () => {
    expect(apiUrl`/info/types`).to.equal(`${API_URL}/info/types`);
    expect(apiUrl`/items/${"my-item_1.2"}/versions/${3}/`).to.equal(
      `${API_URL}/items/my-item_1.2/versions/3/`,
    );
    expect(decodeURIComponent(pathOf(apiUrl`/items/${"test:ABC123"}`))).to.equal(
      "/items/test:ABC123",
    );
  });

  ["../other/route", "..\\other\\route", "..", ".", "a/b", "a?b=c", "a#b"].forEach((id) => {
    it(`keeps the ID ${id} within its own part of the path`, () => {
      const url = apiUrl`/items/${id}/versions/`;
      expect(pathOf(url)).to.match(/^\/items\/[^/]+\/versions\/$/);
      expect(new URL(url).search + new URL(url).hash).to.equal("");
      // Some reverse proxies decode the path once before resolving any `..` in it
      const segments = decodeURIComponent(pathOf(url)).split(/[/\\]/);
      expect(segments).to.have.length(5);
      expect(segments).to.not.include("..");
      expect(segments).to.not.include(".");
    });
  });

  it("requests items from the expected routes", () => {
    const response = () =>
      Promise.resolve(new Response(JSON.stringify({ item_data: { item_id: "test" } })));
    cy.window().then((win) => cy.stub(win, "fetch").callsFake(response).as("fetch"));
    cy.wrap(null).then(() => getItemData("../other/route", "token&sudo=1"));
    cy.wrap(null).then(() => getItemByRefcode("../other/route"));
    cy.get("@fetch").then((stub) => {
      const urls = stub.args.map(([url]) => new URL(url));
      const [item, refcode] = urls.map((url) => url.pathname.slice(base.length));
      expect(item).to.match(/^\/get-item-data\/[^/]+$/);
      expect(urls[0].searchParams.get("at")).to.equal("token&sudo=1");
      expect(refcode).to.match(/^\/items\/[^/]+$/);
    });
    cy.then(() => {
      store.state.all_item_data = {};
    });
  });
});
