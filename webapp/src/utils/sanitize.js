import DOMPurify from "dompurify";

// A separate instance, so that the hook below does not apply to other uses of DOMPurify
const svgPurifier = DOMPurify(window);

// Matches CSS values that can load something from outside the file, i.e., any `url()` that is not
// a `#fragment` and any `image-set()`, or that contain escapes which could be used to hide these.
const EXTERNAL_CSS_REFERENCE = /url\(\s*["']?\s*[^\s"'#]|image-set\(|\\/i;

/**
 * Whether an SVG attribute can make the browser load anything from outside the SVG itself.
 *
 * The contents of any other files are not sanitized, so must not be included in the page.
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
 * This is only used by plugins (e.g., for SVGs in chat messages). Where possible, show SVGs in an
 * `<img>` instead, as in the media block, which does not need sanitizing.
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
