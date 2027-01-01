// Resources for the application

import { defineAsyncComponent, markRaw, reactive } from "vue";

import { CONFIG } from "@/config.js";

import { PLUGIN_BLOCKS, PLUGIN_PANELS } from "./plugins/index.js";

// The components below are loaded lazily, as many of the components they use import the
// constants in this module. Importing them directly creates import cycles, which fail with
// "Cannot access 'X' before initialization" errors when the app is loaded as native ES
// modules (e.g., by the Vite dev server), depending on which module is imported first.
// They are only rendered with `<component :is="...">`, which handles async components.
// `markRaw` keeps them from being made reactive when stored in `itemTypes`, and each keeps the
// name of the component it wraps, e.g., for Vue warnings and devtools.
const lazy = (name, loader) => markRaw(Object.assign(defineAsyncComponent(loader), { name }));

const DataBlockBase = lazy(
  "DataBlockBase",
  () => import("@/components/datablocks/DataBlockBase.vue"),
);
const MediaBlock = lazy("MediaBlock", () => import("@/components/datablocks/MediaBlock.vue"));
const CycleBlock = lazy("CycleBlock", () => import("@/components/datablocks/CycleBlock.vue"));
const NMRBlock = lazy("NMRBlock", () => import("@/components/datablocks/NMRBlock.vue"));
const UVVisBlock = lazy("UVVisBlock", () => import("@/components/datablocks/UVVisBlock.vue"));

const SampleInformation = lazy(
  "SampleInformation",
  () => import("@/components/SampleInformation.vue"),
);
const StartingMaterialInformation = lazy(
  "StartingMaterialInformation",
  () => import("@/components/StartingMaterialInformation.vue"),
);
const CellInformation = lazy("CellInformation", () => import("@/components/CellInformation.vue"));
const CollectionInformation = lazy(
  "CollectionInformation",
  () => import("@/components/CollectionInformation.vue"),
);
const EquipmentInformation = lazy(
  "EquipmentInformation",
  () => import("@/components/EquipmentInformation.vue"),
);
const ItemInformation = lazy("ItemInformation", () => import("@/components/ItemInformation.vue"));

const SampleCreateModalAddon = lazy(
  "SampleCreateModalAddon",
  () => import("@/components/itemCreateModalAddons/SampleCreateModalAddon.vue"),
);
const CellCreateModalAddon = lazy(
  "CellCreateModalAddon",
  () => import("@/components/itemCreateModalAddons/CellCreateModalAddon.vue"),
);
const StartingMaterialCreateModalAddon = lazy(
  "StartingMaterialCreateModalAddon",
  () => import("@/components/itemCreateModalAddons/StartingMaterialCreateModalAddon.vue"),
);

export const API_URL = CONFIG.API_URL;

export const QR_CODE_RESOLVER_URL = CONFIG.QR_CODE_RESOLVER_URL;

export const FEDERATION_QR_CODE_RESOLVER_URL = "https://purl.datalab-org.io";

export const LOGO_URL = CONFIG.LOGO_URL;
export const LOGO_WIDTH = CONFIG.LOGO_WIDTH;
export const HOMEPAGE_URL = CONFIG.HOMEPAGE_URL;
export const APP_VERSION = CONFIG.GIT_VERSION;

export const WEBSITE_TITLE = CONFIG.WEBSITE_TITLE;

export const GRAVATAR_STYLE = "identicon";

// determine whether inventory should be readonly (except blocks).
export const EDITABLE_INVENTORY = CONFIG.EDITABLE_INVENTORY;

export const HIDE_COLLECTIONS = CONFIG.HIDE_COLLECTIONS;

export const AUTOMATICALLY_GENERATE_ID_DEFAULT = CONFIG.AUTOMATICALLY_GENERATE_ID_DEFAULT;

// Eventually this should be pulled from the schema
export const DATETIME_FIELDS = new Set(["date"]);

