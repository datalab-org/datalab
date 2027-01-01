<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <a
    type="button"
    class="dropdown-item btn login btn-link"
    aria-label="Account settings"
    @click="$emit('open-account-settings')"
  >
    <font-awesome-icon icon="cog" /> &nbsp;&nbsp;Account settings
    <span v-if="isUnverified" class="notification-wrapper"><NotificationDot /></span>
  </a>
  <div v-if="user.role === 'admin'" class="dropdown-item admin-row">
    <router-link to="/admin" class="btn login btn-link admin-link" aria-label="Administration">
      <font-awesome-icon icon="users-cog" /> &nbsp;Administration
      <span v-if="hasUnverifiedUser" class="notification-wrapper"><NotificationDot /></span>
    </router-link>
    <StyledTooltip :delay="300">
      <template #anchor>
        <div class="custom-control custom-switch super-user-toggle" @click.stop>
          <input
            id="superUserModeToggle"
            type="checkbox"
            class="custom-control-input"
            :checked="adminSuperUserMode"
            @change="toggleSuperUserMode"
          />
          <label class="custom-control-label" for="superUserModeToggle"></label>
        </div>
      </template>
      <template #content> Super-user mode: enables read access to all items </template>
    </StyledTooltip>
  </div>
  <ThemeSwitcher />
  <a
    type="button"
    class="dropdown-item btn login btn-link"
    aria-label="Logout"
    :href="apiUrl + '/logout'"
    ><font-awesome-icon icon="sign-out-alt" /> &nbsp;&nbsp;Logout</a
  >
</template>

<script>
import NotificationDot from "@/components/NotificationDot.vue";
import StyledTooltip from "@/components/StyledTooltip.vue";
import ThemeSwitcher from "@/components/ThemeSwitcher.vue";
import { API_URL } from "@/resources.js";

export default {
  components: {
    NotificationDot,
    StyledTooltip,
    ThemeSwitcher,
  },
  props: {
    modelValue: Boolean,
    user: { type: Object, required: true },
  },
  emits: ["update:modelValue", "open-account-settings"],
  data() {
    return {
      apiUrl: API_URL,
    };
  },
  computed: {
    isUnverified() {
      return this.$store.getters.getCurrentUserIsUnverified;
    },
    hasUnverifiedUser() {
      return this.$store.getters.getHasUnverifiedUser;
    },
    adminSuperUserMode() {
      return this.$store.getters.isAdminSuperUserModeActive;
    },
  },
  methods: {
    toggleSuperUserMode(event) {
      this.$store.commit("setAdminSuperUserMode", event.target.checked);
      window.location.reload();
    },
  },
};
</script>

<style scoped>
.btn:disabled {
  cursor: not-allowed;
}

.user-display-name {
  font-weight: bold;
}

.notification-wrapper {
  position: relative;
  display: inline-block;
  margin-left: 0.25rem;
  vertical-align: middle;
}

.admin-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.admin-row .admin-link {
  padding: 0;
  flex-grow: 1;
  text-decoration: none;
  color: inherit;
}

.admin-row .admin-link:hover {
  text-decoration: none;
}

.super-user-toggle {
  margin-left: 1rem;
  padding-left: 2.25rem;
}

.super-user-toggle .custom-control-label {
  cursor: pointer;
}

/* Brick red styling for super-user mode toggle when checked */
.super-user-toggle .custom-control-input:checked ~ .custom-control-label::before {
  background-color: #a52a2a;
  border-color: var(--color-danger, #a52a2a);
}

.super-user-toggle .custom-control-input:checked ~ .custom-control-label::after {
  background-color: var(--color-surface, #fff);
}
</style>
