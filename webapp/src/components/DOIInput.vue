<template>
  <div class="position-relative">
    <input
      :id="inputId"
      :value="modelValue"
      type="text"
      class="form-control"
      autocomplete="off"
      placeholder='Enter a DOI, or search, e.g. author:"J Goodenough" perovskite'
      title="Search Crossref by any text, or narrow it with author:, title:, journal: and year: (e.g. year:2010-2015). Use quotes for values of more than one word."
      @input="onInput"
      @focus="open = status !== null"
      @blur="open = false"
      @keydown="onKeydown"
    />
    <!-- mousedown is cancelled so that using the list never takes focus from the input -->
    <div
      v-if="open"
      class="dropdown-menu show w-100 overflow-auto"
      style="max-height: 24rem"
      role="listbox"
      @mousedown.prevent
    >
      <span v-if="status" class="dropdown-item-text text-muted">{{ status }}</span>
      <button
        v-for="(option, i) in suggestions"
        :key="option.doi"
        type="button"
        class="dropdown-item text-wrap"
        :class="{ active: i === highlighted }"
        role="option"
        @click="select(option)"
      >
        <span class="d-block">{{ option.title }}</span>
        <small class="d-block">{{ optionDetails(option) }}</small>
        <small class="d-block text-monospace">{{ option.doi }}</small>
      </button>
    </div>
  </div>
</template>

<script>
import { searchCrossref } from "@/crossref.js";
import { debounceTime } from "@/resources.js";

const MIN_QUERY_LENGTH = 3;

// A free-text DOI field that suggests matching works from Crossref while typing.
// Whatever is typed is kept as the value; a suggestion only replaces it with
// that work's DOI when it is clicked, or picked with the arrow keys and Enter.
export default {
  props: {
    modelValue: { type: String, default: "" },
    inputId: { type: String, default: undefined },
  },
  emits: ["update:modelValue"],
  data() {
    return {
      suggestions: [],
      // message shown above the suggestions; null when there is nothing to show
      status: null,
      open: false,
      highlighted: -1, // set by the arrow keys only, not by hovering
      searchTimeout: null,
      abortController: null,
    };
  },
  beforeUnmount() {
    this.reset();
  },
  methods: {
    optionDetails({ authors, journal, year, citations }) {
      const cited = citations != null ? `cited by ${citations}` : null;
      return [authors, journal, year, cited].filter(Boolean).join(" · ");
    },
    reset() {
      clearTimeout(this.searchTimeout);
      this.abortController?.abort();
      this.suggestions = [];
      this.status = null;
      this.open = false;
      this.highlighted = -1;
    },
    onInput(event) {
      const text = event.target.value;
      this.$emit("update:modelValue", text);
      this.reset();
      if (text.trim().length >= MIN_QUERY_LENGTH) {
        // debounced: the timer restarts on every keystroke
        this.searchTimeout = setTimeout(() => this.search(text.trim()), debounceTime);
      }
    },
    onKeydown(event) {
      const count = this.suggestions.length;
      if (!this.open || !count) return;
      if (event.key === "ArrowDown") {
        this.highlighted = (this.highlighted + 1) % count;
      } else if (event.key === "ArrowUp") {
        this.highlighted = (this.highlighted + count - 1) % count;
      } else if (event.key === "Enter" && this.highlighted >= 0) {
        this.select(this.suggestions[this.highlighted]);
      } else {
        return;
      }
      event.preventDefault();
    },
    select(option) {
      this.reset();
      this.$emit("update:modelValue", option.doi);
    },
    async search(query) {
      const controller = new AbortController();
      this.abortController = controller;
      this.status = "Searching…";
      this.open = true;
      try {
        this.suggestions = await searchCrossref(query, { signal: controller.signal });
        this.status = this.suggestions.length ? "" : "No matches";
      } catch (error) {
        // an aborted search has been superseded: leave the newer one's state alone
        if (!controller.signal.aborted) this.status = "Crossref search failed";
      }
    },
  },
};
</script>
