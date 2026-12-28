<template>
  <OnClickOutside class="form-group" @trigger="close" @click="closeUnlessInteractive">
    <label id="publications-label">Publications</label>
    <!-- badges are shown at the size and weight of ordinary text (Bootstrap's are 75% and bold) -->
    <div aria-labelledby="publications-label">
      <span
        v-for="(publication, i) in publications"
        :key="publication.doi"
        class="badge badge-light border font-weight-normal mr-2 clickable"
        style="font-size: 100%"
        :class="{ 'border-dark expanded': i === selected }"
        :title="publication.title"
        role="button"
        @click="selected = selected === i ? null : i"
      >
        <font-awesome-icon icon="caret-down" class="collapse-arrow text-muted mr-1" />
        {{ shortCitation(publication) }}
        <span
          class="ml-1"
          role="button"
          aria-label="Remove publication"
          title="Remove publication"
          @click.stop="remove(i)"
          >&times;</span
        >
      </span>
      <span
        class="badge add-badge font-weight-normal clickable"
        style="font-size: 100%"
        role="button"
        title="Add a publication"
        @click="isAdding = !isAdding"
      >
        + Add<span class="add-ellipsis">...</span>
      </span>
    </div>

    <PublicationSearch v-if="isAdding" class="mt-2" @select="add" />

    <Transition name="details">
      <div v-if="shown" class="details">
        <div class="overflow-hidden">
          <div class="card card-body mt-2">
            <strong>{{ shown.title || "(untitled)" }}</strong>
            <span>{{ authorList(shown) }}</span>
            <span>{{ reference(shown) }}</span>
            <a
              class="align-self-start"
              :href="`https://doi.org/${shown.doi}`"
              target="_blank"
              rel="noopener"
            >
              https://doi.org/{{ shown.doi }}
            </a>
            <small v-if="shown.source" class="text-muted">Details from {{ shown.source }}</small>
          </div>
        </div>
      </div>
    </Transition>
  </OnClickOutside>
</template>

<script>
import { OnClickOutside } from "@vueuse/components";
import PublicationSearch from "@/components/PublicationSearch";
import { formatAuthors } from "@/crossref.js";
import { DialogService } from "@/services/DialogService";

// The publications linked to an item, as badges: clicking one shows its details
// and a link (its arrow turning to point down), its × removes it, and the "+ Add…" badge opens a search to link another.
// Clicking anywhere else, or pressing Escape, closes the details and the search.
export default {
  components: { OnClickOutside, PublicationSearch },
  props: {
    modelValue: { type: Array, default: () => [] },
  },
  emits: ["update:modelValue"],
  data() {
    return {
      isAdding: false,
      selected: null, // index of the publication whose details are shown
    };
  },
  computed: {
    publications() {
      return this.modelValue || [];
    },
    shown() {
      return this.publications[this.selected];
    },
  },
  mounted() {
    document.addEventListener("keydown", this.onEscape);
  },
  beforeUnmount() {
    document.removeEventListener("keydown", this.onEscape);
  },
  methods: {
    close() {
      this.selected = null;
      this.isAdding = false;
    },
    // this component spans the row, so "anywhere else" includes its own label and
    // the empty space beside the badges
    closeUnlessInteractive(event) {
      if (!event.target.closest(".badge, .v-select, .card")) this.close();
    },
    onEscape(event) {
      if (event.key === "Escape") this.close();
    },
    // e.g. "Curie et al. 2020"
    shortCitation({ authors, year, doi }) {
      return [formatAuthors(authors), year].filter(Boolean).join(" ") || doi;
    },
    authorList({ authors }) {
      return authors.map((a) => [a.given, a.family || a.name].filter(Boolean).join(" ")).join(", ");
    },
    // e.g. "Journal of Examples 12 (3), 345-350 (2021)"
    reference({ container_title, volume, issue, page, year }) {
      const numbering = [volume, issue && `(${issue})`].filter(Boolean).join(" ");
      const source = [[container_title, numbering].filter(Boolean).join(" "), page]
        .filter(Boolean)
        .join(", ");
      return [source, year && `(${year})`].filter(Boolean).join(" ");
    },
    add(publication) {
      this.isAdding = false;
      if (!this.publications.some((p) => p.doi === publication.doi)) {
        this.$emit("update:modelValue", [...this.publications, publication]);
      }
    },
    async remove(index) {
      const confirmed = await DialogService.confirm({
        title: "Remove publication",
        message: `Remove "${this.shortCitation(this.publications[index])}" from this item?`,
        type: "warning",
      });
      if (!confirmed) return;
      this.selected = null;
      this.$emit(
        "update:modelValue",
        this.publications.filter((_, i) => i !== index),
      );
    },
  },
};
</script>

<style scoped>
/* a quieter, outline-only badge for adding a publication */
.add-badge {
  color: #6c757d;
  border: 1.7px dashed #6c757d;
}
/* three full stops, spaced out a little, read better here than a single "…" */
.add-ellipsis {
  letter-spacing: 0.1em;
}
.add-badge:hover {
  color: #343a40;
  border-color: #343a40;
}
/* A caret pointing right, turning to point down when its publication is open
   (animated as for the arrows of the collapsible sections, e.g. SynthesisInformation). */
.collapse-arrow {
  transform: rotate(-90deg);
  transition: transform 0.4s;
}
.expanded .collapse-arrow {
  transform: none;
}
/* The details card slides open and shut. Animating a grid row between 0fr and
   1fr follows the card's real height, whatever its content. */
.details {
  display: grid;
  grid-template-rows: 1fr;
}
.details > div {
  min-height: 0;
}
.details-enter-active,
.details-leave-active {
  transition: grid-template-rows 0.2s ease;
}
.details-enter-from,
.details-leave-to {
  grid-template-rows: 0fr;
}
</style>
