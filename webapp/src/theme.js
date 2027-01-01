// This file was edited with the assistance of an AI model and requires human review from the contributor.
// The colour theme of the web app, chosen by the user and remembered in their browser.
//
// `classic` is the original look: it leaves `data-theme` unset on the root element, so none of
// `styles/theme.css` applies, and every `var(--color-*, <fallback>)` in the components uses its
// fallback. The others set `data-theme` to `light` or `dark`, with `auto` following the system.

import { computed, ref, watchEffect } from "vue";
import { CONFIG } from "@/config.js";

export const THEMES = ["auto", "light", "dark", "classic"];

const STORAGE_KEY = "datalab-theme";
const CUSTOM_ACCENT = "--custom-accent-color";

const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
const systemIsDark = ref(systemDark.matches);
systemDark.addEventListener("change", (event) => (systemIsDark.value = event.matches));

function storedTheme() {
  try {
    return localStorage.getItem(STORAGE_KEY);
  } catch {
    // Storage can be blocked by the browser
    return null;
  }
}

// What the user has chosen, or otherwise the default of the deployment
export const theme = ref(
  [storedTheme(), CONFIG.DEFAULT_THEME].find((name) => THEMES.includes(name)) ?? "auto",
);

// What is displayed: `light`, `dark` or `classic`
export const activeTheme = computed(() => {
  if (theme.value !== "auto") return theme.value;
  return systemIsDark.value ? "dark" : "light";
});

export const isDark = computed(() => activeTheme.value === "dark");

export function setTheme(name) {
  theme.value = name;
  try {
    localStorage.setItem(STORAGE_KEY, name);
  } catch {
    // Still applies until the page is reloaded
  }
}

// Deployments written for the classic theme brand the app by colouring the navigation links in
// `custom/override.css`. Use that colour as the accent of the other themes, unless the
// deployment sets `--custom-accent-color` itself.
export function findCustomAccent(sheet) {
  let accent = null;
  let rules = [];
  try {
    rules = [...sheet.cssRules];
  } catch {
    // Stylesheets from other sites cannot be read
  }
  for (const rule of rules) {
    if (!rule.style) continue;
    if (rule.style.getPropertyValue(CUSTOM_ACCENT)) return null;
    if (rule.selectorText?.split(",").some((selector) => /^#nav a$/.test(selector.trim()))) {
      accent = rule.style.color || accent;
    }
  }
  return accent;
}

// Apply the theme to the page, and keep it up to date. Called once, before the app is mounted.
export function initTheme() {
  const root = document.documentElement;
  const sheet = document.querySelector('link[href="/custom/override.css"]')?.sheet;
  const accent = sheet && findCustomAccent(sheet);
  if (accent) {
    root.style.setProperty(CUSTOM_ACCENT, accent);
  }
  watchEffect(
    () => {
      if (activeTheme.value === "classic") {
        delete root.dataset.theme;
      } else {
        root.dataset.theme = activeTheme.value;
      }
    },
    { flush: "sync" },
  );
}
