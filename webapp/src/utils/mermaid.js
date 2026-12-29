// Mermaid is large and only needed to render diagrams, so it is loaded (and initialised) on first
// use, in its own chunk.
let mermaidPromise = null;

export function loadMermaid() {
  if (!mermaidPromise) {
    mermaidPromise = import("mermaid")
      .then(({ default: mermaid }) => {
        mermaid.initialize({
          startOnLoad: false,
          theme: "default",
          securityLevel: "sandbox",
          // Settings that cannot be changed by the diagrams themselves: the defaults, plus those
          // for how the IDs of their elements are generated
          secure: [
            "secure",
            "securityLevel",
            "startOnLoad",
            "maxTextSize",
            "suppressErrorRendering",
            "maxEdges",
            "deterministicIds",
            "deterministicIDSeed",
          ],
        });
        return mermaid;
      })
      .catch((error) => {
        // Allow a retry, e.g., after a network error
        mermaidPromise = null;
        throw error;
      });
  }
  return mermaidPromise;
}
