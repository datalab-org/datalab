<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <DataBlockBase :item_id="item_id" :block_id="block_id">
    <template #controls>
      <div class="form-row mb-2">
        <div class="btn-group" role="group" aria-label="File selection mode">
          <button
            type="button"
            class="btn btn-outline-secondary"
            :class="{ active: mode === FILE_MODE.SINGLE }"
            @click="mode = FILE_MODE.SINGLE"
          >
            Single File
          </button>
          <button
            type="button"
            class="btn btn-outline-secondary"
            :class="{ active: mode === FILE_MODE.MULTI }"
            @click="mode = FILE_MODE.MULTI"
          >
            Multi File Stitch
          </button>
        </div>
      </div>
      <div class="form-row mb-2">
        <component
          :is="mode === FILE_MODE.MULTI ? 'FileMultiSelect' : 'FileSelectDropdown'"
          v-model="fileModel"
          :item_id="item_id"
          :block_id="block_id"
          :extensions="blockInfo.attributes.accepted_file_extensions"
          :update-block-on-change="false"
          @update:modelValue="onFileSelectionChange"
        />
      </div>
      <CollapsibleComparisonFileSelect
        v-model="pending_comparison_file_ids"
        :item_id="item_id"
        :block_id="block_id"
        :extensions="blockInfo.attributes.accepted_file_extensions"
        :exclude-file-ids="file_ids"
        :initially-expanded="pending_comparison_file_ids.length > 0"
        :show-apply-button="false"
      />
      <div class="form-row mt-2 mb-3">
        <button
          class="btn btn-primary btn-sm"
          :disabled="!hasPendingChanges"
          @click="applyAllSelections"
        >
          Apply Changes
        </button>
        <a v-if="bdf_url" :href="api_url + bdf_url" class="btn btn-secondary btn-sm ml-2" download
          >Export CSV (BDF)</a
        >
      </div>
      <div>
        <div class="form-row">
          <div class="input-group form-inline">
            <label class="mr-2"><b>Cycles to plot:</b></label>
            <input
              id="cycles-input"
              v-model="cyclesString"
              type="text"
              class="form-control"
              placeholder="e.g., 1-5, 7, 9-10. Starts at 1."
              :class="{ 'is-invalid': cycle_num_error }"
              @keydown.enter="
                parseCycleString();
                updateBlock();
              "
              @blur="
                parseCycleString();
                updateBlock();
              "
            />
            <span id="list-of-cycles" class="pl-3 pt-2">Showing cycles: {{ parsedCycles }}</span>
            <StyledTooltip anchor-class="info-anchor" :delay="300" pinnable>
              <template #anchor>
                <font-awesome-icon
                  :icon="['fas', 'info-circle']"
                  class="info-icon"
                  role="button"
                  tabindex="0"
                  aria-label="Toggle description of cycle selection"
                />
              </template>
              <template #content>
                Specify which cycles to plot. Use commas to separate individual cycles and hyphens
                for ranges. Leave empty or type 'all' to plot all cycles.
              </template>
            </StyledTooltip>
          </div>

          <div v-if="cycle_num_error" class="alert alert-danger mt-2 mx-auto">
            {{ cycle_num_error }}
          </div>
        </div>

        <div class="form-row mt-2">
          <div class="input-group form-inline">
            <label class="mr-2"><b>Mode:</b></label>
            <div class="btn-group">
              <div
                class="btn btn-default"
                :class="{ active: derivative_mode == 'final capacity' }"
                @click="
                  derivative_mode = derivative_mode == 'final capacity' ? null : 'final capacity';
                  updateBlock();
                "
              >
                Cycle Summary
              </div>
              <div
                class="btn btn-default"
                :class="{ active: derivative_mode == 'dQ/dV' }"
                @click="
                  derivative_mode = derivative_mode == 'dQ/dV' ? null : 'dQ/dV';
                  updateBlock();
                "
              >
                d<i>Q</i>/d<i>V</i>
              </div>
              <div
                class="btn btn-default"
                :class="{ active: derivative_mode == 'dV/dQ' }"
                @click="
                  derivative_mode = derivative_mode == 'dV/dQ' ? null : 'dV/dQ';
                  updateBlock();
                "
              >
                d<i>V</i>/d<i>Q</i>
              </div>
            </div>
          </div>
        </div>

        <div
          v-if="derivative_mode == 'dQ/dV' || derivative_mode == 'dV/dQ'"
          v-show="derivative_mode"
          class="row"
        >
          <div class="col-md slider" style="max-width: 250px">
            <input
              id="s_spline"
              v-model="s_spline"
              type="range"
              class="form-control-range"
              name="s_spline"
              min="1"
              max="10"
              step="0.2"
              @change="isReplotButtonDisplayed = true"
            />
            <label for="s_spline"> <span>Spline fit:</span> {{ -s_spline }} </label>
            <StyledTooltip anchor-class="info-anchor" :delay="300" pinnable>
              <template #anchor>
                <font-awesome-icon
                  :icon="['fas', 'info-circle']"
                  class="info-icon"
                  role="button"
                  tabindex="0"
                  aria-label="Toggle description of spline fit"
                />
              </template>
              <template #content>
                Smoothing parameter that determines how close the spline fits to the real data.
                Larger values result in a smoother fit with decreased detail.
              </template>
            </StyledTooltip>
          </div>
          <div class="col-md slider" style="max-width: 250px">
            <input
              id="win_size_1"
              v-model="win_size_1"
              type="range"
              class="form-control-range"
              name="win_size_1"
              min="501"
              max="1501"
              @change="isReplotButtonDisplayed = true"
            />
            <label for="win_size_1"> <span>Window Size 1:</span> {{ win_size_1 }} </label>
            <StyledTooltip anchor-class="info-anchor" :delay="300" pinnable>
              <template #anchor>
                <font-awesome-icon
                  :icon="['fas', 'info-circle']"
                  class="info-icon"
                  role="button"
                  tabindex="0"
                  aria-label="Toggle description of window size"
                />
              </template>
              <template #content>
                Window size for the Savitzky-Golay filter to apply to the derivatives.
              </template>
            </StyledTooltip>
          </div>
          <button
            v-show="isReplotButtonDisplayed"
            class="btn btn-default my-4"
            @click="updateBlock"
          >
            Recalculate
          </button>
        </div>
      </div>
    </template>

    <!-- Rendered in the plot slot so that any metadata/computed results sit alongside it -->
    <template #plot>
      <div :class="{ 'limited-width': bokehPlotLimitedWidth, blurry: isUpdating }">
        <BokehPlot v-if="bokehPlotData" :bokeh-plot-data="bokehPlotData" />
      </div>
    </template>
  </DataBlockBase>
