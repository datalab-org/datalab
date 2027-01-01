<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div :id="`block-${block_id}`" ref="thisDataBlock" class="data-block">
    <div class="datablock-header collapsible" :class="{ expanded: isExpanded }">
      <font-awesome-icon
        :icon="['fas', 'chevron-right']"
        fixed-width
        class="collapse-arrow"
        @click="toggleExpandBlock"
      />
      <font-awesome-icon :icon="['fas', 'cubes']" fixed-width />
      <input v-model="BlockTitle" class="form-control-plaintext block-title" type="text" />
      <span class="blocktype-label ml-auto mr-3 d-inline" style="white-space: nowrap">
        {{ blockType }}
      </span>
      <span v-if="blockInfo" class="block-header-icon">
        <BlockTooltip :block-info="blockInfo" :show-icon="true" />
      </span>
      <font-awesome-icon
        :icon="['fa', 'sync']"
        class="block-header-icon"
        :class="{ spin: isUpdating }"
        aria-label="updateBlock"
        @click="updateBlock"
      />
      <font-awesome-icon
        v-if="displayIndex != 0"
        :icon="['fas', 'arrow-up']"
        class="block-header-icon"
        @click="swapUp"
      />
      <font-awesome-icon
        v-if="displayIndex != displayOrder.length - 1"
        :icon="['fas', 'arrow-down']"
        class="block-header-icon"
        @click="swapDown"
      />
      <font-awesome-icon
        :icon="['fas', 'times']"
        class="block-header-icon delete-block-button"
        @click="deleteThisBlock"
      />
    </div>

    <div
      ref="datablockContent"
      :style="{ 'max-height': contentMaxHeight }"
      class="datablock-content position-relative"
    >
      <!-- Show any warnings or errors reported by the block -->
      <div
        v-if="block.errors"
        ref="errorsContent"
        class="alert alert-danger d-flex align-items-center ml-3"
        :class="{ expanded: isErrorsExpanded }"
        role="alert"
      >
        <font-awesome-icon
          :icon="['fas', 'chevron-right']"
          fixed-width
          class="collapse-arrow"
          @click="toggleExpandErrors"
        />
        <ul v-if="isErrorsExpanded" class="fa-ul">
          <li v-for="(error, index) in block.errors.slice(0, 5)" :key="index">
            <font-awesome-icon class="fa-li" icon="exclamation-circle" />
            {{ error }}
          </li>
          <p v-if="block.errors.length > 5">
            And {{ block.errors - 5 }} more error{{ block.errors.length - 5 > 1 ? "s" : "" }} ...
          </p>
        </ul>
        <ul v-if="!isErrorsExpanded" class="fa-ul">
          <li>
            <font-awesome-icon class="fa-li" icon="exclamation-circle" />
            {{ block.errors.length }} error(s) (click to expand)
          </li>
        </ul>
      </div>
      <div
        v-if="block.warnings"
        ref="warningsContent"
        class="alert alert-warning d-flex align-items-center ml-3"
        :class="{ expanded: isWarningsExpanded }"
        role="alert"
      >
        <font-awesome-icon
          :icon="['fas', 'chevron-right']"
          fixed-width
          class="collapse-arrow"
          @click="toggleExpandWarnings"
        />
        <ul v-if="isWarningsExpanded" class="fa-ul">
          <li v-for="(warning, index) in block.warnings.slice(0, 5)" :key="index">
            <font-awesome-icon class="fa-li" icon="exclamation-triangle" />
            {{ warning }}
          </li>
          <p v-if="block.warnings.length > 5">
            And {{ block.warnings.length - 5 }} more warning{{
              block.warnings.length - 5 > 1 ? "s" : ""
            }}
            ...
          </p>
        </ul>
        <ul v-if="!isWarningsExpanded" class="fa-ul">
          <li>
            <font-awesome-icon class="fa-li" icon="exclamation-triangle" />
            {{ block.warnings.length }} warning(s) (click to expand)
          </li>
        </ul>
      </div>
      <div v-if="processingStages" class="alert alert-info ml-3 py-2" role="alert">
        <div
          class="d-flex align-items-center"
          style="cursor: pointer"
          @click="isStagesExpanded = !isStagesExpanded"
        >
          <font-awesome-icon
            :icon="['fas', 'chevron-right']"
            fixed-width
            class="collapse-arrow-sm mr-2"
            :class="{ rotated: isStagesExpanded }"
          />
          <font-awesome-icon :icon="['fa', 'sync']" :spin="true" class="mr-2" />
          <span class="fw-medium">{{ latestStageMessage }}</span>
        </div>
        <ul v-if="isStagesExpanded" class="list-unstyled mb-0 mt-2 ml-4">
          <li v-for="(stage, index) in processingStages" :key="index" class="small text-muted">
            <span class="font-monospace mr-2">{{ formatStageTime(stage.timestamp) }}</span>
            {{ stage.message }}
          </li>
        </ul>
      </div>
      <div
        v-if="showOverlay"
        class="position-absolute w-100 h-100 top-0 start-0 d-flex justify-content-center align-items-center"
        style="background-color: var(--color-overlay, rgba(255, 255, 255, 0.7)); z-index: 100"
        data-testid="loading-overlay"
      >
        <div class="card p-3 shadow-sm">
          <div class="text-center">
            <font-awesome-icon
              :icon="['fa', 'sync']"
              class="fa-2x text-primary mb-2"
              :spin="true"
              aria-label="loading"
            />
            <p class="mb-0 fw-medium">Loading data...</p>
          </div>
        </div>
      </div>
      <slot name="controls"></slot>

      <div v-if="hasMetadata || hasComputed" class="mt-2 mb-2">
        <span
          class="metadata-toggle d-inline-flex align-items-center"
          role="button"
          tabindex="0"
          :aria-expanded="metadataShown ? 'true' : 'false'"
          @click="metadataShown = !metadataShown"
          @keyup.enter="metadataShown = !metadataShown"
        >
          <font-awesome-icon
            :icon="['fas', 'chevron-right']"
            fixed-width
            class="collapse-arrow-sm mr-1"
            :class="{ rotated: metadataShown }"
          />
          Metadata
        </span>
      </div>

      <div v-if="$slots.plot || hasMetadata || hasComputed" class="row mt-2">
        <div
          :class="
            (hasMetadata || hasComputed) && metadataShown
              ? 'col-xl-8 col-lg-8 col-md-12'
              : 'col-xl-9 col-lg-10 col-md-11 mx-auto'
          "
        >
          <slot name="plot"></slot>
        </div>

        <div
          v-if="(hasMetadata || hasComputed) && metadataShown"
          class="col-xl-4 col-lg-4 col-md-12"
        >
          <slot name="metadata" :metadata="block.metadata" :computed-data="block.computed">
            <MetadataViewer :metadata="block.metadata" :computed-data="block.computed" />
          </slot>
        </div>
      </div>

      <slot></slot>
      <TiptapInline v-model="BlockDescription" data-testid="block-description"></TiptapInline>
    </div>
  </div>
