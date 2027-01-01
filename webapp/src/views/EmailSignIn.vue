<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div class="email-sign-in-page min-vh-100 px-3 py-5">
    <main class="email-sign-in-box card shadow-sm mx-auto">
      <div class="card-body p-4 p-sm-5 text-center">
        <img v-if="logoUrl" class="logo-banner d-block mx-auto mb-4" :src="logoUrl" alt="Logo" />

        <p v-if="errorMessage" class="text-danger" data-testid="email-sign-in-error">
          {{ errorMessage }}
        </p>

        <div v-if="isLoading" class="text-muted">
          <font-awesome-icon icon="spinner" spin /> Loading...
        </div>

        <p v-else-if="isVerified" class="text-success" data-testid="email-sign-in-success">
          Your email address has been verified.
        </p>

        <template v-else-if="link && !isVerification && !errorMessage">
          <p v-if="otherUserName" data-testid="email-sign-in-other-user">
            You are signed in as <strong>{{ otherUserName }}</strong>. This link will sign you out,
            and sign you in as <strong>{{ link.email }}</strong>. If you did not request it, stay
            signed in to your current account.
          </p>
          <p v-else>
            Sign in as <strong>{{ link.email }}</strong>?
          </p>
          <button
            type="button"
            class="btn btn-default btn-block"
            data-testid="email-sign-in-button"
            @click="signIn"
          >
            {{ otherUserName ? "Switch account" : "Sign in" }}
          </button>
        </template>

        <a v-if="!isLoading" class="d-inline-block mt-3" :href="appUrl">
          {{ leaveLabel }}
        </a>
      </div>
    </main>
  </div>
</template>

<script>
import { getUserInfo, redeemMagicLink } from "@/server_fetch_utils.js";
import { LOGO_URL } from "@/resources.js";

// Read the contents of a magic link token, to show who it is for. Only the server can check
// that they are genuine, which it does before signing anyone in.
function parseToken(token) {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    const bytes = Uint8Array.from(atob(payload), (char) => char.charCodeAt(0));
    const { email, intent } = JSON.parse(new TextDecoder().decode(bytes));
    return email ? { token, email, intent } : null;
  } catch {
    return null;
  }
}

/**
 * The page that emailed links open, with the token in the URL fragment. Anyone can share a link
 * that signs in to their own account, so the user must confirm who they are signing in as.
 */
export default {
  name: "EmailSignIn",
  data() {
    return {
      logoUrl: LOGO_URL,
      link: null,
      currentUser: null,
      isLoading: true,
      isVerified: false,
      errorMessage: "",
    };
  },
  computed: {
    appUrl() {
      // Opened as a full page load, so that App.vue runs the startup fetches it skips here
      return this.$router.resolve("/").href;
    },
    isVerification() {
      return this.link?.intent === "verify";
    },
    leaveLabel() {
      if (!this.currentUser) return "Back to login";
      const isSwitching = this.otherUserName && !this.isVerification && !this.errorMessage;
      return isSwitching ? "Stay signed in" : "Continue to app";
    },
    otherUserName() {
      const user = this.currentUser;
      const ownsEmail = user?.identities?.some(
        ({ identity_type, identifier }) =>
          identity_type === "email" && identifier === this.link?.email,
      );
      return !user || ownsEmail ? null : user.display_name || user.contact_email || "another user";
    },
  },
  async mounted() {
    const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
    // Keep the token out of the browser history
    window.history.replaceState(window.history.state, "", window.location.pathname);

    this.link = parseToken(token);
    this.currentUser = await getUserInfo();
    if (!this.link) {
      this.errorMessage = "This link is not valid; please copy the full link from the email.";
    } else if (this.isVerification) {
      // These links never sign anyone in, and only work for the account that requested them
      this.isVerified = await this.redeem();
    }
    this.isLoading = false;
  },
  methods: {
    async redeem() {
      try {
        await redeemMagicLink(this.link.token);
        return true;
      } catch (error) {
        this.errorMessage = String(error);
        return false;
      }
    },
    async signIn() {
      this.isLoading = true;
      if (await this.redeem()) {
        window.location.href = this.appUrl;
      } else {
        this.isLoading = false;
      }
    },
  },
};
</script>

<style scoped>
.email-sign-in-page {
  background-color: var(--login-background, #f5f6f8);
}

.email-sign-in-box {
  max-width: var(--login-max-width, 26rem);
  background: var(--login-box-background, #fff);
  color: var(--login-box-color, inherit);
}

.logo-banner {
  max-width: min(100%, var(--login-logo-max-width, 240px));
  max-height: var(--login-logo-max-height, 120px);
  object-fit: contain;
}
</style>
