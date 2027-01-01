<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div
    ref="outerdiv"
    class="h-100 form-group clickable"
    data-testid="toggleable-creators"
    @click="handleClick"
  >
    <label class="clickable">
      {{ label }}
      <font-awesome-icon
        id="edit-icon"
        class="pl-1"
        icon="pen"
        size="xs"
        :fade="isEditingCreators"
      />
    </label>
    <div>
      <Creators
        v-if="!isEditingCreators"
        :show-names="!value || value.length <= 1"
        :aria-label="label"
        :creators="shadowValue"
      />
      <OnClickOutside
        v-if="isEditingCreators"
        :options="{ ignore: [outerDivRef] }"
        @trigger="isEditingCreators = false"
      >
        <UserSelect v-model="shadowValue" :aria-label="label" multiple @click.stop />
      </OnClickOutside>
    </div>
  </div>
</template>

<script>
import { DialogService } from "@/services/DialogService";

import Creators from "@/components/Creators";
import UserSelect from "@/components/UserSelect";
import { OnClickOutside } from "@vueuse/components";
import { updateItemPermissions, updateCollectionPermissions } from "@/server_fetch_utils.js";
import { toRaw } from "vue";

export default {
  components: {
    UserSelect,
    Creators,
    OnClickOutside,
  },
  inject: {
    openSharingModal: { default: null },
  },
  props: {
    refcode: { type: String, required: false, default: null },
    collectionId: { type: String, required: false, default: null },
    label: { type: String, default: "Creators" },
    modelValue: {
      type: Array,
      required: false,
      default: () => [],
    },
  },
  emits: ["update:modelValue"],
  data() {
    return {
      isEditingCreators: false,
      outerDivRef: null,
      shadowValue: [],
    };
  },
  computed: {
    // computed setter to pass v-model through  component:
    value: {
      get() {
        return this.modelValue;
      },
      set(newValue) {
        this.$emit("update:modelValue", newValue);
      },
    },
  },
  watch: {
    async isEditingCreators(newValue, oldValue) {
      // Check we are leaving the editing state
      if (newValue === false && oldValue === true) {
        // Check that the permissions have actually changed
        if (JSON.stringify(toRaw(this.value)) === JSON.stringify(toRaw(this.shadowValue))) {
          return;
        }
        try {
          if (this.shadowValue.length == 0) {
            throw new Error("You must have at least one creator.");
          }
          const confirmed = await DialogService.confirm({
            title: "Update Permissions",
            message: `Are you sure you want to update the permissions of this ${
              this.collectionId ? "collection" : "item"
            }?`,
            type: "warning",
          });
          if (confirmed) {
            if (this.collectionId) {
              await updateCollectionPermissions(this.collectionId, this.shadowValue);
            } else {
              await updateItemPermissions(this.refcode, this.shadowValue);
            }
            this.$emit("update:modelValue", [...this.shadowValue]);
          } else {
            this.shadowValue = [...this.value];
          }
        } catch (error) {
          // Reset value to original
          DialogService.error({
            title: "Permission Update Failed",
            message: "Error updating permissions: " + error,
          });
          this.shadowValue = [...this.value];
        }
      }
    },
    modelValue: {
      immediate: true,
      handler(newVal) {
        const newArray = Array.isArray(newVal) ? [...newVal] : [];
        const currentArray = Array.isArray(this.shadowValue) ? this.shadowValue : [];

        if (JSON.stringify(currentArray) !== JSON.stringify(newArray)) {
          this.shadowValue = newArray;
        }
      },
    },
  },
  async mounted() {
    this.outerDivRef = this.$refs.outerdiv; // we need to get the editIcon's ref to be accessible in the template so we can exclude it from the ClickOutside
  },
  methods: {
    handleClick() {
      if (this.openSharingModal) {
        this.openSharingModal();
        return;
      }
      this.isEditingCreators = !this.isEditingCreators;
    },
  },
};
</script>

<style scoped>
.text-italic {
  opacity: 0.7;
}

#edit-icon {
  color: var(--color-text-secondary, grey);
}

.text-heavy {
  font-weight: 600;
}
</style>
