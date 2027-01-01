<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <form class="modal-enclosure" @submit.prevent="submitForm">
    <Modal
      :model-value="modelValue"
      :disable-submit="Boolean(successMessage) || !Boolean(emailAddress)"
      @update:model-value="$emit('update:modelValue', $event)"
    >
      <template #body>
        <div class="form-row">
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
            <div class="form-success">{{ successMessage }}</div>
          </div>
        </div>
      </template>
    </Modal>
  </form>
</template>

<script>
import Modal from "@/components/Modal.vue";
import { requestMagicLink } from "@/server_fetch_utils.js";
export default {
  name: "CreateSampleModal",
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
      successMessage: "",
    };
  },
  computed: {
    emailRegistrationEnabled() {
      const loginOnly = this.$store.state.serverInfo?.features?.login_only_auth_mechanisms ?? [];
      return !loginOnly.includes("email");
    },
  },
  methods: {
    async submitForm() {
      this.validateEmail();
      if (this.emailValidationMessage) {
        return;
      }
      let response = await requestMagicLink(this.emailAddress, this.remember);
      if (response.status == "success") {
        this.emailSent = true;
        this.successMessage = `Email sent! Please check your inbox (and spam folder) for a link to ${
          this.emailRegistrationEnabled ? "sign in or register" : "sign in"
        }. It may take a few minutes to arrive.`;
      } else {
        this.emailError = true;
        this.emailValidationMessage =
          "Email failed to send; please verify the address you entered and try again.";
      }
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
  color: var(--color-danger, red);
}

.form-success {
  color: var(--color-accent, dodgerblue);
}

:deep(.form-error a) {
  color: var(--color-danger, #820000);
  font-weight: 600;
}
.modal-enclosure :deep(.modal-content) {
  max-height: 90vh;
  overflow: auto;
  scroll-behavior: smooth;
}
</style>
