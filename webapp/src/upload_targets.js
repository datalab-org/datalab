/**
 * Track which caller opened the upload dashboard for each file added to it, so that
 * files uploaded from a block can be handed back to that block once uploaded.
 *
 * @returns {{
 *   open: function(?function(Array<string>): void): void,
 *   close: function(): void,
 *   assign: function(string): void,
 *   release: function(string): void,
 *   settle: function(Array<{uploadId: string, fileId: string}>): void,
 * }} Functions to set the current target, record and forget files, and report uploads.
 */
export function createUploadTargets() {
  let currentTarget = null;
  let targetsByUpload = new Map();

  function open(onUploaded) {
    currentTarget = typeof onUploaded === "function" ? onUploaded : null;
  }

  function close() {
    currentTarget = null;
  }

  function assign(uploadId) {
    if (currentTarget) {
      targetsByUpload = new Map([...targetsByUpload, [uploadId, currentTarget]]);
    }
  }

  function release(uploadId) {
    targetsByUpload = new Map([...targetsByUpload].filter(([id]) => id !== uploadId));
  }

  function settle(uploads) {
    const fileIdsByTarget = uploads.reduce((grouped, { uploadId, fileId }) => {
      const target = targetsByUpload.get(uploadId);
      if (!target || !fileId) {
        return grouped;
      }
      return new Map([...grouped, [target, [...(grouped.get(target) || []), fileId]]]);
    }, new Map());

    const settledIds = new Set(uploads.map(({ uploadId }) => uploadId));
    targetsByUpload = new Map([...targetsByUpload].filter(([id]) => !settledIds.has(id)));

    fileIdsByTarget.forEach((fileIds, target) => {
      try {
        target(fileIds);
      } catch (error) {
        console.error("Error attaching uploaded files to their block:", error);
      }
    });
  }

  return { open, close, assign, release, settle };
}
