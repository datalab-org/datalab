import { API_URL, QR_CODE_RESOLVER_URL } from "@/resources.js";

const APP_URL = window.location.origin + import.meta.env.BASE_URL;

// `at` is the access token of a shared item, and datalab adds `redirect-to-ui` to its own API links
const EXPECTED_PARAMS = ["at", "redirect-to-ui"];

// The characters used in item IDs, collection IDs and refcodes
const ENTRY_ID = /^[\w.:-]+$/;

// The addresses that are followed by an entry's ID or refcode in links to this datalab
function getEntryUrls({ appUrl, apiUrl, resolverUrl }) {
  const urls = ["items", "edit", "collections"].map((page) => new URL(page, appUrl).href);
  urls.push(`${apiUrl}/items`);
  if (resolverUrl) urls.push(resolverUrl);
  return urls.map((url) => new URL(url.replace(/\/*$/, "/"), appUrl).href);
}

function isEntryUrl(url, entryUrls) {
  // Comparing the whole address also covers any username or port in it
  const address = url.href.split(/[?#]/)[0];
  return entryUrls.some((entryUrl) => {
    if (!address.startsWith(entryUrl)) return false;
    try {
      return ENTRY_ID.test(decodeURIComponent(address.slice(entryUrl.length)));
    } catch {
      return false;
    }
  });
}

/**
 * Check the text of a scanned QR code.
 *
 * `isLink` is whether the text is a web address, and `warning` is what to tell the user
 * before they open it, if it is not a normal link to an entry in this datalab.
 */
export function checkScannedLink(
  text,
  { appUrl = APP_URL, apiUrl = API_URL, resolverUrl = QR_CODE_RESOLVER_URL } = {},
) {
  let url;
  try {
    url = new URL(text);
  } catch {
    // Text that is not a full URL, such as a plain sample label
    return { isLink: false, warning: null };
  }
  if (!["http:", "https:"].includes(url.protocol)) return { isLink: false, warning: null };

  if (!isEntryUrl(url, getEntryUrls({ appUrl, apiUrl, resolverUrl }))) {
    return {
      isLink: true,
      warning: `This is not a link to an entry in this datalab. It opens a page on ${url.host}.`,
    };
  }

  const unexpected = [...new Set(url.searchParams.keys())].filter(
    (name) => !EXPECTED_PARAMS.includes(name),
  );
  if (unexpected.length) {
    return {
      isLink: true,
      warning: `This link has unexpected parameters: ${unexpected.join(", ")}.`,
    };
  }
  return { isLink: true, warning: null };
}
