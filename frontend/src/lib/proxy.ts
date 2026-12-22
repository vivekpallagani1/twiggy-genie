export function resolveBackendBaseUrl(): string {
  const raw =
    process.env.BACKEND_INTERNAL_URL ||
    process.env.NEXT_PUBLIC_API_BASE_URL ||
    "http://127.0.0.1:8000";
  return raw.replace(/\/+$/, "");
}

export function isSafeProxyPathSegments(segments: string[]): boolean {
  if (!Array.isArray(segments) || segments.length === 0) return false;
  for (const seg of segments) {
    if (!seg || seg === "." || seg === ".." || seg.includes("\\") || seg.includes("..")) {
      return false;
    }
    if (!/^[A-Za-z0-9._~-]+$/.test(seg)) {
      return false;
    }
  }
  return true;
}
