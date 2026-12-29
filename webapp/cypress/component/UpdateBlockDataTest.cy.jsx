import store from "@/store/index.js";

const update = (block_id) =>
  store.commit("updateBlockData", { item_id: "item", block_id, block_data: { probe: "updated" } });

// Parsed from JSON, like the response from the server, so that `__proto__` is an ordinary key
const setBlocks = (json) => {
  store.state.all_item_data.item = { blocks_obj: JSON.parse(json) };
};

describe("Updating the data of a block", () => {
  afterEach(() => {
    delete Object.prototype.probe;
    delete Object.prototype.bokeh_plot_data;
    delete Object.probe;
    delete Object.bokeh_plot_data;
    delete store.state.all_item_data.item;
  });

  ["abcdefghijklmno", "__proto__", "constructor"].forEach((block_id) => {
    it(`updates the block ${block_id} while it is in the item`, () => {
      setBlocks(`{"${block_id}": {"title": "test", "errors": ["old"]}}`);
      update(block_id);
      const block = Object.getOwnPropertyDescriptor(
        store.state.all_item_data.item.blocks_obj,
        block_id,
      ).value;
      expect(block.probe).to.equal("updated");
      expect(block.title).to.equal("test");
      expect(Object.hasOwn(block, "errors")).to.equal(false);
      expect({}.probe).to.equal(undefined);
    });

    it(`ignores an update to the block ${block_id} once it has been removed`, () => {
      setBlocks("{}");
      update(block_id);
      expect({}.probe).to.equal(undefined);
      expect(Object.probe).to.equal(undefined);
      expect(Object.keys(store.state.all_item_data.item.blocks_obj)).to.deep.equal([]);
    });
  });

  it("ignores an update to an item that is no longer loaded", () => {
    update("abcdefghijklmno");
    expect(store.state.all_item_data.item).to.equal(undefined);
  });
});
