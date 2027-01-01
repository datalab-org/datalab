<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div class="bubble-wrapper">
    <NotificationDot />
    <StyledTooltip :delay="500">
      <template #anchor>
        <img
          :src="
            'https://www.gravatar.com/avatar/' +
            (creator.gravatar_hash || '') +
            '?d=' +
            gravatar_style
          "
          class="avatar"
          :width="size"
          :height="size"
        />
      </template>
      <template #content>
        {{ creator.display_name }}
      </template>
    </StyledTooltip>
  </div>
</template>

<script>
import { GRAVATAR_STYLE } from "@/resources.js";
import NotificationDot from "./NotificationDot.vue";
import StyledTooltip from "@/components/StyledTooltip";
import { getUsersList } from "@/server_fetch_utils.js";

export default {
  components: {
    NotificationDot,
    StyledTooltip,
  },
  props: {
    creator: {
      type: Object,
      required: true,
    },
    size: {
      type: Number,
      default: 32,
      required: false,
    },
  },
  data() {
    return {
      gravatar_style: GRAVATAR_STYLE,
    };
  },
  computed: {
    hasUnverifiedUser() {
      return this.$store.getters.getHasUnverifiedUser;
    },
  },
  created() {
    if (this.creator.role == "admin") {
      getUsersList();
    }
  },
};
</script>

<style scoped>
.avatar {
  position: relative;
  border-radius: 50%;
  border: 2px solid var(--color-border-strong, grey);
  opacity: 1;
  cursor: pointer;
}
.avatar:hover {
  border: 2px solid var(--color-border-strong, black);
  transition: border 0.25s ease;
  box-shadow: var(--shadow-hover, 0 0 5px 0 skyblue);
}

.bubble-wrapper {
  position: relative;
  display: inline-block;
}
</style>
