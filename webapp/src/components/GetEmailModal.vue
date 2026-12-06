<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <form class="modal-enclosure" @submit.prevent="submitForm">
    <Modal
      :model-value="modelValue"
      :disable-submit="disableSubmit"
      @update:model-value="$emit('update:modelValue', $event)"
    >
      <template #body>
        <div v-if="!emailSent" class="form-row">
          <div class="form-group">
            <label v-if="emailRegistrationEnabled" for="email-address" class="col-form-label"
              >Enter your email address to receive a sign-in/registration link:</label
            >
            <label v-else for="email-address" class="col-form-label"
              >Enter the email address of your existing account to receive a sign-in link. New
              accounts cannot be registered via email on this deployment.</label
            >
            <input
              id="email-address"
              v-model="emailAddress"
              type="text"
              class="form-control"
              required
            />
            <div class="form-error">{{ emailValidationMessage }}</div>
          </div>
        </div>
        <div v-else class="form-row">
          <div class="form-group">
            <div class="form-success mb-3" data-testid="email-sent-message">
              Email sent to <strong>{{ emailAddress }}</strong>! Please check your inbox (and spam
              folder); it may take a few minutes to arrive. Click the link in the email, which must
              be opened in this browser, or enter the code from the email below.
            </div>
            <label for="sign-in-code" class="col-form-label">Sign-in code:</label>
            <input
              id="sign-in-code"
              v-model="code"
              type="text"
              class="form-control sign-in-code"
              autocomplete="one-time-code"
              autocapitalize="characters"
              spellcheck="false"
              placeholder="ABCD-EFGH"
              data-testid="sign-in-code-input"
            />
            <div class="form-error" data-testid="sign-in-code-error">{{ codeErrorMessage }}</div>
            <button type="button" class="btn btn-link btn-sm px-0 mt-2" @click="startOver">
              Use a different email address
            </button>
          </div>
        </div>
      </template>
    </Modal>
  </form>
</template>

<script>
import Modal from "@/components/Modal.vue";
import { requestMagicLink, redeemEmailSignIn } from "@/server_fetch_utils.js";
export default {
  name: "GetEmailModal",
  components: {
    Modal,
  },
  props: {
    modelValue: Boolean,
    // Whether the session created by the magic link should persist beyond the browser session
    remember: {
      type: Boolean,
      default: false,
    },
  },
  emits: ["update:modelValue"],
  data() {
    return {
      emailAddress: null,
      emailSent: false,
      emailError: null,
      emailValidationMessage: "",
      code: "",
      codeErrorMessage: "",
      isSubmitting: false,
    };
  },
  computed: {
    emailRegistrationEnabled() {
      const loginOnly = this.$store.state.serverInfo?.features?.login_only_auth_mechanisms ?? [];
      return !loginOnly.includes("email");
    },
    disableSubmit() {
      if (this.isSubmitting) {
        return true;
      }
      return this.emailSent ? !this.code.trim() : !this.emailAddress;
    },
  },
  methods: {
    async submitForm() {
      if (this.emailSent) {
        await this.submitCode();
      } else {
        await this.requestEmail();
      }
    },
    async requestEmail() {
      this.validateEmail();
      if (this.emailValidationMessage) {
        return;
      }
      this.isSubmitting = true;
      let response = await requestMagicLink(this.emailAddress, this.remember);
      this.isSubmitting = false;
      if (response.status == "success") {
        this.emailSent = true;
      } else {
        this.emailError = true;
        this.emailValidationMessage =
          "Email failed to send; please verify the address you entered and try again.";
      }
    },
    async submitCode() {
      this.isSubmitting = true;
      this.codeErrorMessage = "";
      try {
        await redeemEmailSignIn({ code: this.code });
        // Full page load so that the app reloads the signed-in user and its startup data
        const next = this.$route.query.next;
        const isLocalPath =
          typeof next === "string" &&
          next.startsWith("/") &&
          !next.startsWith("//") &&
          !next.includes("\\");
        window.location.href = this.$router.resolve(isLocalPath ? next : { name: "samples" }).href;
      } catch (error) {
        this.codeErrorMessage = String(error);
        this.isSubmitting = false;
      }
    },
    startOver() {
      this.emailSent = false;
      this.code = "";
      this.codeErrorMessage = "";
    },
    validateEmail() {
      if (this.emailAddress == null) {
        this.emailValidationMessage = "Please enter your email address.";
      } else if (!/^\S+@\S+\.\S+$/.test(this.emailAddress)) {
        this.emailValidationMessage =
          "Email address appears to be invalid; please verify and contact us if this error persists.";
      } else {
        this.emailValidationMessage = "";
      }
    },
  },
};
</script>

<style scoped>
.form-error {
  color: red;
}

.form-success {
  color: dodgerblue;
}

.sign-in-code {
  font-family: var(--font-monospace);
  font-size: 1.25rem;
  letter-spacing: 0.15em;
  text-transform: uppercase;
}

:deep(.form-error a) {
  color: #820000;
  font-weight: 600;
}
.modal-enclosure :deep(.modal-content) {
  max-height: 90vh;
  overflow: auto;
  scroll-behavior: smooth;
}
</style>
