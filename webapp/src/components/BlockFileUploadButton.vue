<template>
  <button
    v-if="openBlockFileUpload"
    type="button"
    class="btn btn-default btn-sm block-file-upload-button"
    data-testid="block-file-upload-button"
    @click="openUpload"
  >
    <font-awesome-icon icon="file" fixed-width /> {{ label }}
  </button>
</template>

<script>
import { DialogService } from "@/services/DialogService";

export default {
  name: "BlockFileUploadButton",
  inject: {
    openBlockFileUpload: { default: null },
  },
  props: {
    extensions: {
      type: Array,
      default: () => [""],
    },
    label: {
      type: String,
      default: "Upload",
    },
    acceptsFile: {
      type: Function,
      default: () => true,
    },
  },
  emits: ["uploaded"],
  computed: {
    acceptedNote() {
      const accepted = this.extensions.filter((extension) => extension);
      return accepted.length
        ? `Files will be attached to this block. Accepted file types: ${accepted.join(", ")}`
        : "Files will be attached to this block.";
    },
  },
  methods: {
    async openUpload() {
      try {
        await this.openBlockFileUpload({
          note: this.acceptedNote,
          onUploaded: this.handleUploaded,
        });
      } catch (error) {
        console.error("Could not open the upload window:", error);
      }
    },
    handleUploaded(file_ids) {
      const accepted = file_ids.filter((file_id) => this.acceptsFile(file_id));
      if (accepted.length < file_ids.length) {
        DialogService.alert({
          type: "warning",
          title: "Some files not attached",
          message:
            "All uploaded files were added to this item, but this block does not accept the file type of some of them, so they were not selected here.",
        });
      }
      if (accepted.length > 0) {
        this.$emit("uploaded", accepted);
      }
    },
  },
};
</script>

<style scoped>
.block-file-upload-button {
  white-space: nowrap;
}
</style>
