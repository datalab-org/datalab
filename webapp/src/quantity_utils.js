// This file was edited with the assistance of an AI model and requires human review from the contributor.

/**
 * Normalizes a field's `datalab_quantity` schema hint, filling in any defaults.
 *
 * @param {Object} config - The `datalab_quantity` hint from the field's JSON schema.
 * @returns {Object|null} The normalized quantity, or null if the field has no such hint.
 */
export function resolveQuantity(config) {
  if (!config) return null;
  const transforms = Object.fromEntries(
    Object.entries(config.display_units || {}).map(([unit, transform]) => [
      unit,
      { scale: transform.scale ?? 1, offset: transform.offset ?? 0 },
    ]),
  );
  return {
    canonicalUnit: config.canonical_unit,
    units: Object.keys(transforms),
    transforms,
    defaultDisplayUnit: config.default_display_unit || config.canonical_unit,
    displayUnitField: config.display_unit_field || null,
  };
}

/** Converts a canonical value to `unit`, returning "" if there is no value. */
export function toDisplayValue(quantity, value, unit) {
  if (value === null || value === undefined || value === "") return "";
  const { scale, offset } = quantity.transforms[unit];
  return (Number(value) - offset) / scale;
}

/** Converts a value displayed in `unit` to its canonical value, or null if it is empty. */
export function toCanonicalValue(quantity, displayedValue, unit) {
  if (displayedValue === "") return null;
  const { scale, offset } = quantity.transforms[unit];
  return Number(displayedValue) * scale + offset;
}
