<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div v-if="showOptions" class="sidebar ml-4">
    <div class="mb-2">
      <input
        id="graph-filter"
        v-model="filterText"
        type="search"
        class="form-control"
        placeholder="Filter by refcode, name or type"
        aria-label="Filter graph"
      />
      <small v-if="filterText.trim()" class="text-muted">
        {{ matchCount ? `${matchCount} match${matchCount == 1 ? "" : "es"}` : "no matches" }}
      </small>
    </div>
    <button
      class="btn btn-default options-button mb-2"
      @click="optionsDisplayed = !optionsDisplayed"
    >
      configure
    </button>
    <div v-show="optionsDisplayed">
      <label for="graph-style"
        >Graph layout:
        <font-awesome-icon v-show="layoutIsRunning" class="ml-2 text-muted" icon="spinner" spin
      /></label>
      <div id="graph-style" class="btn-group mr-2" role="group">
        <button
          :class="graphStyle == 'euler' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'euler';
            updateAndRunLayout();
          "
        >
          euler
        </button>
        <button
          :class="graphStyle == 'cola' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'cola';
            updateAndRunLayout();
          "
        >
          cola
        </button>
        <button
          :class="graphStyle == 'fcose' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'fcose';
            updateAndRunLayout();
          "
        >
          fCoSE
        </button>
        <button
          :class="graphStyle == 'elk-disco' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'elk-disco';
            updateAndRunLayout();
          "
        >
          pack
        </button>
        <button
          :class="graphStyle == 'random' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'random';
            updateAndRunLayout();
          "
        >
          random
        </button>
        <button
          :class="graphStyle == 'elk-stress' ? 'btn btn-default active' : 'btn btn-default'"
          @click="
            graphStyle = 'elk-stress';
            updateAndRunLayout();
          "
        >
          stress (slow)
        </button>
      </div>

      <label for="ignore-items">Ignore connections to items:</label>
      <ItemSelect
        id="ignore-items"
        v-model="ignoreItems"
        multiple
        @option:selected="removeItemFromGraph"
        @option:deselected="readdItemToGraph"
      />

      <template v-if="!hideCollections">
        <label for="ignore-collections">Ignore connections to collections:</label>
        <CollectionSelect
          id="ignore-collections"
          v-model="ignoreCollections"
          multiple
          @option:selected="removeItemFromGraph"
          @option:deselected="readdItemToGraph"
        />
      </template>

      <div class="form-group form-check mt-3">
        <input id="show-labels" v-model="showLabels" class="form-check-input" type="checkbox" />
        <label class="form-check-label" for="show-labels"> show labels </label>
      </div>
      <div v-if="showLabels" class="form-group form-check mt-3">
        <input
          id="label-starting-materials-by-name"
          v-model="labelStartingMaterialsByName"
          class="form-check-input"
          type="checkbox"
        />
        <label class="form-check-label" for="label-starting-materials-by-name">
          label starting materials by name</label
        >
      </div>
      <div v-if="showLabels" class="form-group form-check mt-3">
        <input
          id="label-items-by-name"
          v-model="labelItemsByName"
          class="form-check-input"
          type="checkbox"
        />
        <label class="form-check-label" for="label-items-by-name">
          label samples/cells by name</label
        >
      </div>
      <div v-if="includeBlocks" class="form-group form-check mt-3">
        <input id="show-blocks" v-model="showBlocks" class="form-check-input" type="checkbox" />
        <label class="form-check-label" for="show-blocks"> show data blocks </label>
      </div>
      <div v-if="showCollections !== null" class="form-group form-check mt-3">
        <input
          id="show-collections"
          :checked="showCollections"
          class="form-check-input"
          type="checkbox"
          @change="$emit('update:showCollections', $event.target.checked)"
        />
        <label class="form-check-label" for="show-collections"> show collections </label>
      </div>
    </div>
  </div>
  <div id="cy" ref="cyContainer" v-bind="$attrs" :data-layout-running="layoutIsRunning" />
</template>

<script>
import ItemSelect from "@/components/ItemSelect.vue";
import CollectionSelect from "@/components/CollectionSelect.vue";
import { itemTypes, HIDE_COLLECTIONS } from "@/resources.js";
import cytoscape from "cytoscape";
import cola from "cytoscape-cola";
import elk from "cytoscape-elk";
import euler from "cytoscape-euler";
import fcose from "cytoscape-fcose";

