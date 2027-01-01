<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div>
    <!-- Canonical number with a presentation-only unit selector -->
    <div class="input-group">
      <input
        :id="id"
        type="number"
        class="form-control"
        step="any"
        :value="displayedValue"
        @change="updateValue($event.target.value)"
      />
      <div class="input-group-append">
        <select
          v-if="quantity.units.length > 1"
          class="form-control unit-select"
          :aria-label="`${title} unit`"
          :value="selectedUnit"
          @change="requestUnitChange"
        >
          <option v-for="u in quantity.units" :key="u" :value="u">{{ u }}</option>
        </select>
        <span v-else class="input-group-text">{{ quantity.canonicalUnit }}</span>
      </div>
    </div>

    <DialogModal
      :is-visible="pendingUnitChange !== null"
      title="Change display unit"
      type="confirm"
      confirm-button-text="Convert value"
      cancel-button-text="Keep number"
      :show-cancel-button="true"
      :show-close-button="false"
      @confirm="convertUnitValue"
      @cancel="keepUnitValue"
    >
      <template v-if="pendingUnitChange">
        <p>
          <strong>{{ title }}</strong> is currently
          <strong>{{ pendingUnitChange.displayedValue }} {{ pendingUnitChange.fromUnit }}</strong
          >. Choose how to change it to {{ pendingUnitChange.toUnit }}.
        </p>
        <p>
          <strong>Convert value:</strong> preserve the quantity and display
          <strong>{{ pendingUnitChange.convertedValue }} {{ pendingUnitChange.toUnit }}</strong
          >.
        </p>
        <p class="mb-0">
          <strong>Keep number:</strong> preserve {{ pendingUnitChange.displayedValue }} and
          reinterpret it as <strong>{{ pendingUnitChange.toUnit }}</strong>. This changes the stored
          quantity.
        </p>
      </template>
    </DialogModal>
  </div>
</template>

<script>
import DialogModal from "@/components/DialogModal.vue";
import { toCanonicalValue, toDisplayValue } from "@/quantity_utils.js";

export default {
  name: "QuantityInput",
  components: { DialogModal },
  props: {
    id: { type: String, required: true },
    title: { type: String, required: true },
    // As returned by `resolveQuantity`
    quantity: { type: Object, required: true },
    // Always in the canonical unit
    modelValue: { type: [Number, String], default: null },
    // The persisted unit preference, for quantities with a `display_unit_field`. Otherwise,
    // the selected unit is only remembered for the lifetime of this component.
    displayUnit: { type: String, default: null },
  },
  emits: ["update:modelValue", "update:displayUnit"],
  data() {
    return { localUnit: null, pendingUnitChange: null };
  },
  computed: {
    selectedUnit() {
      const { units, defaultDisplayUnit } = this.quantity;
      return (
        [this.displayUnit, this.localUnit].find((unit) => units.includes(unit)) ??
        defaultDisplayUnit
      );
    },
    displayedValue() {
      return toDisplayValue(this.quantity, this.modelValue, this.selectedUnit);
    },
  },
  methods: {
    updateValue(rawValue) {
      const unit = this.selectedUnit;
      this.$emit("update:modelValue", toCanonicalValue(this.quantity, rawValue, unit));
      this.$emit("update:displayUnit", unit);
    },
    setUnit(unit) {
      this.localUnit = unit;
      this.$emit("update:displayUnit", unit);
    },
    requestUnitChange(event) {
      const fromUnit = this.selectedUnit;
      const toUnit = event.target.value;
      event.target.value = fromUnit;
      if (toUnit === fromUnit) return;

      if (this.displayedValue === "") {
        this.setUnit(toUnit);
        return;
      }

      this.pendingUnitChange = {
        fromUnit,
        toUnit,
        displayedValue: this.displayedValue,
        convertedValue: toDisplayValue(this.quantity, this.modelValue, toUnit),
      };
    },
    convertUnitValue() {
      const change = this.pendingUnitChange;
      if (!change) return;
      this.setUnit(change.toUnit);
      this.pendingUnitChange = null;
    },
    keepUnitValue() {
      const change = this.pendingUnitChange;
      if (!change) return;
      this.$emit(
        "update:modelValue",
        toCanonicalValue(this.quantity, change.displayedValue, change.toUnit),
      );
      this.setUnit(change.toUnit);
      this.pendingUnitChange = null;
    },
  },
};
</script>

<style scoped>
.unit-select {
  border-left: 0;
  border-radius: var(--radius, 0 0.25rem 0.25rem 0);
  width: auto;
  min-width: 4.5rem;
}
</style>
