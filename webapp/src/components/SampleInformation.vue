<template>
  <div class="container-lg">
    <!-- Sample information -->
    <div class="row">
      <div class="col">
        <div id="sample-information" class="form-row">
          <div class="form-group col-sm-6 pr-2">
            <label for="samp-name">Name</label>
            <input id="samp-name" v-model="Name" class="form-control" />
          </div>
          <div class="form-group col-sm-6">
            <label for="samp-date">Date Created</label>
            <input
              id="samp-date"
              v-model="DateCreated"
              type="datetime-local"
              class="form-control"
            />
          </div>
        </div>
        <div class="form-row">
          <div class="form-group col-md-3 col-sm-3 col-3">
            <label for="samp-refcode">Refcode</label>
            <div id="samp-refcode">
              <FormattedRefcode :refcode="Refcode" />
            </div>
          </div>
          <div
            v-if="!hiddenFields.includes('status')"
            class="form-group col-md-3 col-sm-3 col-3 pb-3"
          >
            <ToggleableItemStatusFormGroup
              v-model="Status"
              :possible-item-statuses="possibleItemStatuses"
            />
          </div>
          <div
            v-if="!hiddenFields.includes('collections')"
            class="form-group col-md-6 col-sm-6 col-6 pr-2"
          >
            <ToggleableCollectionFormGroup v-model="Collections" />
          </div>
        </div>

        <div class="form-row">
          <div class="form-group col-6 col-md-6 pb-3">
            <ToggleableCreatorsFormGroup v-model="ItemCreators" :refcode="Refcode" />
          </div>
          <div class="form-group col-6 col-md-6 pb-3">
            <ToggleableGroupsFormGroup v-model="ItemGroups" :refcode="Refcode" />
          </div>
        </div>
        <div v-if="enableTags && !hiddenFields.includes('tags')" class="form-row">
          <div class="form-group col-12 pb-3">
            <ToggleableTagsFormGroup v-model="Tags" />
          </div>
        </div>
        <div v-if="!hiddenFields.includes('location')" class="form-row">
          <div class="form-group col-lg-12 col-sm-12">
            <label id="samp-location-label">Location</label>
            <LocationInput
              v-model="Location"
              :hierarchy="$store.getters.getLocationHierarchy"
              input-id="samp-location"
              labelled-by="samp-location-label"
            />
          </div>
        </div>
        <div v-if="!hiddenFields.includes('doi')" class="form-row">
          <div class="form-group col-lg-12 col-sm-12">
            <label for="samp-doi">DOI</label>
            <DOIInput v-model="DOI" input-id="samp-doi" />
          </div>
        </div>
      </div>
      <div class="col-md-4">
        <ItemRelationshipVisualization :item_id="item_id" />
      </div>
    </div>
    <div v-if="!hiddenFields.includes('substance_information')" class="row">
      <div class="col">
        <SubstanceInformation class="mt-3" :item_id="item_id" />
      </div>
    </div>
    <div v-if="!hiddenFields.includes('description')" class="row">
      <div class="col">
        <label id="samp-description-label">Description</label>
        <TiptapInline v-model="SampleDescription" aria-labelledby="samp-description-label" />
      </div>
    </div>

    <TableOfContents :item_id="item_id" :information-sections="tableOfContentsSections" />
    <SynthesisInformation
      v-if="!hiddenFields.includes('synthesis_information')"
      class="mt-3"
      :item_id="item_id"
    />
  </div>
</template>

<script>
import { createComputedSetterForItemField } from "@/field_utils.js";
import FormattedRefcode from "@/components/FormattedRefcode";
import ToggleableCollectionFormGroup from "@/components/ToggleableCollectionFormGroup";
import ToggleableCreatorsFormGroup from "@/components/ToggleableCreatorsFormGroup";
import ToggleableItemStatusFormGroup from "@/components/ToggleableItemStatusFormGroup";
import TiptapInline from "@/components/TiptapInline";
import ToggleableGroupsFormGroup from "@/components/ToggleableGroupsFormGroup";
import ToggleableTagsFormGroup from "@/components/ToggleableTagsFormGroup";
import SynthesisInformation from "@/components/SynthesisInformation";
import SubstanceInformation from "@/components/SubstanceInformation";
import TableOfContents from "@/components/TableOfContents";
import ItemRelationshipVisualization from "@/components/ItemRelationshipVisualization";
import LocationInput from "@/components/LocationInput";
import DOIInput from "@/components/DOIInput";
import { getLocations } from "@/server_fetch_utils.js";

export default {
  components: {
    TiptapInline,
    SynthesisInformation,
    SubstanceInformation,
    TableOfContents,
    ItemRelationshipVisualization,
    FormattedRefcode,
    ToggleableCollectionFormGroup,
    ToggleableCreatorsFormGroup,
    ToggleableItemStatusFormGroup,
    ToggleableGroupsFormGroup,
    ToggleableTagsFormGroup,
    LocationInput,
    DOIInput,
  },
  props: {
    item_id: { type: String, required: true },
    refcode: { type: String, default: null },
    hiddenFields: { type: Array, default: () => [] },
  },
  data() {
    return {};
  },
  computed: {
    tableOfContentsSections() {
      const ALL_SECTIONS = [
        { title: "Table of Contents", targetID: "table-of-contents" },
        { title: "Sample Information", targetID: "sample-information" },
        { title: "Substance Information", targetID: "substance-information" },
        { title: "Synthesis Information", targetID: "synthesis-information" },
      ];
      return ALL_SECTIONS.filter(
        (section) => !this.hiddenFields.includes(section.targetID.replace(/-/g, "_")),
      );
    },
    item() {
      return this.$store.state.all_item_data[this.item_id];
    },
    Refcode: createComputedSetterForItemField("refcode"),
    ItemID: createComputedSetterForItemField("item_id"),
    SampleDescription: createComputedSetterForItemField("description"),
    Name: createComputedSetterForItemField("name"),
    DateCreated: createComputedSetterForItemField("date"),
    ItemCreators: createComputedSetterForItemField("creators"),
    ItemGroups: createComputedSetterForItemField("groups"),
    Collections: createComputedSetterForItemField("collections"),
    Tags: createComputedSetterForItemField("tags"),
    Status: createComputedSetterForItemField("status"),
    Location: createComputedSetterForItemField("location"),
    DOI: createComputedSetterForItemField("doi"),
    enableTags() {
      return this.$store.state.serverInfo?.features?.tags ?? false;
    },
    schema() {
      return this.$store.state.schemas[this.item?.type];
    },
    possibleItemStatuses() {
      return this.schema?.attributes?.schema?.["$defs"]?.ItemStatus?.enum;
    },
  },
  created() {
    getLocations();
  },
};
</script>