cytoscape.use(cola);
cytoscape.use(euler);
cytoscape.use(fcose);

// elk computes its layout asynchronously and its stop() does nothing, so a stopped layout
// would still position its nodes on finishing, failing if the graph has been destroyed.
// Record that it was stopped, and ignore its late result.
cytoscape.use((register) =>
  elk((type, name, ElkLayout) => {
    ElkLayout.prototype.stop = function () {
      this.stopped = true;
      return this;
    };
    register(type, name, ElkLayout);
  }),
);
const collectionPrototype = Object.getPrototypeOf(cytoscape({ headless: true }).collection());
const { layoutPositions } = collectionPrototype;
collectionPrototype.layoutPositions = function (layout, ...args) {
  return layout.stopped ? this : layoutPositions.call(this, layout, ...args);
};

const layoutOptions = {
  "elk-disco": {
    name: "elk",
    animate: "end",
    animationDuration: 1000,
    elk: {
      algorithm: "disco",
    },
  },
  random: {
    name: "random",
  },
  "elk-stress": {
    name: "elk",
    animate: "end",
    animationDuration: 300,
    elk: {
      algorithm: "stress",
      // ELK has no way to cap layout time (maxSimulationTime), so bound the run with an iteration limit
      "elk.stress.iterationLimit": 1000,
    },
  },
  cola: {
    name: "cola",
    animate: "end",
    animationDuration: 300,
    centerGraph: false,
    maxSimulationTime: 4000,
  },
  euler: {
    name: "euler",
    animate: "end",
    animationDuration: 300,
    pull: 0.002,
    maxSimulationTime: 4000,
  },
  fcose: {
    name: "fcose",
    animate: "end",
    animationDuration: 300,
    randomize: false,
    packComponents: true,
  },
};

