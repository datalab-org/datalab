<template>
  <div class="block-control">
    <label class="block-control-label">Select a file</label>
    <div class="file-select-row">
      <select
        class="custom-select custom-select-sm file-select-dropdown"
        :value="localModelValue"
        @input="handleInput"
      >
        <option v-if="defaultToAllFiles" value="null">All compatible files</option>
        <option v-for="file_id in available_file_ids" :key="file_id" :value="file_id">
          {{ all_files_name(file_id) }}
        </option>
        <option disabled>
          Accepted filetypes:
          <span v-for="(extension, index) in extensions" :key="extension">
            <span v-if="index != 0">,&thinsp;</span>
            {{ extension }}
          </span>
        </option>
      </select>
      <BlockFileUploadButton
        :extensions="extensions"
        :accepts-file="isAvailable"
        :multiple="false"
        @uploaded="(file_ids) => selectFile(file_ids[0])"
      />
    </div>

    <span v-if="all_files[modelValue] && all_files[modelValue].is_live" class="live-badge">
      <b>Live</b> (last updated: {{ lastModified }})
    </span>
  </div>
</template>

<script>
import BlockFileUploadButton from "@/components/BlockFileUploadButton.vue";
import { updateBlockFromServer } from "@/server_fetch_utils.js";

export default {
  components: { BlockFileUploadButton },
  props: {
    modelValue: {
      default: null,
      type: String,
    },
    item_id: { type: String, required: true },
    block_id: { type: String, required: true },
    extensions: {
      type: Array, // array of strings, file extensions
      default: () => [""], // show all files
    },
    defaultToAllFiles: {
      // Whether to have the default option be "all files"
      type: Boolean,
      default: false,
    },
    updateBlockOnChange: {
      type: Boolean,
      default: false,
    },
  },
  emits: ["update:modelValue"],
  computed: {
    localModelValue() {
      // Handle stringification of modelValue in cases where it needs to be 'null' or otherwise
      return this.modelValue === null ? "null" : String(this.modelValue);
    },
    all_files() {
      return this.$store.state.all_item_data[this.item_id].files;
    },
    available_file_ids() {
      let sample_files = this.$store.state.all_item_data[this.item_id].file_ObjectIds;
      return sample_files.filter((file_id) => {
        let filename = this.all_files_name(file_id).toLowerCase();
        return this.extensions
          .map((extension) => filename?.endsWith(extension))
          .some((element) => element); // check if the extension is any of the extensions
      });
    },
    lastModified() {
      const today = new Date();
      const modifiedDate = new Date(this.all_files[this.modelValue].last_modified);

      if (today.toLocaleDateString("en-GB") == modifiedDate.toLocaleDateString("en-GB")) {
        return modifiedDate.toLocaleTimeString("en-GB");
      }
      return modifiedDate.toLocaleDateString("en-GB");
    },
  },
  watch: {
    available_file_ids: {
      handler() {
        this.checkFileList();
      },
      immediate: true,
    },
  },
  methods: {
    all_files_name(file_id) {
      return this.all_files.find((file) => file.immutable_id === file_id)?.name || "File not found";
    },
    handleInput(event) {
      const event_value = event.target.value;
      this.selectFile(event_value === "null" ? null : event_value);
    },
    isAvailable(file_id) {
      return this.available_file_ids.includes(file_id);
    },
    selectFile(file_id) {
      this.$emit("update:modelValue", file_id);
      if (this.updateBlockOnChange) {
        updateBlockFromServer(
          this.item_id,
          this.block_id,
          this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id],
        ).catch((error) => {
          console.error("Error updating block:", error);
        });
      }
    },
    checkFileList() {
      // This should fire if the available IDs change (e.g by removing a file from a sample)
      if (this.modelValue && !this.available_file_ids.includes(this.modelValue)) {
        console.log(
          `Selected file ID ${this.modelValue} no longer available. Resetting selection.`,
        );
        this.$emit("update:modelValue", "");
      }
    },
  },
};
</script>

<style scoped>
/* Label above the control rather than inline, so that the block controls line
   up with one another regardless of how long each label is. */
.block-control {
  display: inline-flex;
  flex-direction: column;
  vertical-align: top;
}

.block-control-label {
  margin-bottom: 0.15rem;
  font-size: 0.75rem;
  font-weight: 500;
  letter-spacing: 0.02em;
  text-transform: uppercase;
  color: #6c757d;
}

.file-select-row {
  display: flex;
  align-items: center;
  gap: 0.4rem;
}

.file-select-dropdown {
  min-width: 20rem;
  max-width: 100%;
}

.live-badge {
  margin-top: 0.15rem;
  font-size: 0.8rem;
  color: #6c757d;
}
</style>
