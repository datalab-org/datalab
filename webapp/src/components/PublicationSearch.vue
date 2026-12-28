<template>
  <!-- See https://github.com/sagalbot/vue-select/issues/1399 for why filterBy is included-->
  <vSelect
    ref="select"
    :model-value="null"
    :options="suggestions"
    label="doi"
    :filterable="false"
    :filter-by="() => true"
    :dropdown-should-open="dropdownShouldOpen"
    aria-label="Search for a publication"
    placeholder='Enter a DOI, or search, e.g. author:"J Goodenough" perovskite'
    title="Search Crossref by any text, or narrow it with author:, title:, journal: and year: (e.g. year:2010-2015). Use quotes for values of more than one word."
    @search="debouncedSearch"
    @update:model-value="select"
  >
    <template #no-options>{{ status }}</template>
    <template #option="option">
      <div class="text-wrap">
        <span class="d-block">{{ option.title || "(untitled)" }}</span>
        <small class="d-block">{{ optionDetails(option) }}</small>
        <small class="d-block text-monospace">{{ option.doi }}</small>
      </div>
    </template>
  </vSelect>
</template>

<script>
import vSelect from "vue-select";
import { searchCrossref, formatAuthors } from "@/crossref.js";
import { debounceTime } from "@/resources.js";

const MIN_QUERY_LENGTH = 3;

// A search box that suggests matching publications from Crossref while typing.
// The publication picked is emitted as a `select` event and the box is cleared.
export default {
  components: { vSelect },
  emits: ["select"],
  data() {
    return {
      suggestions: [],
      status: null, // message shown in place of the suggestions, if any
      debounceTimeout: null,
      abortController: null,
    };
  },
  mounted() {
    this.$refs.select.searchEl.focus();
  },
  beforeUnmount() {
    clearTimeout(this.debounceTimeout);
    this.abortController?.abort();
  },
  methods: {
    // nothing drops down until there are suggestions, or a message, to show
    // (while a search is running, vue-select shows its spinner instead)
    dropdownShouldOpen({ open, mutableLoading }) {
      return open && !mutableLoading && (this.suggestions.length > 0 || this.status !== null);
    },
    optionDetails({ authors, container_title, year, citations }) {
      const cited = citations != null ? `cited by ${citations}` : null;
      return [formatAuthors(authors), container_title, year, cited].filter(Boolean).join(" · ");
    },
    debouncedSearch(query, loading) {
      clearTimeout(this.debounceTimeout); // reset the timer
      this.abortController?.abort();
      this.suggestions = [];
      query = query.trim();
      this.status = null;
      if (query.length < MIN_QUERY_LENGTH) {
        loading(false);
        return;
      }
      loading(true);
      const controller = new AbortController();
      this.abortController = controller;
      this.debounceTimeout = setTimeout(async () => {
        try {
          this.suggestions = await searchCrossref(query, { signal: controller.signal });
          this.status = "Sorry, no matches found.";
        } catch (error) {
          // an aborted search has been superseded: leave the newer one's state alone
          if (controller.signal.aborted) return;
          this.status = "Crossref search failed.";
        }
        loading(false);
      }, debounceTime);
    },
    select(option) {
      if (!option) return;
      this.suggestions = [];
      this.status = null;
      // the citation count goes out of date, so is shown here but not stored
      // eslint-disable-next-line no-unused-vars
      const { citations, ...publication } = option;
      this.$emit("select", publication);
    },
  },
};
</script>