</template>

<script>
/**
 * DataBlockBase - A base component for all data blocks.
 *
 * This component is used to create a data block that can be expanded, collapsed,
 * moved, deleted and annotated with a title and description.
 *
 */
import { DialogService } from "@/services/DialogService";

import { createComputedSetterForBlockField } from "@/field_utils.js";
import TiptapInline from "@/components/TiptapInline";
import BlockTooltip from "@/components/BlockTooltip";
import MetadataViewer from "@/components/MetadataViewer";

import { deleteBlock, updateBlockFromServer } from "@/server_fetch_utils";

export default {
  components: {
    TiptapInline,
    BlockTooltip,
    MetadataViewer,
  },
  props: {
    item_id: {
      type: String,
      required: true,
    },
    block_id: {
      type: String,
      required: true,
    },
  },
  data() {
    return {
      isExpanded: true,
      contentMaxHeight: "none",
      padding_height: 18,
      isErrorsExpanded: true,
      isWarningsExpanded: true,
      isStagesExpanded: false,
      metadataShown: true,
    };
  },
  watch: {
    // Showing or hiding the metadata panel changes the width of the plot
    // column. Bokeh lays its plots out once and only recomputes on a window
    // resize, so without this the plot stays at its old width and is clipped
    // until the user happens to resize the browser.
    metadataShown() {
      this.notifyLayoutChange();
    },
    hasMetadata() {
      this.notifyLayoutChange();
    },
    hasComputed() {
      this.notifyLayoutChange();
    },
  },
  computed: {
    block() {
      return this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id];
    },
    blockType() {
      try {
        return this.block["blocktype"];
      } catch {
        return "Block type not found";
      }
    },
    displayOrder() {
      return this.$store.state.all_item_data[this.item_id].display_order;
    },
    displayIndex() {
      // var display_order = this.$store.state.all_item_data[this.item_id].display_order
      return this.displayOrder.indexOf(this.block_id);
    },
    isUpdating() {
      return this.$store.state.updatingDelayed[this.block_id];
    },
    blockInfo() {
      return this.$store.state.blocksInfos?.[this.blockType];
    },
    showOverlay() {
      return this.isUpdating && this.isExpanded;
    },
    BlockTitle: createComputedSetterForBlockField("title"),
    BlockDescription: createComputedSetterForBlockField("freeform_comment"),
    processingStages() {
      return this.$store.state.block_infos[this.block_id];
    },
    latestStageMessage() {
      if (!this.processingStages || this.processingStages.length === 0) return "";
      return this.processingStages[this.processingStages.length - 1].message;
    },
    hasMetadata() {
      return this.block?.metadata && Object.keys(this.block.metadata).length > 0;
    },
    hasComputed() {
      return this.block?.computed && Object.keys(this.block.computed).length > 0;
    },
  },
  mounted() {
    // this is to help toggleExpandBlock() work properly. Resets contentMaxHeight to "none"
    // after expand transition finishes so that height can be set automatically if content changes
    var content = this.$refs.datablockContent;
    content.addEventListener("transitionend", () => {
      if (this.isExpanded) {
        this.contentMaxHeight = "none";
      }
    });
    document.addEventListener("block-event", this.handleBokehEvent);
  },
  beforeUnmount() {
    document.removeEventListener("block-event", this.handleBokehEvent);
  },
  methods: {
    notifyLayoutChange() {
      // Wait for the DOM update and then for the browser to apply the new
      // column widths, otherwise Bokeh re-measures against the old layout.
      this.$nextTick(() => {
        window.requestAnimationFrame(() => {
          window.dispatchEvent(new Event("resize"));
        });
      });
    },
    formatStageTime(timestamp) {
      const d = new Date(timestamp);
      return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    },
    async updateBlock() {
      await updateBlockFromServer(this.item_id, this.block_id, this.block).catch((error) => {
        console.error("Error updating block:", error);
      });
    },
    async handleBokehEvent(event) {
      // Only handle events for this specific block
      if (event.detail.block_id !== this.block_id) {
        return;
      }

      console.log("handlingBokehEvent", event.detail, "for block", this.block_id);

      updateBlockFromServer(
        this.item_id,
        this.block_id,
        this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id],
        event.detail,
      ).catch((error) => {
        console.error("Error updating block:", error);
      });
    },
    async deleteThisBlock() {
      const confirmed = await DialogService.confirm({
        title: "Delete Block",
        message: "Are you sure you want to delete this block?",
        type: "warning",
      });
      if (confirmed) {
        deleteBlock(this.item_id, this.block_id);
      }
    },
    swapUp() {
      this.$store.commit("swapBlockDisplayOrder", {
        item_id: this.item_id,
        index1: this.displayIndex,
        index2: this.displayIndex - 1,
      });
    },
    swapDown() {
      console.log("swapDown clicked!");
      this.$store.commit("swapBlockDisplayOrder", {
        item_id: this.item_id,
        index1: this.displayIndex,
        index2: this.displayIndex + 1,
      });
      // document.getElementById(this.block_id).scrollIntoView({behavior:'smooth'}) // doesn't work
    },
    toggleExpandBlock() {
      var content = this.$refs.datablockContent;
      console.log(this.contentMaxHeight);
      if (!this.isExpanded) {
        this.contentMaxHeight = content.scrollHeight + 2 * this.padding_height + "px";
        this.isExpanded = true;
      } else {
        requestAnimationFrame(() => {
          //must be an arrow function so that 'this' is still accessible!
          this.contentMaxHeight = content.scrollHeight + "px";
          requestAnimationFrame(() => {
            this.contentMaxHeight = "0px";
            this.isExpanded = false;
          });
        });
      }
    },
    toggleExpandErrors() {
      var content = this.$refs.errorsContent;
      if (!this.isErrorsExpanded) {
        this.errorsMaxHeight = content.scrollHeight + 2 * this.padding_height + "px";
        this.isErrorsExpanded = true;
      } else {
        requestAnimationFrame(() => {
          this.errorsMaxHeight = content.scrollHeight + "px";
          requestAnimationFrame(() => {
            this.errorsMaxHeight = "0px";
            this.isErrorsExpanded = false;
          });
        });
      }
    },
    toggleExpandWarnings() {
      var content = this.$refs.warningsContent;
      if (!this.isWarningsExpanded) {
        this.warningsMaxHeight = content.scrollHeight + 2 * this.padding_height + "px";
        this.isWarningsExpanded = true;
      } else {
        requestAnimationFrame(() => {
          this.warningsMaxHeight = content.scrollHeight + "px";
          requestAnimationFrame(() => {
            this.warningsMaxHeight = "0px";
            this.isWarningsExpanded = false;
          });
        });
      }
    },
  },
};
</script>

