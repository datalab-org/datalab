<template>
  <div class="container">
    <div class="file-list-header">
      <label class="mr-2 mb-0">Files</label>
      <div class="btn-group btn-group-sm view-toggle" role="group" aria-label="File list view">
        <button
          v-for="option in viewOptions"
          :key="option.value"
          type="button"
          class="btn btn-default"
          :class="{ active: viewMode === option.value }"
          :aria-pressed="String(viewMode === option.value)"
          :data-testid="`file-list-view-${option.value}`"
          @click="setViewMode(option.value)"
        >
          <font-awesome-icon :icon="option.icon" fixed-width /> {{ option.label }}
        </button>
      </div>
    </div>
    <div class="card">
      <div id="filearea" class="card-body overflow-auto">
        <template v-if="viewMode === VIEW_MODES.BY_BLOCK">
          <FileBlockGroup
            v-for="group in fileGroups"
            :key="group.block_id ?? 'unassigned'"
            :item_id="item_id"
            :group="group"
            :file-block-links="fileBlockLinks"
          />
        </template>
        <template v-else>
          <FileListItem
            v-for="(file, file_id) in stored_files"
            :key="file_id"
            :item_id="item_id"
            :file="file"
            :block-links="fileBlockLinks.get(file_id) || []"
          />
        </template>
        <div class="row buttons">
          <div class="btn-group" role="group">
            <button id="uppy-trigger" class="btn btn-default btn-sm" type="button">
              <font-awesome-icon class="upload-icon" icon="file" fixed-width /> Upload files
            </button>
            <button class="btn btn-default btn-sm" type="button" @click="setFileSelectModalOpen">
              <font-awesome-icon class="remote-upload-icon" icon="cloud-upload-alt" fixed-width />
              Add files from server
            </button>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import FileBlockGroup from "@/components/FileBlockGroup.vue";
import FileListItem from "@/components/FileListItem.vue";
import { buildFileBlockLinks, groupFilesByBlock } from "@/file_block_links.js";

const VIEW_MODES = Object.freeze({ LIST: "list", BY_BLOCK: "by-block" });
const VIEW_MODE_STORAGE_KEY = "datalab-file-list-view";

function readStoredViewMode() {
  try {
    const stored = window.localStorage.getItem(VIEW_MODE_STORAGE_KEY);
    return Object.values(VIEW_MODES).includes(stored) ? stored : VIEW_MODES.LIST;
  } catch (error) {
    console.warn("Could not read the file list view from local storage:", error);
    return VIEW_MODES.LIST;
  }
}

export default {
  components: { FileBlockGroup, FileListItem },
  props: {
    item_id: {
      type: String,
      required: true,
    },
    stored_files: {
      type: Object,
      default: () => ({}),
    },
  },
  data() {
    return {
      VIEW_MODES,
      viewMode: readStoredViewMode(),
      viewOptions: [
        { value: VIEW_MODES.LIST, label: "List", icon: "list-ul" },
        { value: VIEW_MODES.BY_BLOCK, label: "By block", icon: "cubes" },
      ],
    };
  },
  computed: {
    itemData() {
      return this.$store.state.all_item_data[this.item_id] || {};
    },
    fileBlockLinks() {
      return buildFileBlockLinks(this.itemData.blocks_obj, this.itemData.display_order);
    },
    fileGroups() {
      return groupFilesByBlock(
        Object.values(this.stored_files),
        this.itemData.blocks_obj,
        this.itemData.display_order,
      );
    },
  },
  methods: {
    setViewMode(mode) {
      this.viewMode = mode;
      try {
        window.localStorage.setItem(VIEW_MODE_STORAGE_KEY, mode);
      } catch (error) {
        console.warn("Could not save the file list view to local storage:", error);
      }
    },
    setFileSelectModalOpen() {
      this.$store.commit("setFileSelectModalOpenStatus", true);
    },
  },
};
</script>

<style scoped>
.file-list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.5rem;
}

.view-toggle .btn {
  font-size: 0.8rem;
  color: var(--color-text-secondary, #64748b);
}

.view-toggle .btn.active {
  color: var(--color-accent-hover, #4f46e5);
  background: var(--color-accent-light, #eef2ff);
}

.upload-icon,
.remote-upload-icon {
  margin-left: 0rem;
  color: #888;
  font-size: small;
}

.btn-group {
  margin-top: 0.5rem;
}

.view-toggle.btn-group {
  margin-top: 0;
}

#filearea {
  max-height: 14rem;
  padding: 0.9rem 1.25rem;
}

#uppy-trigger {
  scroll-anchor: auto;
  width: 8rem;
}
</style>
