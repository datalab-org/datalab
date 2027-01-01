<!-- This file was edited with the assistance of an AI model and requires human review from the contributor. -->
<template>
  <Navbar />

  <div id="tableContainer" class="container-fluid px-1 px-sm-3">
    <div class="w-100 px-0 px-sm-5 mx-auto">
      <StartingMaterialTable />
    </div>
  </div>
</template>

<script>
import Navbar from "@/components/Navbar";
import StartingMaterialTable from "@/components/StartingMaterialTable";

export default {
  name: "StartingMaterials",
  components: {
    Navbar,
    StartingMaterialTable,
  },
};
</script>

<style scoped>
#tableContainer.overlay:after {
  content: "";
  display: block;
  position: fixed; /* could also be absolute */
  top: 0;
  left: 0;
  height: 100%;
  width: 100%;
  z-index: 10;
  background-color: var(--color-backdrop, rgba(0, 0, 0, 0.2));
}
</style>
