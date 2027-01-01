export const FILE_ROLES = Object.freeze({
  PRIMARY: "primary",
  COMPARISON: "comparison",
});

const UNASSIGNED_GROUP_ID = null;

function isFileId(value) {
  return typeof value === "string" && value !== "" && value !== "null";
}

function primaryFileIds(block) {
  if (Array.isArray(block.file_ids) && block.file_ids.length > 0) {
    return block.file_ids.filter(isFileId);
  }
  return isFileId(block.file_id) ? [block.file_id] : [];
}

function comparisonFileIds(block) {
  return Array.isArray(block.comparison_file_ids) ? block.comparison_file_ids.filter(isFileId) : [];
}

/**
 * List the files a block refers to, in the order the block lists them.
 *
 * A block's primary files are its `file_ids` when set, falling back to its legacy
 * singular `file_id`, mirroring how the server-side blocks read them. Files used for
 * comparison only (`comparison_file_ids`) are reported with the comparison role.
 *
 * @param {Object} block - The block data, as stored in an item's `blocks_obj`.
 * @returns {Array<{file_id: string, role: string}>} One entry per distinct file.
 */
export function getBlockFileReferences(block) {
  if (!block) {
    return [];
  }
  const primary = [...new Set(primaryFileIds(block))];
  const primarySet = new Set(primary);
  const comparison = [...new Set(comparisonFileIds(block))].filter((id) => !primarySet.has(id));
  return [
    ...primary.map((file_id) => ({ file_id, role: FILE_ROLES.PRIMARY })),
    ...comparison.map((file_id) => ({ file_id, role: FILE_ROLES.COMPARISON })),
  ];
}

function orderedBlockIds(blocksObj, displayOrder) {
  const blockIds = Object.keys(blocksObj || {});
  const ordered = (displayOrder || []).filter(
    (block_id) => typeof block_id === "string" && blockIds.includes(block_id),
  );
  const orderedSet = new Set(ordered);
  return [...ordered, ...blockIds.filter((block_id) => !orderedSet.has(block_id))];
}

/**
 * Work out which blocks of an item each of its files is attached to.
 *
 * @param {Object} blocksObj - The item's blocks, keyed by block ID.
 * @param {Array} displayOrder - The item's block display order.
 * @returns {Map<string, Array<{block_id: string, title: string, blocktype: string, role: string}>>}
 *   The blocks attached to each file ID, in display order.
 */
export function buildFileBlockLinks(blocksObj, displayOrder) {
  return orderedBlockIds(blocksObj, displayOrder).reduce((links, block_id) => {
    const block = blocksObj[block_id];
    getBlockFileReferences(block).forEach(({ file_id, role }) => {
      const link = { block_id, title: block.title || "", blocktype: block.blocktype || "", role };
      links.set(file_id, [...(links.get(file_id) || []), link]);
    });
    return links;
  }, new Map());
}

/**
 * Group an item's files by the blocks they are attached to.
 *
 * A file attached to several blocks appears in each of their groups. Blocks with no
 * files attached are left out, and files attached to no block are gathered in a final
 * unassigned group (with a `null` block ID), present only when there are such files.
 *
 * @param {Array<Object>} files - The item's files, each with an `immutable_id`.
 * @param {Object} blocksObj - The item's blocks, keyed by block ID.
 * @param {Array} displayOrder - The item's block display order.
 * @returns {Array<{block_id: string|null, title: string, blocktype: string,
 *   files: Array<{file: Object, role: string|null}>}>} The groups, in display order.
 */
export function groupFilesByBlock(files, blocksObj, displayOrder) {
  const filesById = new Map((files || []).map((file) => [file.immutable_id, file]));

  const blockGroups = orderedBlockIds(blocksObj, displayOrder)
    .map((block_id) => {
      const block = blocksObj[block_id];
      const groupFiles = getBlockFileReferences(block)
        .filter(({ file_id }) => filesById.has(file_id))
        .map(({ file_id, role }) => ({ file: filesById.get(file_id), role }));
      return {
        block_id,
        title: block.title || "",
        blocktype: block.blocktype || "",
        files: groupFiles,
      };
    })
    .filter((group) => group.files.length > 0);

  const attachedIds = new Set(
    blockGroups.flatMap((group) => group.files.map(({ file }) => file.immutable_id)),
  );
  const unassigned = (files || [])
    .filter((file) => !attachedIds.has(file.immutable_id))
    .map((file) => ({ file, role: null }));

  if (unassigned.length === 0) {
    return blockGroups;
  }
  return [
    ...blockGroups,
    { block_id: UNASSIGNED_GROUP_ID, title: "Unassigned", blocktype: "", files: unassigned },
  ];
}

/**
 * The label to show for a block a file is attached to.
 *
 * @param {{title: string, blocktype: string}} link - A block link or group.
 * @returns {string} The block title, or its type when it has no title.
 */
export function blockLabel(link) {
  return link.title?.trim() || link.blocktype || "Untitled block";
}
