<template>
  <div class="file-group" data-testid="file-list-item">
    <a @click="deleteFile">
      <font-awesome-icon icon="times" fixed-width class="delete-file-button" />
    </a>
    <a class="filelink" target="_blank" :href="fileUrl">
      {{ file.name }}
    </a>
    <span v-if="file.size" class="file-size"> ({{ formatFileSize(file.size) }}) </span>
    <span v-if="usedForComparison" class="comparison-tag">comparison</span>

    <font-awesome-icon v-if="file.is_live == true" class="link-icon" :icon="['fa', 'link']" />
    <font-awesome-icon
      v-else-if="file.source_server_name != null"
      class="unlink-icon"
      :icon="['fa', 'unlink']"
    />
    <span v-if="file.source_server_name != null">
      <span class="server-name">
        <font-awesome-icon :icon="['fas', 'hdd']" class="toplevel-icon" />
        {{ file.source_server_name }}
      </span>
      <span class="last-updated-text">
        (updated {{ fromNow(file.last_modified_remote) }}, last synced
        {{ fromNow(file.last_modified) }})
      </span>
    </span>
    <span v-else class="last-updated-text"> (uploaded {{ fromNow(file.last_modified) }}) </span>

    <BlockLinkBadge
      v-for="link in blockLinks"
      :key="`${link.block_id}-${link.role}`"
      :block-id="link.block_id"
      :label="blockLabel(link)"
      :role="link.role"
    />
  </div>
</template>

<script>
import { formatDistance } from "date-fns";

import BlockLinkBadge from "@/components/BlockLinkBadge.vue";
import { blockLabel } from "@/file_block_links.js";
import { deleteFileFromSample } from "@/server_fetch_utils";
import { DialogService } from "@/services/DialogService";

export default {
  name: "FileListItem",
  components: { BlockLinkBadge },
  props: {
    item_id: { type: String, required: true },
    file: { type: Object, required: true },
    blockLinks: { type: Array, default: () => [] },
    usedForComparison: { type: Boolean, default: false },
  },
  computed: {
    adminSuperUserMode() {
      return this.$store.getters.isAdminSuperUserModeActive;
    },
    fileUrl() {
      const baseUrl = `${this.$API_URL}/files/${this.file.immutable_id}/${this.file.name}`;
      return this.adminSuperUserMode ? `${baseUrl}?sudo=1` : baseUrl;
    },
  },
  methods: {
    blockLabel,
    fromNow(date) {
      return formatDistance(new Date(date), new Date(), { addSuffix: true });
    },
    formatFileSize(size_bytes) {
      if (size_bytes < 1024) return `${size_bytes} B`;
      if (size_bytes < 1024 * 1024) return `${(size_bytes / 1024).toFixed(1)} KB`;
      if (size_bytes < 1024 * 1024 * 1024) return `${(size_bytes / 1024 / 1024).toFixed(1)} MB`;
      return `${(size_bytes / 1024 / 1024 / 1024).toFixed(2)} GB`;
    },
    async deleteFile() {
      const attachedTo = this.blockLinks.length
        ? ` It is currently attached to ${this.blockLinks.length} block(s), which will no longer be able to use it.`
        : "";
      const confirmed = await DialogService.confirm({
        title: "Unlink File",
        message: `Are you sure you want to unlink this file from this entry?${attachedTo}`,
        type: "warning",
      });
      if (confirmed) {
        deleteFileFromSample(this.item_id, this.file.immutable_id);
      }
    },
  },
};
</script>

<style scoped>
.file-group {
  padding: 0.25rem 0rem;
}

.filelink {
  color: #004175;
  font-family: var(--font-monospace);
}

.filelink:hover {
  text-decoration: none;
}

.link-icon,
.unlink-icon {
  margin-left: 0rem;
  color: #888;
  font-size: small;
}

.delete-file-button:hover {
  color: #dc3545;
  cursor: pointer;
}

.last-updated-text {
  font-size: 0.8em;
  color: #888;
  font-style: italic;
  vertical-align: middle;
}

.file-size {
  color: #888;
  font-size: 0.8em;
  margin-left: 0.25rem;
}

.comparison-tag {
  margin-left: 0.35rem;
  font-size: 0.75em;
  font-style: italic;
  color: var(--color-text-secondary, #64748b);
}

.server-name {
  font-family: var(--font-monospace);
  font-weight: 400;
  color: teal;
  border: solid 1px teal;
  padding: 0.1rem 0.25rem;
  margin-left: 0.5rem;
  border-radius: 0.2rem;
  font-size: 0.8em;
}
</style>
