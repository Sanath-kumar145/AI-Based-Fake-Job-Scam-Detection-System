/**
 * Strict internal-path validator for post-login redirects.
 * Prevents open redirects via external URLs, protocol-relative paths,
 * backslashes, control characters, or unauthorized admin targets.
 */

const ALLOWED_USER_PATHS = new Set([
  '/dashboard',
  '/analyze',
  '/history',
  '/reports',
  '/notifications',
  '/profile',
]);

const RESULTS_PATH_REGEX = /^\/results\/[A-Za-z0-9_-]+$/;
const CONTROL_OR_WHITESPACE_REGEX = /[\u0000-\u001F\u007F\s]/;

export function getSafeRedirectPath(rawPath, fallback = '/dashboard') {
  if (typeof rawPath !== 'string' || !rawPath) {
    return fallback;
  }

  // Reject control characters, whitespace (incl. tabs/newlines), backslashes,
  // protocol-relative prefixes, and non-root paths.
  if (
    CONTROL_OR_WHITESPACE_REGEX.test(rawPath) ||
    rawPath.includes('\\') ||
    !rawPath.startsWith('/') ||
    rawPath.startsWith('//')
  ) {
    return fallback;
  }

  if (ALLOWED_USER_PATHS.has(rawPath) || RESULTS_PATH_REGEX.test(rawPath)) {
    return rawPath;
  }

  return fallback;
}
