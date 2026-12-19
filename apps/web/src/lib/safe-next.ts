/**
 * Validate a post-login `next` redirect target.
 *
 * Only same-origin absolute paths are allowed. Rejects protocol-
 * relative URLs (`//evil.example`), backslash variants that browsers
 * normalize to slashes (`/\evil.example`, `\\evil.example`), encoded
 * forms of the same (`/%5cevil.example`, `/%2f%2fevil.example`),
 * whitespace/control characters, and anything not starting with `/`.
 */
export function safeNext(raw: string | null | undefined): string {
  if (!raw) return '/';
  if (isSafePath(raw)) return raw;
  return '/';
}

function isSafePath(value: string, isDecoded = false): boolean {
  // No whitespace or control characters anywhere (browsers strip some).
  // A decoded %20 space inside a path segment is harmless, so the
  // decoded re-check only rejects tabs/newlines/controls.
  if ((isDecoded ? /[\t\n\r\u0000-\u001f\u007f]/ : /[\s\u0000-\u001f\u007f]/).test(value))
    return false;
  // Backslashes are treated as slashes by URL parsers: never allow.
  if (value.includes('\\')) return false;
  if (!value.startsWith('/')) return false;
  if (value.startsWith('//')) return false;
  // Check the decoded form too, so /%2f%2fevil and /%5cevil cannot
  // sneak past and be reinterpreted downstream.
  try {
    const decoded = decodeURIComponent(value);
    if (decoded !== value && !isSafePath(decoded, true)) return false;
  } catch {
    return false;
  }
  // Final authority: resolving against our origin must stay on it.
  try {
    const url = new URL(value, 'https://omnexa.invalid');
    if (url.origin !== 'https://omnexa.invalid') return false;
  } catch {
    return false;
  }
  return true;
}
