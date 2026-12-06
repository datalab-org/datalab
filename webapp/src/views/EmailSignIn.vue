<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <div class="email-sign-in-page min-vh-100 px-3 py-5">
    <main class="email-sign-in-box card shadow-sm mx-auto">
      <div class="card-body p-4 p-sm-5 text-center">
        <div v-if="logoUrl" class="mb-4">
          <img class="logo-banner d-block mx-auto" :src="logoUrl" alt="Logo" />
        </div>

        <h1 class="h4 mb-3">{{ heading }}</h1>

        <div v-if="!isLoaded" class="text-muted">
          <font-awesome-icon icon="spinner" spin /> Loading...
        </div>

        <template v-else-if="done">
          <p class="text-success" data-testid="email-sign-in-success">{{ successMessage }}</p>
          <button type="button" class="btn btn-default" @click="goToApp">Continue to app</button>
        </template>

        <template v-else-if="!token">
          <p class="text-danger" data-testid="email-sign-in-error">
            This link is incomplete; please copy the full link from the email, or request a new one.
          </p>
          <router-link :to="{ name: 'login' }">Back to sign in</router-link>
        </template>

        <template v-else-if="mode === 'verify'">
          <p v-if="isSubmitting" class="text-muted">
            <font-awesome-icon icon="spinner" spin /> Verifying your email address...
          </p>
          <template v-else>
            <p class="text-danger" data-testid="email-sign-in-error">{{ errorMessage }}</p>
            <router-link :to="{ name: 'login' }">Sign in</router-link>
          </template>
        </template>

        <template v-else>
          <p v-if="pendingEmail" class="mb-4">
            Sign in to this datalab instance as <strong>{{ pendingEmail }}</strong>?
          </p>
          <p v-else class="text-muted small mb-4" data-testid="email-sign-in-other-browser">
            Sign-in links only work in the browser in which they were requested. If you requested
            this one in another browser, open the link there, or enter the code from the email in
            that browser's sign-in window.
          </p>
          <button
            type="button"
            class="btn btn-primary btn-lg px-5"
            :disabled="isSubmitting"
            data-testid="email-sign-in-button"
            @click="signIn"
          >
            <font-awesome-icon v-if="isSubmitting" icon="spinner" spin />
            Sign in
          </button>
          <p v-if="errorMessage" class="text-danger mt-3 mb-2" data-testid="email-sign-in-error">
            {{ errorMessage }}
          </p>
          <router-link v-if="errorMessage" :to="{ name: 'login' }">Back to sign in</router-link>
        </template>
      </div>
    </main>
  </div>
</template>

<script>
import { getPendingEmailSignIn, redeemEmailSignIn } from "@/server_fetch_utils.js";
import { LOGO_URL } from "@/resources.js";

/**
 * The page that emailed sign-in and verification links point to, with the token in the URL
 * fragment (which is never sent to any server). Sign-in only happens when the user clicks the
 * button, so that link scanners that merely open the page cannot use the link; the API also
 * only accepts sign-in links from the browser that requested them.
 */
export default {
  name: "EmailSignIn",
  props: {
    // "signin" for sign-in/registration links, "verify" for contact email verification links
    mode: {
      type: String,
      default: "signin",
    },
  },
  data() {
    return {
      logoUrl: LOGO_URL,
      token: null,
      pendingEmail: null,
      isLoaded: false,
      isSubmitting: false,
      done: false,
      errorMessage: "",
    };
  },
  computed: {
    heading() {
      return this.mode === "verify" ? "Verify your email address" : "Sign in to datalab";
    },
    successMessage() {
      return this.mode === "verify"
        ? "Your email address has been verified."
        : "You are now signed in.";
    },
  },
  async mounted() {
    this.token = this.readTokenFromLocation();
    if (this.token && this.mode === "verify") {
      // Verification links only work from a session already signed in to the account that
      // requested them, so cannot be used by link scanners; no confirmation is needed
      this.isLoaded = true;
      await this.redeem();
      return;
    }
    if (this.token) {
      this.pendingEmail = await getPendingEmailSignIn();
    }
    this.isLoaded = true;
  },
  methods: {
    readTokenFromLocation() {
      const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
      // Older links passed the token in the query string
      const token = params.get("token") || this.$route.query.token;
      if (token) {
        // Keep the token out of the browser history and any later `Referer` headers
        window.history.replaceState(window.history.state, "", window.location.pathname);
      }
      return typeof token === "string" && token ? token : null;
    },
    async redeem() {
      this.isSubmitting = true;
      this.errorMessage = "";
      try {
        await redeemEmailSignIn({ token: this.token });
        this.done = true;
        if (this.mode !== "verify") {
          this.goToApp();
        }
      } catch (error) {
        this.errorMessage = String(error);
      } finally {
        this.isSubmitting = false;
      }
    },
    async signIn() {
      await this.redeem();
    },
    goToApp() {
      // Full page load so that the app reloads the signed-in user and its startup data
      window.location.href = this.$router.resolve({ name: "samples" }).href;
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
