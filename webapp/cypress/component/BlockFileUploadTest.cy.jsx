import { createStore } from "vuex";

import FileMultiSelect from "@/components/FileMultiSelect.vue";
import FileSelectDropdown from "@/components/FileSelectDropdown.vue";
import { createUploadTargets } from "@/upload_targets.js";

const ITEM_ID = "test-item";
const BLOCK_ID = "b1";

describe("createUploadTargets", () => {
  it("hands uploaded files back to the caller that opened the dashboard", () => {
    const targets = createUploadTargets();
    const onUploaded = cy.stub();
    targets.open(onUploaded);
    targets.assign("u1");
    targets.assign("u2");
    targets.close();
    targets.assign("u3");
    targets.settle([
      { uploadId: "u1", fileId: "f1" },
      { uploadId: "u2", fileId: "f2" },
      { uploadId: "u3", fileId: "f3" },
    ]);
    expect(onUploaded).to.have.been.calledOnceWithExactly(["f1", "f2"]);
  });

  it("keeps separate callers apart and forgets settled or removed files", () => {
    const targets = createUploadTargets();
    const first = cy.stub();
    const second = cy.stub();
    targets.open(first);
    targets.assign("u1");
    targets.assign("u2");
    targets.open(second);
    targets.assign("u3");
    targets.release("u2");
    targets.settle([
      { uploadId: "u1", fileId: "f1" },
      { uploadId: "u2", fileId: "f2" },
      { uploadId: "u3", fileId: "f3" },
    ]);
    targets.settle([{ uploadId: "u1", fileId: "f1" }]);
    expect(first).to.have.been.calledOnceWithExactly(["f1"]);
    expect(second).to.have.been.calledOnceWithExactly(["f3"]);
  });

  it("does not let a failing caller stop the others", () => {
    const targets = createUploadTargets();
    const failing = cy.stub().throws(new Error("boom"));
    const working = cy.stub();
    targets.open(failing);
    targets.assign("u1");
    targets.open(working);
    targets.assign("u2");
    targets.settle([
      { uploadId: "u1", fileId: "f1" },
      { uploadId: "u2", fileId: "f2" },
    ]);
    expect(working).to.have.been.calledOnceWithExactly(["f2"]);
  });
});

function createItemStore(files) {
  return createStore({
    state: {
      all_item_data: {
        [ITEM_ID]: {
          files,
          file_ObjectIds: files.map((file) => file.immutable_id),
          blocks_obj: { [BLOCK_ID]: { block_id: BLOCK_ID } },
        },
      },
    },
    mutations: {
      addFileToSample(state, { file_id, file_info }) {
        const item = state.all_item_data[ITEM_ID];
        state.all_item_data[ITEM_ID] = {
          ...item,
          files: [...item.files, file_info],
          file_ObjectIds: [...item.file_ObjectIds, file_id],
        };
      },
    },
  });
}

function fakeUploader(store, uploadedFiles) {
  return cy.stub().callsFake(({ onUploaded }) => {
    uploadedFiles.forEach((file) =>
      store.commit("addFileToSample", { file_id: file.immutable_id, file_info: file }),
    );
    onUploaded(uploadedFiles.map((file) => file.immutable_id));
    return Promise.resolve();
  });
}

function mountPicker(component, { store, uploader, props = {} }) {
  const onUpdate = cy.spy().as("update");
  cy.mount(component, {
    props: {
      item_id: ITEM_ID,
      block_id: BLOCK_ID,
      extensions: [".xy"],
      "onUpdate:modelValue": onUpdate,
      ...props,
    },
    global: {
      plugins: [store],
      stubs: { "font-awesome-icon": true },
      provide: uploader ? { openBlockFileUpload: uploader } : {},
    },
  });
}

describe("Uploading files from a block file picker", () => {
  const existing = [{ immutable_id: "f1", name: "old.xy" }];

  it("hides the upload button outside the edit page", () => {
    mountPicker(FileSelectDropdown, { store: createItemStore(existing), uploader: null });
    cy.get("[data-testid=block-file-upload-button]").should("not.exist");
  });

  it("selects the uploaded file in a single-file picker", () => {
    const store = createItemStore(existing);
    const uploader = fakeUploader(store, [{ immutable_id: "f2", name: "new.xy" }]);
    mountPicker(FileSelectDropdown, { store, uploader });
    cy.get("[data-testid=block-file-upload-button]").click();
    cy.wrap(uploader).should("have.been.calledOnce");
    cy.wrap(uploader)
      .its("firstCall.args.0.note")
      .should("contain", "Accepted file types: .xy")
      .and("contain", "The first accepted file will be selected");
    cy.get("@update").should("have.been.calledOnceWithExactly", "f2");
  });

  it("does not attach files whose upload finishes after the picker is gone", () => {
    const store = createItemStore(existing);
    let onUploaded = null;
    const uploader = cy.stub().callsFake((options) => {
      onUploaded = options.onUploaded;
      return Promise.resolve();
    });
    const onUpdate = cy.spy().as("update");
    cy.mount(FileMultiSelect, {
      props: {
        item_id: ITEM_ID,
        block_id: BLOCK_ID,
        extensions: [".xy"],
        modelValue: [],
        "onUpdate:modelValue": onUpdate,
      },
      global: {
        plugins: [store],
        stubs: { "font-awesome-icon": true },
        provide: { openBlockFileUpload: uploader },
      },
    }).then(({ wrapper }) => {
      cy.get("[data-testid=block-file-upload-button]").click();
      cy.wrap(uploader)
        .should("have.been.calledOnce")
        .then(() => {
          wrapper.unmount();
          store.commit("addFileToSample", {
            file_id: "f2",
            file_info: { immutable_id: "f2", name: "new.xy" },
          });
          onUploaded(["f2"]);
        });
      cy.get("@update").should("not.have.been.called");
    });
  });

  it("adds uploaded files to the end of a multi-file selection", () => {
    const store = createItemStore(existing);
    const uploader = fakeUploader(store, [
      { immutable_id: "f2", name: "new.xy" },
      { immutable_id: "f3", name: "other.xy" },
    ]);
    mountPicker(FileMultiSelect, { store, uploader, props: { modelValue: ["f1"] } });
    cy.get("[data-testid=block-file-upload-button]").click();
    cy.get("@update").should("have.been.calledOnceWithExactly", ["f1", "f2", "f3"]);
  });

  it("does not select uploaded files of a type the block does not accept", () => {
    const store = createItemStore(existing);
    const uploader = fakeUploader(store, [
      { immutable_id: "f2", name: "new.xy" },
      { immutable_id: "f3", name: "notes.pdf" },
    ]);
    mountPicker(FileMultiSelect, { store, uploader, props: { modelValue: [] } });
    cy.get("[data-testid=block-file-upload-button]").click();
    cy.get("@update").should("have.been.calledOnceWithExactly", ["f2"]);
  });

  it("does not change the selection when no uploaded file is accepted", () => {
    const store = createItemStore(existing);
    const uploader = fakeUploader(store, [{ immutable_id: "f3", name: "notes.pdf" }]);
    mountPicker(FileSelectDropdown, { store, uploader });
    cy.get("[data-testid=block-file-upload-button]").click();
    cy.wrap(uploader).should("have.been.calledOnce");
    cy.get("@update").should("not.have.been.called");
  });
});
