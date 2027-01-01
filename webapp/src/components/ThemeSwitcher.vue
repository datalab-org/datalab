<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div class="px-4 py-2">
    <div id="theme-switcher-label" class="small text-muted mb-1">Theme</div>
    <div class="btn-group btn-group-sm" role="group" aria-labelledby="theme-switcher-label">
      <button
        v-for="name in themes"
        :key="name"
        type="button"
        class="btn btn-default text-capitalize"
        :class="{ active: name === theme }"
        :aria-pressed="name === theme"
        :title="descriptions[name]"
        :data-testid="`theme-${name}`"
        @click="setTheme(name)"
      >
        {{ name }}
      </button>
    </div>
  </div>
</template>

<script>
import { THEMES, setTheme, theme } from "@/theme.js";

export default {
  name: "ThemeSwitcher",
  setup() {
    return {
      theme,
      themes: THEMES,
      setTheme,
      descriptions: {
        auto: "Light or dark, following your system",
        light: "Light",
        dark: "Dark",
        classic: "The original datalab look",
      },
    };
  },
};
</script>