<style scoped>
.data-block {
  padding-bottom: 18px;
}

ul {
  margin-bottom: 0;
}

/* Style the button that is used to open and close the collapsible content */
.datablock-header {
  display: flex;
  align-items: center;
  font-size: large;
  height: 35px;
}

.blocktype-label {
  font-style: italic;
  color: var(--color-text-secondary, grey);
}

.collapsible {
  background-color: var(--color-surface-alt, #eee);
  color: var(--color-text, #444);
  /*cursor: pointer;*/
  /*padding: 6px;*/
  width: 100%;
  border: 1px solid var(--color-border, #ccc);
  text-align: left;
  outline: none;
  border-radius: var(--radius, 3px);
}

.block-title {
  margin-left: 1em;
  font-size: large;
  font-weight: 500;
}

/* Add a background color to the button if it is clicked on (add the .active class with JS), and when you move the mouse over it (hover) */
/*.active, .collapsible:hover {
  background-color: var(--color-surface-alt, #ccc);
}*/

/* Style the collapsible content. */
.datablock-content {
  background-color: var(--color-surface, white);
  /*border: 1px solid #ccc;*/
  border-radius: var(--radius, 3px);
  max-height: 0px;
  padding: 0px 18px;
  overflow: hidden;
  transition:
    max-height 0.4s ease,
    padding 0.4s ease;
}

/*this is a sibling selector, selects the div directly after expanded*/
.expanded + div {
  padding: 18px 18px;
  max-height: none;
}

.collapse-arrow {
  font-size: large;
  margin-left: 10px;
  margin-right: 10px;
  color: var(--color-accent, #004175);
  transition: all 0.4s;
}

.collapse-arrow:hover {
  color: var(--color-accent-hover, #7ca7ca);
}

/* expanded is on the parent (the header) */
.expanded .collapse-arrow {
  -webkit-transform: rotate(90deg);
  -moz-transform: rotate(90deg);
  transform: rotate(90deg);
}

.metadata-toggle {
  cursor: pointer;
  font-size: 0.85rem;
  color: var(--color-text-secondary, #6c757d);
}

.metadata-toggle:hover {
  color: var(--color-accent, #004175);
}

.collapse-arrow-sm {
  transition: transform 0.2s;
  font-size: 0.8em;
}

.collapse-arrow-sm.rotated {
  transform: rotate(90deg);
}

.block-header-icon {
  font-size: large;
  color: var(--color-accent, #004175);
  /*margin-left: auto;*/
  margin-right: 10px;
  cursor: pointer;
}

.block-header-icon:hover {
  color: var(--color-accent-hover, #7ca7ca);
}

.spin {
  animation: spin 2s linear infinite;
}

@keyframes spin {
  0% {
    transform: rotate(0deg);
  }
  100% {
    transform: rotate(360deg);
  }
}

/*#collapse_icon {
  margin: -50px 0px;
}
*/
</style>
