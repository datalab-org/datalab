<template>
  <div class="file-block-group" data-testid="file-block-group">
    <div class="group-header">
      <button
        type="button"
        class="group-toggle"
        :aria-expanded="String(isExpanded)"
        data-testid="file-block-group-toggle"
        @click="isExpanded = !isExpanded"
      >
        <font-awesome-icon
          icon="chevron-right"
          fixed-width
          class="group-chevron"
          :class="{ expanded: isExpanded }"
        />
        <span class="group-title" :class="{ unassigned: isUnassigned }">{{ label }}</span>
        <span class="group-count">{{ fileCountLabel }}</span>
      </button>
      <BlockLinkBadge v-if="!isUnassigned" :block-id="group.block_id" label="Go to block" />
    </div>
    <div v-if="isExpanded" class="group-files">
      <FileListItem
        v-for="entry in group.files"
        :key="entry.file.immutable_id"
        :item_id="item_id"
        :file="entry.file"
        :block-links="otherBlockLinks(entry.file.immutable_id)"
        :used-for-comparison="entry.role === comparisonRole"
      />
    </div>
  </div>
</template>

<script>
import BlockLinkBadge from "@/components/BlockLinkBadge.vue";
import FileListItem from "@/components/FileListItem.vue";
import { FILE_ROLES, blockLabel } from "@/file_block_links.js";

export default {
  name: "FileBlockGroup",
  components: { BlockLinkBadge, FileListItem },
  props: {
    item_id: { type: String, required: true },
    group: { type: Object, required: true },
    fileBlockLinks: { type: Map, default: () => new Map() },
  },
  data() {
    return {
      isExpanded: false,
      comparisonRole: FILE_ROLES.COMPARISON,
    };
  },
  computed: {
    isUnassigned() {
      return this.group.block_id === null;
    },
    label() {
      return this.isUnassigned ? this.group.title : blockLabel(this.group);
    },
    fileCountLabel() {
      const count = this.group.files.length;
      return `${count} file${count === 1 ? "" : "s"}`;
    },
  },
  methods: {
    otherBlockLinks(file_id) {
      return (this.fileBlockLinks.get(file_id) || []).filter(
        (link) => link.block_id !== this.group.block_id,
      );
    },
  },
};
</script>

<style scoped>
.file-block-group + .file-block-group {
  border-top: 1px solid var(--color-border, #e2e8f0);
}

.group-header {
  display: flex;
  align-items: center;
  padding: 0.2rem 0;
}

.group-toggle {
  display: flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0;
  border: none;
  background: none;
  color: var(--color-text, #0f172a);
  text-align: left;
}

.group-chevron {
  color: var(--color-text-muted, #94a3b8);
  transition: transform 0.15s ease;
}

.group-chevron.expanded {
  transform: rotate(90deg);
}

.group-title {
  font-weight: 500;
}

.group-title.unassigned {
  font-style: italic;
  color: var(--color-text-secondary, #64748b);
}

.group-count {
  font-size: 0.8em;
  color: var(--color-text-muted, #94a3b8);
}

.group-files {
  padding-left: 1.5rem;
}
</style>
