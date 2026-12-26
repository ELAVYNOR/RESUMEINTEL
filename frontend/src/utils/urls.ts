/** True for a plain HTTP(S) URL. The original value is preserved. */
export function isWebUrl(value: unknown): value is string {
  if (typeof value !== "string" || !/^https?:\/\/[^\s/?#]/i.test(value)) return false;
  if (/\s/.test(value)) return false;
  try {
    const url = new URL(value);
    return (url.protocol === "http:" || url.protocol === "https:") && Boolean(url.hostname);
  } catch {
    return false;
  }
}
