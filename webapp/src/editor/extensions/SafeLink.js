import Link from "@tiptap/extension-link";

/**
 * Links without the `class` attribute of the default extension: the content can be written by
 * other users, who could otherwise use the app's own CSS classes to cover the page with a link.
 */
export const SafeLink = Link.extend({
  addAttributes() {
    const attributes = { ...this.parent?.() };
    delete attributes.class;
    return attributes;
  },
});