export const debounceTime = 250; // time after user stops typing before request is sent

// A mapping for blocks that need custom Vue components
export const customBlockTypes = {
  comment: { description: "Comment", component: DataBlockBase, name: "Comment" },
  media: { description: "Media", component: MediaBlock, name: "Media" },
  cycle: { description: "Electrochemistry", component: CycleBlock, name: "Electrochemistry" },
  nmr: { description: "Nuclear Magnetic Resonance Spectroscopy", component: NMRBlock, name: "NMR" },
  "uv-vis": { description: "UV-Vis", component: UVVisBlock, name: "UV-Vis" },
};

// Blocks contributed by plugin manifests; built-in components take precedence.
// Each component is wrapped once here so it is not remounted on every render.
for (const [blocktype, loader] of Object.entries(PLUGIN_BLOCKS)) {
  if (blocktype in customBlockTypes) {
    console.warn(`Plugin block "${blocktype}" shadows a built-in block; ignoring.`);
    continue;
  }
  customBlockTypes[blocktype] = { component: defineAsyncComponent(loader) };
}

// Reactive so that components re-render when dynamic (plugin) types are
// registered after app startup — plain mutation would be cached forever by
// computeds that read it before `loadItemSchemas()` finished.
export const itemTypes = reactive({
  samples: {
    itemInformationComponent: SampleInformation,
    itemCreateModalAddon: SampleCreateModalAddon,
    navbarColor: "#0b6093",
    navbarName: "Sample",
    lightColor: "#d0ebfb",
    labelColor: "#0b6093",
    isCreateable: true,
    display: "sample",
  },
  starting_materials: {
    itemInformationComponent: StartingMaterialInformation,
    itemCreateModalAddon: StartingMaterialCreateModalAddon,
    navbarColor: "#349579",
    navbarName: "Starting Material",
    lightColor: "#d9f2eb",
    labelColor: "#298651",
    isCreateable: true,
    display: "starting material",
  },
  cells: {
    itemInformationComponent: CellInformation,
    itemCreateModalAddon: CellCreateModalAddon,
    navbarColor: "#946807",
    navbarName: "Cell",
    lightColor: "#D1C28F",
    labelColor: "#946807",
    isCreateable: true,
    display: "cell",
  },
  collections: {
    itemInformationComponent: CollectionInformation,
    navbarColor: "#563D7c",
    navbarName: "Collection",
    lightColor: "#cbd6f7",
    labelColor: "#563D7c",
    display: "collection",
  },
  users: {
    navbarColor: "mediumseagreen",
    navbarName: "User",
    lightColor: "mediumseagreen",
    labelColor: "mediumseagreen",
    isCreateable: false,
    display: "user",
  },
  equipment: {
    itemInformationComponent: EquipmentInformation,
    navbarColor: "#c77c02",
    navbarName: "Equipment",
    lightColor: "#f7d6a1",
    labelColor: "#c77c02",
    display: "equipment",
  },
  blocks: {
    navbarColor: "#9C2007",
    navbarName: "Block",
    lightColor: "#9C2007",
    labelColor: "#9C2007",
    display: "block",
  },
});

// Maps built-in backend type strings to their base information components.
const BASE_TYPE_COMPONENTS = {
  items: ItemInformation,
  samples: SampleInformation,
  cells: CellInformation,
  starting_materials: StartingMaterialInformation,
  equipment: EquipmentInformation,
};

