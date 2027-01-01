<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <header class="app-header">
    <div
      v-if="logo_url"
      class="navbar-logo pt-3"
      style="display: flex; justify-content: center; align-items: center"
    >
      <a v-if="homepage_url" :href="homepage_url" style="display: inline-block" target="_blank">
        <img class="logo-banner" :width="logo_width + 'px'" :src="logo_url" />
      </a>
      <img v-else class="logo-banner" :width="logo_width + 'px'" :src="logo_url" />
    </div>

    <router-link v-else-if="activeTheme !== 'classic'" to="/" class="navbar-wordmark">{{
      website_title
    }}</router-link>

    <div
      class="navbar-user container d-flex flex-column align-items-center pt-3"
      data-testid="navbar-logindetails"
    >
      <LoginDetails />
    </div>

    <div id="nav" data-testid="navbar-navigation">
      <router-link to="/about">About</router-link>
      <span class="nav-separator" aria-hidden="true">{{ " | " }}</span>
      <router-link to="/samples">Samples</router-link>
      <span class="nav-separator" aria-hidden="true">{{ " | " }}</span>
      <template v-if="!hideCollections">
        <router-link to="/collections">Collections</router-link>
        <span class="nav-separator" aria-hidden="true">{{ " | " }}</span>
      </template>
      <router-link to="/starting-materials">Inventory</router-link>
      <span class="nav-separator" aria-hidden="true">{{ " | " }}</span>
      <router-link to="/equipment">Equipment</router-link>
      <span class="nav-separator" aria-hidden="true">{{ " | " }}</span>
      <router-link to="/item-graph"
        ><font-awesome-icon icon="project-diagram" />&nbsp;Graph View</router-link
      >
    </div>
  </header>
  <div v-if="!isLoggedIn" class="container">
    <div class="alert alert-info col-md-6 col-lg-4 text-center mx-auto info-banner">
      <div class="info-banner-text">
        <font-awesome-icon icon="info-circle" fixed-width /> Please login to view or create items.
      </div>
    </div>
  </div>
  <div v-if="adminSuperUserMode" class="container">
    <div class="alert alert-warning col-md-8 col-lg-8 text-center mx-auto super-user-banner">
      <div class="super-user-banner-text">
        <font-awesome-icon icon="exclamation-triangle" fixed-width /> Super-user mode is currently
        active. You have read access to all items.
        <div>
          <a href="#" class="disable-link" @click.prevent="disableSuperUserMode">(disable)</a>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import {
  API_URL,
  LOGO_URL,
  LOGO_WIDTH,
  HOMEPAGE_URL,
  HIDE_COLLECTIONS,
  WEBSITE_TITLE,
} from "@/resources.js";
import { activeTheme } from "@/theme.js";
import LoginDetails from "@/components/LoginDetails.vue";

export default {
  name: "Navbar",
  components: {
    LoginDetails,
  },
  setup() {
    return { activeTheme };
  },
  data() {
    return {
      website_title: WEBSITE_TITLE,
      apiUrl: API_URL,
      logo_url: LOGO_URL,
      logo_width: LOGO_WIDTH,
      homepage_url: HOMEPAGE_URL,
      hideCollections: HIDE_COLLECTIONS,
      user: null,
    };
  },
  computed: {
    isLoggedIn() {
      return Boolean(this.$store.state.currentUserDisplayName);
    },
    adminSuperUserMode() {
      return this.$store.getters.isAdminSuperUserModeActive;
    },
  },
  methods: {
    disableSuperUserMode() {
      this.$store.commit("setAdminSuperUserMode", false);
      window.location.reload();
    },
  },
};
</script>

<style scoped>
.logo-banner {
  max-width: 200px;
  display: block;
  margin-left: auto;
  margin-right: auto;
  filter: alpha(opacity=100);
  opacity: 1;
}
a > .logo-banner:hover {
  filter: alpha(opacity=40);
  opacity: 0.4;
}

.info-banner {
  background-color: var(--color-surface, white);
  border-color: var(--color-accent, #007bff);
  color: var(--color-accent, #004085);
  background: repeating-linear-gradient(
    45deg,
    #004085,
    #004085 1px,
    transparent 1px,
    transparent 10px
  );
}

.info-banner-text {
  background-color: var(--color-surface, white);
  display: inline-block;
  padding: 0.25rem 0.5rem;
}

.super-user-banner {
  background-color: var(--color-surface, white);
  background: repeating-linear-gradient(
    45deg,
    #a52a2a,
    #a52a2a 1px,
    transparent 1px,
    transparent 10px
  );
  border-color: var(--color-danger, #a52a2a);
  color: var(--color-danger, #721c24);
}

.super-user-banner-text {
  background-color: var(--color-surface, white);
  display: inline-block;
  padding: 0.25rem 0.5rem;
}

.super-user-banner .disable-link {
  color: var(--color-danger, #721c24);
  text-decoration: underline;
}

.super-user-banner .disable-link:hover {
  color: var(--color-danger, #721c24);
}
</style>
