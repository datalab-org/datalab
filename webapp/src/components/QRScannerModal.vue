<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <form class="modal-enclosure" data-testid="qrcode-scanner">
    <Modal :model-value="modelValue" @update:model-value="$emit('update:modelValue', $event)">
      <template #header>Scan QR Code</template>
      <template #body>
        <div v-if="modelValue" class="form-row">
          <div v-if="decodedQRs != null" class="col">
            <div class="mb-2">Decoded QRs:</div>
            <ul class="list-group">
              <li
                v-for="{ text, isLink, warning } in scannedLinks"
                :key="text"
                class="list-group-item"
              >
                <div class="d-flex align-items-start">
                  <font-awesome-icon
                    :icon="isLink ? 'link' : 'qrcode'"
                    fixed-width
                    class="text-muted flex-shrink-0 mr-2 mt-1"
                  />
                  <!-- Long links are wrapped rather than cut off, so that users can check them -->
                  <a v-if="isLink" :href="text" class="scanned-text">{{ text }}</a>
                  <span v-else class="scanned-text">{{ text }}</span>
                </div>
                <div
                  v-if="warning"
                  class="alert alert-warning d-flex align-items-start mt-2 mb-0"
                  role="alert"
                  data-testid="scanned-link-warning"
                >
                  <font-awesome-icon icon="exclamation-triangle" class="flex-shrink-0 mr-2 mt-1" />
                  <div>
                    <strong>Check this link before opening it.</strong>
                    <div class="small">
                      {{ warning }} Only open it if you trust where the QR code came from.
                    </div>
                  </div>
                </div>
              </li>
            </ul>
          </div>
          <div v-else>
            <div v-show="!cameraReady">
              <div class="mx-auto w-100 text-center">
                <div class="alert alert-info text-center">
                  Trying to load camera. You may need to allow this page to have camera access in
                  your browser.
                </div>
                <font-awesome-icon
                  v-if="!cameraReady"
                  icon="spinner"
                  class="fa-spin pb-10"
                  fixed-width
                  style="color: var(--color-text-secondary, gray)"
                  size="2x"
                />
              </div>
            </div>
            <div
              v-show="cameraReady"
              ref="qrcode-scanner"
              class="form-group mx-auto"
              data-testid="qrcode-scanner"
            >
              <QrcodeStream @camera-on="cameraReady = true" @detect="onDetect" />
            </div>
            <div ref="qrcode-upload" data-testid="qrcode-upload">
              <div>Or upload an image:</div>
              <QrcodeCapture id="upload-qr" class="button button-default" @detect="onDetect" />
            </div>
          </div>
        </div>
      </template>
      <template #footer>
        <button
          type="button"
          class="btn btn-secondary"
          data-dismiss="modal"
          @click="$emit('update:modelValue', false)"
        >
          Close
        </button>
      </template>
    </Modal>
  </form>
</template>

<script>
import Modal from "@/components/Modal.vue";
import { checkScannedLink } from "@/scanned_links.js";
import { QrcodeStream, QrcodeCapture } from "vue-qrcode-reader";
export default {
  name: "QRScannerModal",
  components: {
    Modal,
    QrcodeCapture,
    QrcodeStream,
  },
  props: {
    modelValue: Boolean,
  },
  emits: ["update:modelValue"],
  data() {
    return {
      decodedQRs: null,
      cameraReady: false,
    };
  },
  computed: {
    scannedLinks() {
      return this.decodedQRs.map((text) => ({ text, ...checkScannedLink(text) }));
    },
  },
  methods: {
    onDetect(detectedQRs) {
      // get all raw values from decoded QRs
      this.decodedQRs = detectedQRs.map((qr) => qr.rawValue);
      // Reset camera stream div
      this.cameraReady = false;
    },
  },
};
</script>

<style scoped>
.scanned-text {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
