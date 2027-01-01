<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <template v-if="user != null">
    <div v-on-click-outside="() => (isUserDropdownVisible = false)" class="dropdown">
      <button
        id="userDropdown"
        class="btn dropdown-toggle border"
        :class="{ 'super-user-active': adminSuperUserMode }"
        type="button"
        aria-haspopup="true"
        aria-expanded="false"
        data-toggle="dropdown"
        @click="isUserDropdownVisible = !isUserDropdownVisible"
      >
        <UserBubbleLogin :creator="user" :size="24" />&nbsp;
        <span class="user-display-name">{{ userDisplayName }}</span>&nbsp;
      </button>
      <div
        v-show="isUserDropdownVisible"
        class="dropdown-menu"
        :class="{ 'super-user-active': adminSuperUserMode }"
        style="display: block"
        aria-labelledby="UserDropdown"
      >
        <UserDropdown
          v-model="isUserDropdownVisible"
          :user="user"
          @open-account-settings="openAccountSettings"
        />
      </div>
    </div>
    <!-- Kept outside the dropdown so that clicks on teleported dialogs (which count as
    "outside" the dropdown) do not hide the modal along with the dropdown menu -->
    <EditAccountSettingsModal v-model="isAccountSettingsOpen" />
  </template>
  <template v-else-if="!isUserLoaded">
    <div class="dropdown">
      <button
        id="userDropdown"
        class="btn dropdown-toggle border"
        type="button"
        aria-haspopup="true"
        aria-expanded="false"
        data-toggle="dropdown"
      >
        <font-awesome-icon icon="spinner" spin />&nbsp;Loading...
      </button>
    </div>
  </template>
  <template v-else>
    <div v-on-click-outside="() => (isLoginDropdownVisible = false)" class="dropdown">
      <button
        id="loginDropdown"
        data-testid="login-dropdown-button"
        class="btn border dropdown-toggle"
        type="button"
        data-toggle="dropdown"
        aria-haspopup="true"
        aria-expanded="false"
        @click="isLoginDropdownVisible = !isLoginDropdownVisible"
      >
        <font-awesome-icon icon="sign-in-alt" />&nbsp;Login/Register
      </button>
      <div
        v-show="isLoginDropdownVisible"
        data-testid="login-dropdown-menu"
        class="dropdown-menu"
        style="display: block"
        aria-labelledby="loginButton"
      >
        <LoginDropdown />
      </div>
    </div>
  </template>
  <div
    v-if="isUnverified"
    data-testid="unverified-banner"
    class="container mt-4 mb-0 alert alert-warning text-center"
  >
    Your account is waiting to be approved by an administrator. Until then, you will be unable to
    view, make or edit entries. Once it has been approved, reload this page to continue.
  </div>
</template>

<script>
import UserBubbleLogin from "@/components/UserBubbleLogin.vue";
import { getUserInfo, getInfo } from "@/server_fetch_utils.js";
import UserDropdown from "@/components/UserDropdown.vue";
import LoginDropdown from "@/components/LoginDropdown.vue";
import EditAccountSettingsModal from "@/components/EditAccountSettingsModal.vue";
import { vOnClickOutside } from "@vueuse/components";

export default {
  directives: {
    onClickOutside: vOnClickOutside,
  },
  components: {
    UserBubbleLogin,
    UserDropdown,
    LoginDropdown,
    EditAccountSettingsModal,
  },
  props: {
    modelValue: Boolean,
  },
  data() {
    return {
      isLoginDropdownVisible: false,
      isUserDropdownVisible: false,
      isAccountSettingsOpen: false,
      user: null,
      isUserLoaded: false,
    };
  },
  computed: {
    userDisplayName() {
      return this.$store.getters.getCurrentUserDisplayName;
    },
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
  watch: {
    modelValue(newValue) {
      if (newValue) {
        this.openModal();
      } else {
        this.closeModal();
      }
    },
  },
  async mounted() {
    this.getUser();
    if (this.$store.state.serverInfo == null) {
      getInfo();
    }
  },
  methods: {
    openAccountSettings() {
      this.isUserDropdownVisible = false;
      this.isAccountSettingsOpen = true;
    },
    async getUser() {
      this.user = await getUserInfo();
      this.isUserLoaded = true;
      if (this.user != null) {
        this.$store.commit(
          "setIsUnverified",
          this.user.account_status == "unverified" ? true : false,
        );
      }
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

#userDropdown:hover,
#userDropdown:focus {
  box-shadow: 0 0 0 0.2rem rgba(0, 123, 255, 0.25);
}

.super-user-active {
  border-color: #a52a2a !important;
}

#userDropdown.super-user-active:hover,
#userDropdown.super-user-active:focus {
  border-color: #a52a2a !important;
  box-shadow: 0 0 0 0.2rem rgba(165, 42, 42, 0.25) !important;
}

.dropdown-menu.super-user-active {
  border-color: #a52a2a;
  min-width: auto;
}
</style>
