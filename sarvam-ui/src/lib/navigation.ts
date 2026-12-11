/**
 * Navigation, redirect sanitization, and local-timezone date helpers.
 */

const DEFAULT_FALLBACK_PATH = '/client';

/**
 * Validates post-authentication redirect paths so only safe same-origin
 * relative paths are followed (rejects //, /\, http:, https:, javascript:, etc.).
 */
export function sanitizeNextPath(
  next: string | null | undefined,
  fallback = DEFAULT_FALLBACK_PATH
): string {
  const trimmed = (next ?? '').trim();
  if (!trimmed) return fallback;
  if (/[\x00-\x1f\x7f]/.test(trimmed)) return fallback;
  if (!trimmed.startsWith('/')) return fallback;
  if (trimmed.startsWith('//') || trimmed.startsWith('/\\')) return fallback;
  // Reject any backslash before query/hash or scheme-like prefix in path
  const pathPart = trimmed.split(/[?#]/, 1)[0] ?? '';
  if (pathPart.includes('\\')) return fallback;
  try {
    const parsed = new URL(trimmed, 'https://app.local');
    if (parsed.origin !== 'https://app.local') return fallback;
    return `${parsed.pathname}${parsed.search}${parsed.hash}`;
  } catch {
    return fallback;
  }
}

/**
 * Formats a local calendar date (YYYY-MM-DD) in the target IANA timezone
 * (defaults to Asia/Kolkata) instead of UTC toISOString().slice(0, 10).
 */
export function localDateIso(offsetDays = 0, timeZone = 'Asia/Kolkata'): string {
  const target = new Date(Date.now() + offsetDays * 86_400_000);
  try {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(target);
  } catch {
    const y = target.getFullYear();
    const m = String(target.getMonth() + 1).padStart(2, '0');
    const d = String(target.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
  }
}

/**
 * Returns tomorrow's date (YYYY-MM-DD) in IST / local timezone.
 */
export function localTomorrowIso(timeZone = 'Asia/Kolkata'): string {
  return localDateIso(1, timeZone);
}

/**
 * Returns current YYYY-MM in IST / local timezone.
 */
export function localMonthIso(timeZone = 'Asia/Kolkata'): string {
  return localDateIso(0, timeZone).slice(0, 7);
}
