import {
  FILE_ROLES,
  blockLabel,
  buildFileBlockLinks,
  getBlockFileReferences,
  groupFilesByBlock,
} from "@/file_block_links.js";

const files = [
  { immutable_id: "f1", name: "pattern.xy" },
  { immutable_id: "f2", name: "cycle.mpr" },
  { immutable_id: "f3", name: "reference.xy" },
  { immutable_id: "f4", name: "notes.pdf" },
];

const blocksObj = {
  b1: { block_id: "b1", blocktype: "xrd", title: "XRD", file_id: "f1" },
  b2: {
    block_id: "b2",
    blocktype: "cycle",
    title: "",
    file_ids: ["f2"],
    comparison_file_ids: ["f3", "f2"],
  },
  b3: { block_id: "b3", blocktype: "comment", title: "Notes" },
  b4: { block_id: "b4", blocktype: "xrd", title: "Second XRD", file_ids: ["f1", "f1"] },
};

const displayOrder = ["b4", "b1", "b2", "b3"];

describe("getBlockFileReferences", () => {
  it("returns nothing for a missing block or one without files", () => {
    expect(getBlockFileReferences(undefined)).to.deep.equal([]);
    expect(getBlockFileReferences(blocksObj.b3)).to.deep.equal([]);
  });

  it("falls back to the legacy file_id when file_ids is empty or null", () => {
    expect(getBlockFileReferences({ file_id: "f1", file_ids: [] })).to.deep.equal([
      { file_id: "f1", role: FILE_ROLES.PRIMARY },
    ]);
    expect(getBlockFileReferences({ file_id: "f1", file_ids: null })).to.deep.equal([
      { file_id: "f1", role: FILE_ROLES.PRIMARY },
    ]);
  });

  it("prefers file_ids over a stale file_id", () => {
    expect(getBlockFileReferences({ file_id: "f1", file_ids: ["f2"] })).to.deep.equal([
      { file_id: "f2", role: FILE_ROLES.PRIMARY },
    ]);
  });

  it("ignores empty and 'null' selections", () => {
    expect(getBlockFileReferences({ file_id: "null" })).to.deep.equal([]);
    expect(getBlockFileReferences({ file_id: "" })).to.deep.equal([]);
    expect(getBlockFileReferences({ file_ids: [null, ""] })).to.deep.equal([]);
  });

  it("reports comparison files that are not also primary files", () => {
    expect(getBlockFileReferences(blocksObj.b2)).to.deep.equal([
      { file_id: "f2", role: FILE_ROLES.PRIMARY },
      { file_id: "f3", role: FILE_ROLES.COMPARISON },
    ]);
  });

  it("does not modify the block", () => {
    const block = { file_ids: ["f1", "f1"], comparison_file_ids: ["f2"] };
    const copy = JSON.parse(JSON.stringify(block));
    getBlockFileReferences(block);
    expect(block).to.deep.equal(copy);
  });
});

describe("buildFileBlockLinks", () => {
  it("lists the blocks attached to each file in display order", () => {
    const links = buildFileBlockLinks(blocksObj, displayOrder);
    expect(links.get("f1").map((link) => link.block_id)).to.deep.equal(["b4", "b1"]);
    expect(links.get("f2")).to.deep.equal([
      { block_id: "b2", title: "", blocktype: "cycle", role: FILE_ROLES.PRIMARY },
    ]);
    expect(links.get("f3")[0].role).to.equal(FILE_ROLES.COMPARISON);
    expect(links.has("f4")).to.equal(false);
  });

  it("includes blocks missing from the display order after the ordered ones", () => {
    const links = buildFileBlockLinks(blocksObj, ["b1"]);
    expect(links.get("f1").map((link) => link.block_id)).to.deep.equal(["b1", "b4"]);
  });

  it("skips display order entries that are not block IDs", () => {
    const order = [{ type: "section", section_id: "s1" }, "b1", "missing"];
    const links = buildFileBlockLinks({ b1: blocksObj.b1 }, order);
    expect(links.get("f1").map((link) => link.block_id)).to.deep.equal(["b1"]);
  });

  it("handles an item without blocks", () => {
    expect(buildFileBlockLinks(undefined, undefined).size).to.equal(0);
  });
});

describe("groupFilesByBlock", () => {
  it("groups files by block in display order with unassigned files last", () => {
    const groups = groupFilesByBlock(files, blocksObj, displayOrder);
    expect(groups.map((group) => group.block_id)).to.deep.equal(["b4", "b1", "b2", null]);
    expect(groups[0].files.map(({ file }) => file.name)).to.deep.equal(["pattern.xy"]);
    expect(groups[2].files.map(({ file, role }) => [file.name, role])).to.deep.equal([
      ["cycle.mpr", FILE_ROLES.PRIMARY],
      ["reference.xy", FILE_ROLES.COMPARISON],
    ]);
    expect(groups[3].title).to.equal("Unassigned");
    expect(groups[3].files.map(({ file }) => file.name)).to.deep.equal(["notes.pdf"]);
  });

  it("omits the unassigned group when every file is attached", () => {
    const groups = groupFilesByBlock(files.slice(0, 3), blocksObj, displayOrder);
    expect(groups.some((group) => group.block_id === null)).to.equal(false);
  });

  it("ignores references to files that are no longer on the item", () => {
    const groups = groupFilesByBlock([files[3]], blocksObj, displayOrder);
    expect(groups).to.have.length(1);
    expect(groups[0].block_id).to.equal(null);
  });

  it("puts every file in the unassigned group when there are no blocks", () => {
    const groups = groupFilesByBlock(files, {}, []);
    expect(groups).to.have.length(1);
    expect(groups[0].files).to.have.length(4);
  });
});

describe("blockLabel", () => {
  it("uses the title, then the block type", () => {
    expect(blockLabel({ title: "XRD", blocktype: "xrd" })).to.equal("XRD");
    expect(blockLabel({ title: "  ", blocktype: "cycle" })).to.equal("cycle");
    expect(blockLabel({ title: "", blocktype: "" })).to.equal("Untitled block");
  });
});
