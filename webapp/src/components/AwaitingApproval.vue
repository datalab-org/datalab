<template>
  <div class="container d-flex flex-column align-items-center pt-3" data-testid="awaiting-approval">
    <!-- Shows the account menu, and the banner for unverified accounts -->
    <LoginDetails />
  </div>
</template>

<script>
import LoginDetails from "@/components/LoginDetails.vue";

export default {
  components: {
    LoginDetails,
  },
};
</script>
