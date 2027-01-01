<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div class="modal-enclosure">
    <Modal v-model="isModalOpen" :is-large="true">
      <template #header>Export with related items</template>

      <template #body>
        <div class="mb-4">
          <div class="form-check">
            <input
              id="export-only-this"
              v-model="exportOnlyThisItem"
              type="checkbox"
              class="form-check-input"
            />
            <label class="form-check-label" for="export-only-this">
              <strong>Export only this item (without related items)</strong>
            </label>
          </div>
          <hr />
        </div>

        <div v-if="!exportOnlyThisItem" class="mb-4">
          <h6>Relationship Graph</h6>
          <div class="form-group">
            <label for="graph-depth"> Graph Depth: {{ graphDepth }} </label>
            <input
              id="graph-depth"
              v-model.number="graphDepth"
              type="range"
              min="1"
              max="5"
              class="form-control-range"
              @input="loadGraphWithDepth"
            />
          </div>
          <div style="position: relative; min-height: 300px">
            <div
              v-if="isGraphLoading"
              class="position-absolute w-100 h-100 top-0 start-0 d-flex justify-content-center align-items-center"
              style="background-color: var(--color-overlay, rgba(255, 255, 255, 0.7)); z-index: 100"
            >
              <div class="card p-3 shadow-sm">
                <div class="text-center">
                  <i class="fa fa-sync fa-spin fa-2x text-primary mb-2"></i>
                  <p class="mb-0 fw-medium">Loading graph...</p>
                </div>
              </div>
            </div>
            <ItemGraph
              :graph-data="graphData"
              style="
                height: 300px;
                width: 100%;
                border: 1px solid var(--color-border, #dee2e6);
                border-radius: 5px;
              "
              :default-graph-style="'elk-stress'"
              :show-options="false"
            />
          </div>
          <hr />
        </div>

        <div v-if="!exportOnlyThisItem && isLoading" class="text-center">
          <i class="fa fa-spinner fa-spin fa-2x"></i>
          <p class="mt-2">Loading related items...</p>
        </div>
        <div v-else-if="!exportOnlyThisItem && relatedSamples.length === 0">
          <p>No related items found for this item.</p>
        </div>
        <div v-else-if="!exportOnlyThisItem">
          <p>Select the items you want to include in the export:</p>
          <div class="form-check">
            <input
              id="select-all"
              v-model="selectAll"
              type="checkbox"
              class="form-check-input"
              @change="toggleSelectAll"
            />
            <label class="form-check-label" for="select-all">
              <strong>Select All</strong>
            </label>
          </div>
          <hr />
          <div v-for="sample in relatedSamples" :key="sample.id" class="form-check">
            <input
              :id="`sample-${sample.id}`"
              v-model="selectedSampleIds"
              type="checkbox"
              class="form-check-input"
              :value="sample.id"
            />
            <label class="form-check-label" :for="`sample-${sample.id}`">
              {{ sample.name }} ({{ sample.id }})
              <span v-if="sample.type" class="badge badge-secondary ml-2">
                {{ sample.type }}
              </span>
            </label>
          </div>
          <hr />
          <div v-if="!hideCollections" class="form-check">
            <input
              id="create-collection"
              v-model="createCollection"
              type="checkbox"
              class="form-check-input"
            />
            <label class="form-check-label" for="create-collection">
              <strong>Create a collection from selected items</strong>
            </label>
          </div>
          <div v-if="createCollection" class="mt-3">
            <div class="form-group">
              <label for="collection-id">Collection ID</label>
              <input
                id="collection-id"
                v-model="collectionId"
                type="text"
                class="form-control"
                placeholder="Enter collection ID"
              />
            </div>
            <div class="form-group">
              <label for="collection-title">Collection Title</label>
              <input
                id="collection-title"
                v-model="collectionTitle"
                type="text"
                class="form-control"
                placeholder="Enter collection title"
              />
            </div>
          </div>
        </div>
      </template>

      <template #footer>
        <button
          type="button"
          class="btn btn-primary"
          :disabled="
            isExporting ||
            (!exportOnlyThisItem && selectedSampleIds.length === 0) ||
            (!exportOnlyThisItem && createCollection && (!collectionId || !collectionTitle))
          "
          @click="handleExport"
        >
          <span v-if="!isExporting">
            <i class="fa fa-download"></i>
            {{
              exportOnlyThisItem ? "Export Item" : `Export Selected (${selectedSampleIds.length})`
            }}
          </span>
          <span v-else> <i class="fa fa-spinner fa-spin"></i> Exporting... </span>
        </button>
        <button type="button" class="btn btn-secondary" @click="isModalOpen = false">Cancel</button>
      </template>
    </Modal>

    <ExportProgressModal ref="progressModal" export-type="item" />
  </div>
</template>

<script>
import Modal from "@/components/Modal";
import { ItemGraph } from "@/utils/itemGraph.js";
import ExportProgressModal from "@/components/ExportProgressModal";

import { startItemExport, createNewCollection, getItemGraph } from "@/server_fetch_utils";
import { DialogService } from "@/services/DialogService";
import { HIDE_COLLECTIONS } from "@/resources.js";

export default {
  name: "SampleGraphExportModal",
  components: {
    Modal,
    ItemGraph,
    ExportProgressModal,
  },
  props: {
    itemId: {
      type: String,
      required: true,
    },
  },
  data() {
    return {
      isModalOpen: false,
      isLoading: false,
      isExporting: false,
      relatedSamples: [],
      selectedSampleIds: [],
      selectAll: false,
      createCollection: false,
      hideCollections: HIDE_COLLECTIONS,
      collectionId: "",
      collectionTitle: "",
      graphDepth: 1,
      graphData: { nodes: [], edges: [] },
      isGraphLoading: false,
      exportOnlyThisItem: false,
    };
  },
  watch: {
    isModalOpen(newValue) {
      if (newValue) {
        this.loadRelatedSamples();
      } else {
        this.relatedSamples = [];
        this.selectedSampleIds = [];
        this.exportOnlyThisItem = false;
      }
    },
    graphDepth() {
      this.loadGraphWithDepth();
      this.loadRelatedSamples();
    },
  },
  methods: {
    async loadRelatedSamples() {
      try {
        this.isLoading = true;
        const graphData = await getItemGraph({
          item_id: this.itemId,
          max_depth: this.graphDepth,
        });

        const previouslySelected = new Set(this.selectedSampleIds);
        const wasSelectAll = this.selectAll;

        // The graph also contains a node per data block (keyed by block ID); blocks are
        // exported with their items, and the server refuses IDs that are not items
        this.relatedSamples = graphData.nodes
          .filter(
            (node) =>
              node &&
              node.data &&
              node.data.id &&
              node.data.id !== this.itemId &&
              node.data.type !== "blocks",
          )
          .map((node) => ({
            id: node.data.id,
            name: node.data.name || node.data.label || node.data.id,
            type: node.data.type,
          }));

        if (wasSelectAll || previouslySelected.size === 0) {
          this.selectedSampleIds = this.relatedSamples.map((s) => s.id);
          this.selectAll = true;
        } else {
          this.selectedSampleIds = this.relatedSamples
            .filter((s) => previouslySelected.has(s.id))
            .map((s) => s.id);
          this.selectAll = false;
        }

        this.createCollection = false;
        this.collectionId = `${this.itemId}-collection`;
        this.collectionTitle = `${this.itemId} and related items`;
      } catch (error) {
        console.error("Failed to load related items:", error);
        DialogService.error({
          title: "Loading Failed",
          message: "Failed to load related items. Please try again.",
        });
      } finally {
        this.isLoading = false;
      }
    },
    toggleSelectAll() {
      if (this.selectAll) {
        this.selectedSampleIds = this.relatedSamples.map((s) => s.id);
      } else {
        this.selectedSampleIds = [];
      }
    },

    async handleExport() {
      if (this.isExporting) {
        return;
      }
      try {
        this.isExporting = true;

        if (this.exportOnlyThisItem) {
          const response = await startItemExport(this.itemId);
          this.showProgress(response.task_id);
          return;
        }

        if (this.createCollection) {
          if (!this.collectionId.trim() || !this.collectionTitle.trim()) {
            DialogService.error({
              title: "Validation Error",
              message: "Please enter both collection ID and title.",
            });
            this.isExporting = false;
            return;
          }

          try {
            const startingMembers = [
              { item_id: this.itemId },
              ...this.selectedSampleIds.map((id) => ({ item_id: id })),
            ];

            await createNewCollection(this.collectionId, this.collectionTitle, {
              starting_members: startingMembers,
            });

            DialogService.alert({
              title: "Collection Created",
              message: `Collection "${this.collectionTitle}" created successfully with ${startingMembers.length} items.`,
              type: "info",
            });
          } catch (error) {
            console.error("Failed to create collection:", error);
            DialogService.error({
              title: "Collection Creation Failed",
              message: "Failed to create collection. Continuing with export...",
            });
          }
        }

        const response = await startItemExport(this.itemId, {
          include_related: true,
          related_item_ids: this.selectedSampleIds,
          max_depth: this.graphDepth,
        });
        this.showProgress(response.task_id);
      } catch (error) {
        console.error("Export failed:", error);
        this.isExporting = false;
        // The server's message comes as a plain string rather than an Error
        DialogService.error({
          title: "Export Failed",
          message: error?.message || error || "Failed to start the export. Please try again.",
        });
      }
    },

    // Close this configuration modal and stream the export's progress in the progress modal.
    showProgress(taskId) {
      this.isExporting = false;
      this.isModalOpen = false;
      this.$refs.progressModal.start(taskId);
    },

    show() {
      this.isModalOpen = true;
      this.loadGraphWithDepth();
      this.loadRelatedSamples();
    },
    async loadGraphWithDepth() {
      this.isGraphLoading = true;
      try {
        const response = await getItemGraph({
          item_id: this.itemId,
          max_depth: this.graphDepth,
        });
        this.graphData = response;
      } catch (error) {
        console.error("Error loading graph:", error);
      } finally {
        this.isGraphLoading = false;
      }
    },
  },
};
</script>

<style scoped>
.modal-enclosure :deep(.modal-content) {
  max-height: 90vh;
  overflow: scroll;
  scroll-behavior: smooth;
}
</style>