</template>

<script>
import DataBlockBase from "@/components/datablocks/DataBlockBase";
import FileSelectDropdown from "@/components/FileSelectDropdown";
import FileMultiSelect from "@/components/FileMultiSelect";
import BokehPlot from "@/components/BokehPlot";
import CollapsibleComparisonFileSelect from "@/components/CollapsibleComparisonFileSelect";
import StyledTooltip from "@/components/StyledTooltip";

import { updateBlockFromServer } from "@/server_fetch_utils.js";
import { createComputedSetterForBlockField } from "@/field_utils.js";
import { API_URL } from "@/resources.js";

// File selection mode constants
const FILE_MODE = {
  SINGLE: "single",
  MULTI: "multi",
};

export default {
  components: {
    DataBlockBase,
    FileSelectDropdown,
    FileMultiSelect,
    BokehPlot,
    CollapsibleComparisonFileSelect,
    StyledTooltip,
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
  // Expose constants to template for use in Vue 3
  setup() {
    return {
      FILE_MODE,
      api_url: API_URL,
    };
  },
  data() {
    return {
      // Cycle input validation and display
      cycle_num_error: "",
      cyclesString: "",

      // UI state for tooltips and plot display (toggled by the "?" buttons)
      bokehPlotLimitedWidth: true,
      isReplotButtonDisplayed: false,

      // File selection staging area (what user has selected but not yet applied)
      pending_file_ids: [], // Multi-mode: selected files before "Apply Selection"
      pending_single_file_id: null, // Single-mode: selected file before "Apply Selection"
      pending_comparison_file_ids: [], // Comparison files before "Apply Comparison Files"

      // Mode memory (preserves selections when switching modes - session-only, not persisted)
      single_mode_file: null, // Last file selected in single mode, restored when switching back
      multi_mode_files: [], // Last files selected in multi mode, restored when switching back
    };
  },
  computed: {
    bokehPlotData() {
      return this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id]
        .bokeh_plot_data;
    },
    numberOfCycles() {
      return this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id]
        .number_of_cycles;
    },
    parsedCycles() {
      return this.all_cycles ? this.all_cycles : "all";
    },
    isUpdating() {
      return this.$store.state.updating[this.block_id];
    },
    blockInfo() {
      return this.$store.state.blocksInfos["cycle"];
    },
    fileModel: {
      get() {
        if (this.mode === FILE_MODE.MULTI) {
          return this.pending_file_ids;
        } else {
          return this.pending_single_file_id;
        }
      },
      set(val) {
        if (this.mode === FILE_MODE.MULTI) {
          this.pending_file_ids = Array.isArray(val) ? val : [val];
        } else {
          this.pending_single_file_id = val;
        }
      },
    },
    /**
     * True when the staged file/comparison selections differ from what is applied,
     * used to enable the "Apply Changes" button
     */
    hasPendingChanges() {
      const applied = this.file_ids || [];
      if (this.mode === FILE_MODE.MULTI) {
        if (!this.sameIds(this.pending_file_ids, applied)) return true;
      } else if ((this.pending_single_file_id || null) !== (applied[0] || null)) {
        return true;
      }
      return !this.sameIds(this.pending_comparison_file_ids, this.comparison_file_ids || []);
    },
    // normalizingMass() {
    //   return this.$store.all_item_data[this.item_id]["characteristic_mass"] || null;
    // },
    bdf_url() {
      const url =
        this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id].bdf_url;
      // Only link to files, as set by the server
      return /^\/files\/[0-9a-f]{24}\/[^/\\]+$/.test(url) ? url : null;
    },
    file_ids: createComputedSetterForBlockField("file_ids"),
    prev_file_ids: createComputedSetterForBlockField("prev_file_ids"),
    prev_single_file_id: createComputedSetterForBlockField("prev_single_file_id"),
    all_cycles: createComputedSetterForBlockField("cyclenumber"),
    s_spline: createComputedSetterForBlockField("s_spline"),
    win_size_1: createComputedSetterForBlockField("win_size_1"),
    derivative_mode: createComputedSetterForBlockField("derivative_mode"),
    characteristic_mass: createComputedSetterForBlockField("characteristic_mass"),
    mode: createComputedSetterForBlockField("mode"),
    comparison_file_ids: createComputedSetterForBlockField("comparison_file_ids"),
  },
  watch: {
    mode(newMode, oldMode) {
      this.handleModeSwitch(newMode, oldMode);
    },
  },
  mounted() {
    this.initializeMode();
    this.validateFileIds();
    this.initializeFileSelections();
    this.initializeComparisonFiles();
  },
  methods: {
    /**
     * Order-sensitive comparison of two lists of file IDs
     */
    sameIds(a, b) {
      return a.length === b.length && a.every((id, index) => id === b[index]);
    },

    /**
     * Initialize mode to default if not set
     */
    initializeMode() {
      if (!this.mode) {
        this.mode = FILE_MODE.SINGLE;
      }
    },

    /**
     * Ensure file_ids is always an array
     */
    validateFileIds() {
      if (!Array.isArray(this.file_ids)) {
        this.file_ids = [];
        console.warn("file_ids was not an array, resetting to empty array.");
      }
    },

    /**
     * Initialize file selections based on current mode from persisted file_ids
     */
    initializeFileSelections() {
      if (this.mode === FILE_MODE.MULTI) {
        // Multi mode: restore the file list from persisted file_ids
        this.pending_file_ids = this.file_ids.slice();
        this.multi_mode_files = this.file_ids.slice();
      } else {
        // Single mode: restore the single file from persisted file_ids
        this.pending_single_file_id = this.file_ids.length > 0 ? this.file_ids[0] : null;
        this.single_mode_file = this.pending_single_file_id;
      }
    },

    /**
     * Initialize comparison files from persisted state
     */
    initializeComparisonFiles() {
      if (this.comparison_file_ids && Array.isArray(this.comparison_file_ids)) {
        this.pending_comparison_file_ids = this.comparison_file_ids.slice();
      }
    },

    /**
     * Handle switching between single and multi file modes
     * Saves current mode's selection and restores the target mode's previous selection
     */
    handleModeSwitch(newMode, oldMode) {
      if (oldMode === FILE_MODE.SINGLE && newMode === FILE_MODE.MULTI) {
        this.saveAndRestoreSelection(FILE_MODE.SINGLE);
      } else if (oldMode === FILE_MODE.MULTI && newMode === FILE_MODE.SINGLE) {
        this.saveAndRestoreSelection(FILE_MODE.MULTI);
      }
    },

    /**
     * Save the current mode's selection and restore the target mode's selection
     */
    saveAndRestoreSelection(fromMode) {
      if (fromMode === FILE_MODE.SINGLE) {
        // Save single mode selection
        this.single_mode_file = this.pending_single_file_id;
        // Restore multi mode selection
        this.pending_file_ids = this.multi_mode_files.slice();
      } else {
        // Save multi mode selection
        this.multi_mode_files = this.pending_file_ids.slice();
        // Restore single mode selection
        this.pending_single_file_id = this.single_mode_file;
      }
    },

    parseCycleString() {
      let cyclesString = this.cyclesString.replace(/\s/g, "");
      this.cycle_num_error = null;
      var cycle_regex = /^(\d+(-\d+)?,)*(\d+(-\d+)?)$/g;
      if (cyclesString.match(/^ *$/) !== null || cyclesString.toLowerCase() == "all") {
        this.all_cycles = null;
        return;
      } else if (!cycle_regex.test(cyclesString)) {
        this.cycle_num_error = `Invalid input '${cyclesString}', please enter comma-separated values or hyphen-separated ranges, e.g., '1, 2, 5-10'.`;
        return;
      }
      let cycle_string_sections = cyclesString.split(",");
      var all_cycles = [];
      for (const section of cycle_string_sections) {
        let split_section = section.split("-");
        if (split_section.length == 1) {
          let value = parseInt(split_section[0]);
          if (value < 1) {
            this.cycle_num_error = `Invalid input '${cyclesString}', cycle numbers start at 1.`;
            return;
          }
          all_cycles.push(parseInt(split_section[0]));
        } else {
          let upper_range = parseInt(split_section[1]);
          let lower_range = parseInt(split_section[0]);
          if (lower_range < 1) {
            this.cycle_num_error = `Invalid input '${cyclesString}', cycle numbers start at 1.`;
            return;
          }
          for (
            let j = Math.min(lower_range, upper_range);
            j <= Math.max(lower_range, upper_range);
            j++
          ) {
            all_cycles.push(j);
          }
        }
      }

      this.all_cycles = all_cycles;
    },
    /**
     * Update file_ids from pending selections based on current mode
     * Also updates mode memory to preserve selection when switching modes
     */
    updateFileIds() {
      if (this.mode === FILE_MODE.MULTI) {
        this.file_ids = this.pending_file_ids.slice();
        this.multi_mode_files = this.pending_file_ids.slice();
      } else {
        this.file_ids = this.pending_single_file_id ? [this.pending_single_file_id] : [];
        this.single_mode_file = this.pending_single_file_id;
      }
    },

    /**
     * Auto-update handler for file selection changes
     * In single mode: immediately applies the selection
     * In multi mode: only stages the selection (user must click "Apply Selection")
     */
    onFileSelectionChange() {
      if (this.mode === FILE_MODE.SINGLE) {
        this.updateFileIds();
        this.updateBlock();
      }
      // In multi mode, just stage the selection (don't auto-update)
    },

    /**
     * Apply all pending changes (file selection and comparison files)
     * Used by the consolidated "Apply Changes" button
     */
    applyAllSelections() {
      this.updateFileIds();
      this.comparison_file_ids = this.pending_comparison_file_ids.slice();
      this.updateBlock();
    },
    updateBlock() {
      updateBlockFromServer(
        this.item_id,
        this.block_id,
        this.$store.state.all_item_data[this.item_id]["blocks_obj"][this.block_id],
      )
        .then(() => {
          this.bokehPlotLimitedWidth = this.derivative_mode != "dQ/dV";
          this.isReplotButtonDisplayed = false;
        })
        .catch((error) => {
          console.error("Error updating block:", error);
        });
    },
  },
};
</script>

<style scoped>
#list-of-cycles {
  color: var(--color-text-secondary, grey);
}

#cycles-input {
  max-width: 14em;
}

.blurry {
  filter: blur(5px);
}

.limited-width {
  max-width: 100%;
}

.slider {
  margin-top: 2rem;
}

.btn-default:hover {
  background-color: var(--color-surface-alt, #eee);
}

.slider span {
  text-decoration: none;
}

/* Keep the icon centred against the input rather than stretching with the
   flex row of `.input-group`, which left it sitting high next to the label. */
::v-deep(.info-anchor) {
  display: inline-flex;
  align-items: center;
  align-self: center;
  margin-left: 0.5rem;
}

/* Matches the info icon used in the block header (see TooltipIcon.vue) */
.info-icon {
  cursor: pointer;
}

.info-icon:hover {
  color: var(--color-accent, cornflowerblue);
}
</style>
