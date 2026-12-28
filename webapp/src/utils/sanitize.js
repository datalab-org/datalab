// This file was edited with the assistance of an AI model and requires human review from the contributor.
import DOMPurify from "dompurify";

// A separate instance, so that the hook below does not apply to other uses of DOMPurify
const svgPurifier = DOMPurify(window);

// Matches CSS values that can load something from outside the file, i.e., any `url()` that is not
// a `#fragment` and any `image-set()`, or that contain escapes which could be used to hide these.
const EXTERNAL_CSS_REFERENCE = /url\(\s*["']?\s*[^\s"'#]|image-set\(|\\/i;

/**
 * Whether an SVG attribute can make the browser load anything from outside the SVG itself.
 *
 * The contents of other files are never sanitized, but can end up inside the page (e.g., an
 * external `<use>` is rendered as if it were part of it), where any scripts in them would run
 * as the current user.
 */
function isExternalReference(tagName, attrName, attrValue) {
  if (attrName === "href" || attrName === "xlink:href") {
    // Links are only followed when clicked
    if (tagName === "a") return false;
    const value = attrValue.trim();
    const isEmbeddedImage = ["image", "feimage"].includes(tagName) && /^data:image\//i.test(value);
    return !value.startsWith("#") && !isEmbeddedImage;
  }
  return EXTERNAL_CSS_REFERENCE.test(attrValue);
}

svgPurifier.addHook("uponSanitizeAttribute", (node, data) => {
  if (isExternalReference(node.nodeName.toLowerCase(), data.attrName, data.attrValue)) {
    data.keepAttr = false;
  }
});

/**
 * Sanitize an untrusted SVG string so it can be safely rendered via `v-html`.
 *
 * Allows the SVG element set (including filters and `<use>`) but strips scripts,
 * styles and event handlers, which are the vectors for XSS in SVG payloads, and any
 * references to other files.
 *
 * @param {string|null|undefined} svg - The raw SVG markup.
 * @returns {string} The sanitized SVG, or an empty string for falsy input.
 */
export function sanitizeSVG(svg) {
  if (!svg) return "";
  return svgPurifier.sanitize(svg, {
    USE_PROFILES: { svg: true, svgFilters: true },
    ADD_TAGS: ["use"], // Allow SVG <use> elements
    FORBID_TAGS: ["script", "style"], // Explicitly forbid scripts and styles
    FORBID_ATTR: ["onerror", "onload", "onclick"], // Remove event handlers
  });
}