export function prettifyType(type) {
  return type
    .replace(/[-_:]+/g, " ")
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

// Lighten a hex colour toward white to produce a pastel badge/tint background,
// mirroring the hand-picked `lightColor` pastels of the built-in types. Used to give
// custom (plugin) types a coloured badge derived from their `datalab_ui_color`.
function lightTint(hex, amount = 0.82) {
  const h = (hex || "").replace("#", "");
  if (h.length !== 6) return "#e0e0e0";
  const n = parseInt(h, 16);
  if (Number.isNaN(n)) return "#e0e0e0";
  const r = (n >> 16) & 255;
  const g = (n >> 8) & 255;
  const b = n & 255;
  const mix = (c) => Math.round(c + (255 - c) * amount);
  return `rgb(${mix(r)}, ${mix(g)}, ${mix(b)})`;
}

// Apply server-provided metadata to a built-in item type, or register a
// custom/plugin type that is not hardcoded above, in the shared `itemTypes` registry.
// - base_type: the built-in type string this model inherits from (e.g. "samples")
// - hidden_fields: base-component fields the plugin wants to hide (from model_config)
// - title: human-readable display name
// - ui_color: accent color for navbar/labels (`datalab_ui_color` on model_config)
export function registerDynamicItemType(
  type,
  {
    title,
    base_type,
    hidden_fields,
    ui_color,
    available = true,
    block_type_allow_list = null,
  } = {},
) {
  if (!type) return;

  const itemTypeAvailability = {
    available: available !== false,
    blockTypeAllowList: block_type_allow_list,
  };
  if (itemTypes[type]) {
    Object.assign(itemTypes[type], itemTypeAvailability);
    return;
  }

  const display = title || prettifyType(type);
  const color = ui_color || "#4a4a4a";
  itemTypes[type] = {
    itemInformationComponent: BASE_TYPE_COMPONENTS[base_type] || null,
    navbarColor: color,
    navbarName: display,
    lightColor: lightTint(color),
    labelColor: color,
    isCreateable: true,
    display: display.toLowerCase(),
    isDynamic: true,
    baseType: base_type || null,
    hiddenFields: hidden_fields || [],
    customPanel: PLUGIN_PANELS[type] || null,
    ...itemTypeAvailability,
  };
}

export const SAMPLE_TABLE_TYPES = ["samples", "cells"];

// Extend a list of allowed built-in types with the creatable custom/plugin item types
// (registered from `schemas`). Custom types all live in the Samples page for now, so
// they are only added when `allowedTypes` is a samples-table context, and kept out of
// e.g. the Inventory modals even when they inherit from StartingMaterial.
export function withCreatableDynamicTypes(allowedTypes, schemas) {
  const isSamplesContext = allowedTypes.some((type) => SAMPLE_TABLE_TYPES.includes(type));
  const dynamic = isSamplesContext
    ? Object.keys(schemas || {}).filter(
        (type) => itemTypes[type]?.isDynamic && itemTypes[type]?.isCreateable,
      )
    : [];
  return [...new Set([...allowedTypes, ...dynamic])].filter(
    (type) => itemTypes[type]?.available !== false,
  );
}
export const INVENTORY_TABLE_TYPES = ["starting_materials"];
export const EQUIPMENT_TABLE_TYPES = ["equipment"];
// Item types that are shared across the deployment, optionally restricted to groups
export const INVENTORY_TYPES = [...INVENTORY_TABLE_TYPES, ...EQUIPMENT_TABLE_TYPES];

// Curated palette of distinguishable preset colors offered for tag colors.
export const TAG_COLOR_PALETTE = [
  "#e74c3c",
  "#e67e22",
  "#f1c40f",
  "#2ecc71",
  "#1abc9c",
  "#3498db",
  "#9b59b6",
  "#34495e",
  "#95a5a6",
  "#e84393",
  "#00b894",
  "#fdcb6e",
];

// The color assigned to a newly created tag.
export const DEFAULT_TAG_COLOR = "#95a5a6";

// Shown to admins when they deactivate one or more accounts
export const DEACTIVATION_EXPLANATION =
  "Deactivated accounts are read-only: their users can still log in and access their own data and anything shared directly with them, but cannot make any changes, and lose any access they had through groups or as a manager. Any public links they have created will keep working.";

export const cellFormats = {
  coin: "coin",
  pouch: "pouch",
  in_situ_xrd: "in situ (XRD)",
  in_situ_nmr: "in situ (NMR)",
  in_situ_squid: "in situ (SQUID)",
  in_situ_optical: "in situ (optical)",
  swagelok: "swagelok",
  cylindrical: "cylindrical",
  other: "other",
};

export const HazardPictograms = {
  GHS01: {
    code: "GHS01",
    label: "Explosives",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS01.svg",
  },
  GHS02: {
    code: "GHS02",
    label: "Flammables",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS02.svg",
  },
  GHS03: {
    code: "GHS03",
    label: "Oxidizers",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS03.svg",
  },
  GHS04: {
    code: "GHS04",
    label: "Compressed Gases",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS04.svg",
  },
  GHS05: {
    code: "GHS05",
    label: "Corrosives",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS05.svg",
  },
  GHS06: {
    code: "GHS06",
    label: "Acute Toxicity",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS06.svg",
  },
  GHS07: {
    code: "GHS07",
    label: "Irritant",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS07.svg",
  },
  GHS08: {
    code: "GHS08",
    label: "Health Hazard",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS08.svg",
  },
  GHS09: {
    code: "GHS09",
    label: "Environment",
    pictogram: "https://pubchem.ncbi.nlm.nih.gov/images/ghs/GHS09.svg",
  },
};

export function getHCodesFromHazardStatement(hazardStatement) {
  const hazardCodeRegex = /H\d{3}/g;
  return hazardStatement.match(hazardCodeRegex) || [];
}

export function getPictogramsFromHazardInformation(hazardInformation) {
  const hCodes = getHCodesFromHazardStatement(hazardInformation);

  let pictograms = new Set([]);
  hCodes.forEach((code) => {
    const numericCode = Number(code.replace("H", ""));
    pictograms = pictograms.union(getPictogramsFromHazardCode(numericCode));
  });

  return pictograms;
}

export function getPictogramsFromHazardCode(code) {
  let pictograms = new Set([]);
  if (
    (code >= 200 && code <= 204) ||
    (code >= 209 && code <= 211) ||
    (code >= 240 && code <= 241)
  ) {
    pictograms.add(HazardPictograms.GHS01);
  }

  if (
    (code >= 205 && code <= 208) ||
    (code >= 220 && code <= 226) ||
    (code >= 228 && code <= 232) ||
    (code >= 241 && code <= 242) ||
    (code >= 250 && code <= 252) ||
    (code >= 260 && code <= 261) ||
    (code >= 282 && code <= 283)
  ) {
    pictograms.add(HazardPictograms.GHS02);
  }

  if (code >= 270 && code <= 272) {
    pictograms.add(HazardPictograms.GHS03);
  }
  if (code >= 280 && code <= 284) {
    pictograms.add(HazardPictograms.GHS04);
  }
  if (code === 290 || code === 314 || code === 318) {
    pictograms.add(HazardPictograms.GHS05);
  }
  if (
    (code >= 300 && code <= 301) ||
    (code >= 310 && code <= 311) ||
    (code >= 330 && code <= 331)
  ) {
    pictograms.add(HazardPictograms.GHS06);
  }
  if (
    code === 204 ||
    code === 302 ||
    code === 312 ||
    code === 315 ||
    code === 317 ||
    code === 319 ||
    code === 332 ||
    (code >= 335 && code <= 336) ||
    code === 420
  ) {
    pictograms.add(HazardPictograms.GHS07);
  }
  if (
    (code >= 304 && code <= 305) ||
    (code >= 2 && code <= 2) ||
    code === 334 ||
    (code >= 340 && code <= 341) ||
    (code >= 350 && code <= 351) ||
    (code >= 360 && code <= 361) ||
    (code >= 370 && code <= 373)
  ) {
    pictograms.add(HazardPictograms.GHS08);
  }
  if (code === 400 || (code >= 410 && code <= 411)) {
    pictograms.add(HazardPictograms.GHS09);
  }
  return pictograms;
}
