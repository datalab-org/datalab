<template>
  <a
    :href="`#${blockId}`"
    class="block-link-badge"
    :class="{ comparison: isComparison }"
    :title="badgeTitle"
    data-testid="block-link-badge"
    @click.prevent="scrollToBlock"
  >
    {{ label }}<span v-if="isComparison" class="badge-role"> (comparison)</span>
  </a>
</template>

<script>
import { FILE_ROLES } from "@/file_block_links.js";

export default {
  name: "BlockLinkBadge",
  props: {
    blockId: { type: String, required: true },
    label: { type: String, required: true },
    role: { type: String, default: FILE_ROLES.PRIMARY },
  },
  computed: {
    isComparison() {
      return this.role === FILE_ROLES.COMPARISON;
    },
    badgeTitle() {
      const usage = this.isComparison ? "Used for comparison in" : "Attached to";
      return `${usage} block "${this.label}": go to block`;
    },
  },
  methods: {
    scrollToBlock() {
      document.getElementById(this.blockId)?.scrollIntoView({ behavior: "smooth" });
    },
  },
};
</script>

<style scoped>
.block-link-badge {
  display: inline-block;
  margin-left: 0.35rem;
  padding: 0 0.4rem;
  border: 1px solid var(--color-accent, #6366f1);
  border-radius: 0.6rem;
  background: var(--color-accent-light, #eef2ff);
  color: var(--color-accent-hover, #4f46e5);
  font-size: 0.75em;
  line-height: 1.4;
  white-space: nowrap;
  vertical-align: middle;
}

.block-link-badge:hover {
  text-decoration: none;
  background: var(--color-accent, #6366f1);
  color: #fff;
}

.block-link-badge.comparison {
  border-style: dashed;
  background: transparent;
}

.badge-role {
  font-style: italic;
}
</style>
