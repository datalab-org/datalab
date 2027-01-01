<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <label class="pr-2"><font-awesome-icon icon="project-diagram" /> Relationships</label>
  <div style="position: relative">
    <div
      v-if="isLoading"
      class="position-absolute w-100 h-100 top-0 start-0 d-flex justify-content-center align-items-center"
      style="background-color: var(--color-overlay, rgba(255, 255, 255, 0.7)); z-index: 100"
    >
      <div class="card p-3 shadow-sm">
        <div class="text-center">
          <font-awesome-icon
            :icon="['fa', 'sync']"
            class="fa-2x text-primary mb-2"
            :spin="true"
            aria-label="loading"
          />
          <p class="mb-0 fw-medium">Loading graph...</p>
        </div>
      </div>
    </div>
    <ItemGraph
      :graph-data="graphData"
      style="height: 200px; width: 100%; border: 1px solid transparent; border-radius: 5px"
      :default-graph-style="'elk-stress'"
      :show-options="false"
      :default-show-blocks="false"
      :include-blocks="false"
    />
  </div>
</template>

<script>
// import FormattedItemName from "@/components/FormattedItemName"
import { ItemGraph } from "@/utils/itemGraph.js";
import { getItemGraph } from "@/server_fetch_utils.js";

export default {
  components: {
    ItemGraph,
  },
  props: {
    item_id: { type: String, required: true },
  },
  data() {
    return {
      graphData: null,
      isLoading: true,
    };
  },
  mounted() {
    // Defer the graph fetch (and subsequent layout) until the browser is
    // idle, so it does not compete with the initial item and block loads
    const load = () => {
      this.isLoading = true;
      getItemGraph({ item_id: this.item_id })
        .then((graphData) => {
          this.graphData = graphData;
        })
        .finally(() => {
          this.isLoading = false;
        });
    };
    if (window.requestIdleCallback) {
      this.idleCallbackId = window.requestIdleCallback(load, { timeout: 2000 });
    } else {
      this.idleTimeoutId = setTimeout(load, 200);
    }
  },
  beforeUnmount() {
    if (this.idleCallbackId && window.cancelIdleCallback) {
      window.cancelIdleCallback(this.idleCallbackId);
    }
    if (this.idleTimeoutId) {
      clearTimeout(this.idleTimeoutId);
    }
  },
};
</script>
