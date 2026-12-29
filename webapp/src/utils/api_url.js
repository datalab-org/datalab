import { API_URL } from "@/resources.js";

// Encodes a value (e.g., an ID) as a single segment of a URL path. Valid IDs never contain slashes
// and are never `.` or `..`, so these are encoded twice, as some reverse proxies would otherwise
// decode them and resolve them to a different path.
export function encodePathSegment(value) {
  const segment = String(value);
  if (/[/\\]|^\.{1,2}$/.test(segment)) {
    return encodeURIComponent(encodeURIComponent(segment).replaceAll(".", "%2E"));
  }
  return encodeURIComponent(segment);
}

// Template tag that builds the URL of an API route, encoding any values that are inserted into it,
// e.g., apiUrl`/items/${refcode}`
export function apiUrl(strings, ...values) {
  return API_URL + String.raw({ raw: strings }, ...values.map(encodePathSegment));
}
