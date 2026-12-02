// This file was edited with the assistance of an AI model and requires human review from the contributor.
import QuantityInput from "@/components/QuantityInput.vue";
import { resolveQuantity } from "@/quantity_utils.js";

describe("QuantityInput", () => {
  const quantity = resolveQuantity({
    canonical_unit: "mAh",
    display_units: { mAh: { scale: 1 }, Ah: { scale: 1000 } },
  });

  function mountInput(props) {
    cy.mount(QuantityInput, {
      props: {
        id: "capacity",
        title: "Capacity",
        quantity,
        "onUpdate:modelValue": cy.spy().as("updateValue"),
        ...props,
      },
    });
  }

  it("changes the unit of an empty input without emitting a value", () => {
    mountInput({ modelValue: null });

    cy.get(".unit-select").select("Ah");
    cy.get(".unit-select").should("have.value", "Ah");
    cy.get("#capacity").should("have.value", "");
    cy.get("@updateValue").should("not.have.been.called");
  });

  it("emits entered values in the canonical unit", () => {
    mountInput({ modelValue: null });

    cy.get(".unit-select").select("Ah");
    cy.get("#capacity").type("2.5").blur();
    cy.get("@updateValue").should("have.been.calledOnceWith", 2500);
  });

  it("emits null when cleared", () => {
    mountInput({ modelValue: 5 });

    cy.get("#capacity").clear().blur();
    cy.get("@updateValue").should("have.been.calledOnceWith", null);
  });
});