export default {
  name: "ItemGraph",
  components: {
    ItemSelect,
    CollectionSelect,
  },
  props: {
    graphData: {
      type: Object,
      default: null,
    },
    defaultGraphStyle: {
      type: String,
      default: "euler",
    },
    showOptions: {
      type: Boolean,
      default: true,
    },
    // Whether every node is labelled; otherwise only the hovered node is. Labels are
    // the most expensive part of drawing large graphs.
    defaultShowLabels: {
      type: Boolean,
      default: true,
    },
    defaultShowBlocks: {
      type: Boolean,
      default: false,
    },
    // When false, block nodes are stripped from the graph data before the
    // cytoscape instance is created, so they cost nothing during layout
    // (unlike defaultShowBlocks, which only hides them)
    includeBlocks: {
      type: Boolean,
      default: false,
    },
    // Whether collections are shown as nodes linked to their items. The parent fetches
    // the graph, so it handles the change (`v-model:show-collections`); when null, the
    // option is not offered.
    showCollections: {
      type: Boolean,
      default: null,
    },
  },
  emits: ["update:showCollections"],
  data() {
    return {
      graphStyle: this.defaultGraphStyle,
      optionsDisplayed: false,
      ignoreItems: [],
      removedNodeData: {},
      ignoreCollections: [],
      hideCollections: HIDE_COLLECTIONS,
      labelStartingMaterialsByName: true,
      labelItemsByName: false,
      showLabels: this.defaultShowLabels,
      showBlocks: this.defaultShowBlocks,
      layoutIsRunning: true,
      filterText: "",
      matchCount: 0,
      filterTimeout: null,
    };
  },

  watch: {
    graphData() {
      this.generateCyNetworkPlot();
    },
    labelStartingMaterialsByName() {
      // Replaces the whole stylesheet, so toggling doesn't accumulate rules.
      this.cy && this.cy.style(this.buildStylesheet());
    },
    labelItemsByName() {
      this.cy && this.cy.style(this.buildStylesheet());
    },
    showLabels() {
      this.cy && this.cy.style(this.buildStylesheet());
    },
    showBlocks() {
      this.applyVisibility();
    },
    filterText() {
      clearTimeout(this.filterTimeout);
      this.filterTimeout = setTimeout(() => this.applyVisibility(), 300);
    },
  },
  mounted() {
    if (this.graphData) {
      this.$nextTick(() => {
        this.generateCyNetworkPlot();
      });
    }
  },
  async created() {
    if (typeof this.cy !== "undefined") {
      this.generateCyNetworkPlot();
    }
  },
  beforeUnmount() {
    clearTimeout(this.filterTimeout);
    this.stopLayout();
    if (this.cy) {
      this.cy.destroy();
    }
  },
  methods: {
    removeItemFromGraph(event) {
      const itemToIgnore = event[event.length - 1];
      const id = itemToIgnore.item_id || `Collection: ${itemToIgnore.collection_id}`;
      const node = this.cy.$(`node[id="${id}"]`);
      console.log(event, id, node);
      if (node) {
        this.removedNodeData[id] = this.cy.remove(node.union(node.connectedEdges()));
      }
    },
    readdItemToGraph(event) {
      const id = event.item_id || `Collection: ${event.collection_id}`;
      if (this.removedNodeData && this.removedNodeData[id]) {
        this.removedNodeData[id].restore();
        delete this.removedNodeData[id];
        if (this.filterText.trim()) {
          this.applyVisibility();
        }
      }
    },
    // Single place that decides which nodes are shown: hides block nodes unless
    // requested, and with a filter, shows only matching nodes and their neighbours.
    applyVisibility() {
      if (!this.cy) {
        return;
      }
      let candidates = this.cy.nodes();
      if (!this.showBlocks) {
        candidates = candidates.filter('[type != "blocks"]');
      }
      this.cy.nodes().removeClass("filter-match");

      let visible = candidates;
      const query = this.filterText.trim().toLowerCase();
      if (query) {
        const matched = candidates.filter((node) =>
          ["id", "name", "type"].some((key) =>
            String(node.data(key) ?? "")
              .toLowerCase()
              .includes(query),
          ),
        );
        matched.addClass("filter-match");
        this.matchCount = matched.length;
        visible = matched.union(matched.neighborhood("node")).intersection(candidates);
      }

      this.cy.elements().hide();
      visible.show();
      visible.edgesWith(visible).show();
      if (visible.nonempty()) {
        this.updateAndRunLayout();
      }
    },
    updateAndRunLayout() {
      this.stopLayout();
      this.layoutIsRunning = true;
      // Lay out only what is shown: hidden elements (e.g. block nodes, when blocks are
      // not shown) would otherwise still take part in the layout.
      this.layout = this.cy.elements(":visible").layout(layoutOptions[this.graphStyle]);
      this.layout.run();
    },
    stopLayout() {
      this.layout && this.layout.stop();
      this.layout = null;
    },
    /**
     * The whole graph style as a stylesheet, so that cytoscape can share computed
     * styles between elements rather than holding per-element overrides.
     * Later rules take precedence over earlier ones.
     */
    buildStylesheet() {
      const byName = (enabled) => (enabled ? "data(name)" : "data(id)");
      const typeColours = Object.entries(itemTypes)
        .filter(([, info]) => info && info.navbarColor)
        .flatMap(([type, info]) => [
          {
            selector: `node[type = "${type}"]`,
            style: { "background-color": info.navbarColor },
          },
          {
            selector: `node[type = "${type}"][?special]`,
            style: { "background-color": info.lightColor || info.navbarColor },
          },
        ]);
      return [
        {
          selector: "node",
          style: {
            label: "data(id)",
            shape: "ellipse",
            "border-width": 0,
            "border-color": "grey",
            // Text is the most expensive thing to draw; skip labels too small to read.
            "min-zoomed-font-size": 10,
          },
        },
        {
          selector: 'node[type = "starting_materials"]',
          style: { label: byName(this.labelStartingMaterialsByName) },
        },
        {
          selector: 'node[type = "samples"], node[type = "cells"]',
          style: { label: byName(this.labelItemsByName) },
        },
        {
          selector: 'node[shape = "triangle"]',
          style: { shape: "triangle" },
        },
        {
          selector: 'node[type = "blocks"]',
          style: { label: "data(name)", shape: "rectangle", width: 20, height: 20 },
        },
        ...typeColours,
        {
          selector: "node[?special]",
          style: { "border-width": 2 },
        },
        // Without labels, only the hovered node is labelled (by name).
        ...(this.showLabels ? [] : [{ selector: "node", style: { label: "" } }]),
        {
          // halo around nodes matching the text filter
          selector: "node.filter-match",
          style: {
            "underlay-color": "#f0ad4e",
            "underlay-opacity": 0.6,
            "underlay-padding": 8,
          },
        },
        {
          selector: "node.hovered",
          style: {
            opacity: 0.8,
            "border-width": 3,
            "border-color": "black",
            ...(this.showLabels ? {} : { label: "data(id)", "min-zoomed-font-size": 0 }),
          },
        },
        ...(this.showLabels
          ? []
          : [{ selector: "node.hovered[name]", style: { label: "data(name)" } }]),
        {
          // Undirected straight lines: haystack edges are the cheapest to draw.
          selector: "edge",
          style: {
            width: 2,
            "line-color": "#9dbaea",
            "curve-style": "haystack",
            "haystack-radius": 0,
          },
        },
        {
          // Haystack edges can't draw loops.
          selector: "edge:loop",
          style: { "curve-style": "bezier" },
        },
      ];
    },
    generateCyNetworkPlot() {
      if (!this.graphData) {
        return;
      }
      const cyElement = this.$refs.cyContainer;
      if (!cyElement) {
        console.warn("Cytoscape container not ready");
        return;
      }
      // Destroy any previous instance so its (possibly still-running) layout
      // does not keep going headlessly after losing the container.
      if (this.cy) {
        this.stopLayout();
        this.cy.destroy();
      }

      // Filter nodes based on whether blocks are requested
      let nodes = this.graphData.nodes || [];
      if (!this.includeBlocks) {
        nodes = nodes.filter((n) => n.data.type !== "blocks");
      }
      const nodeIds = new Set(nodes.map((n) => n.data.id));
      // also drops any edges to filtered-out block nodes
      const validEdges = (this.graphData.edges || []).filter(
        (e) => nodeIds.has(e.data.source) && nodeIds.has(e.data.target),
      );
      this.cy = cytoscape({
        container: this.$refs.cyContainer,
        elements: { nodes: nodes, edges: validEdges },
        userPanningEnabled: true,
        minZoom: 0.05,
        maxZoom: 1,
        animatedZooming: false,
        userZoomingEnabled: true,
        wheelSensitivity: 0.5,
        boxSelectionEnabled: false,
        // Rendering shortcuts for large graphs: pan and zoom a cached image of the
        // graph rather than redrawing it, and hide edges while doing so.
        textureOnViewport: true,
        hideEdgesOnViewport: true,
        style: this.buildStylesheet(),
        // The real layout is run further down, once the layout event handlers
        // are attached; synchronous layouts (e.g. random) would otherwise
        // finish before the handlers exist, leaving layoutIsRunning stuck
        layout: { name: "preset" },
      });

      this.cy.on("layoutstart", () => {
        this.layoutIsRunning = true;
      });

      this.cy.on("layoutstop", () => {
        this.layoutIsRunning = false;
        // Once the layout has settled, fit the whole graph within the container
        // box (with a little padding) so nothing overflows the visible area.
        this.cy.fit(this.cy.elements(":visible"), 20);
      });

      // hides block nodes and applies any active filter, then runs the layout
      this.applyVisibility();

      // tapdragover and tapdragout are mouseover and mouseout events
      // that also work with touch screens; the look is in the stylesheet
      this.cy.on("tapdragover", "node", (evt) => evt.target.addClass("hovered"));
      this.cy.on("tapdragout", "node", (evt) => evt.target.removeClass("hovered"));

      this.cy.on("click", "node", function (evt) {
        var node = evt.target;
        if (node.data("type") == "collections") {
          window.open(`/collections/${node.data("id").replace("Collection: ", "")}`, "_blank");
        } else if (node.data("type") == "blocks") {
          window.open(`/edit/${node.data("parent_item_id")}`, "_blank");
        } else {
          window.open(`/edit/${node.data("id")}`, "_blank");
        }
      });
    },
  },
};
</script>

<style scoped>
.sidebar {
  position: fixed;
  max-width: 400px;
  z-index: 100;
  background-color: rgba(255, 255, 255, 0.95);
}

#cy {
  width: 100%;
  height: 80vh;
  /* display: block;*/
}
</style>
