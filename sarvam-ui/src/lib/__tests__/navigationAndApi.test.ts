import { afterEach, describe, expect, it, vi } from 'vitest';
import { apiFetch, safeHref } from '../api';
import { resolveSafeCheckoutRedirectUrl } from '../cashfree';
import { localDateIso, localTomorrowIso, sanitizeNextPath } from '../navigation';

afterEach(() => {
  vi.restoreAllMocks();
});

describe('sanitizeNextPath', () => {
  it('accepts safe relative paths with query strings and hashes', () => {
    expect(sanitizeNextPath('/client/darion_demo_realty?tab=leads#top')).toBe(
      '/client/darion_demo_realty?tab=leads#top'
    );
    expect(sanitizeNextPath(' /agent-builder ')).toBe('/agent-builder');
  });

  it('rejects open-redirect and unsafe scheme payloads', () => {
    expect(sanitizeNextPath('//evil.example/login')).toBe('/client');
    expect(sanitizeNextPath('/\\evil.example')).toBe('/client');
    expect(sanitizeNextPath('http://evil.example/phish')).toBe('/client');
    expect(sanitizeNextPath('https://evil.example/phish')).toBe('/client');
    expect(sanitizeNextPath('javascript:alert(1)')).toBe('/client');
    expect(sanitizeNextPath('data:text/html,hi')).toBe('/client');
    expect(sanitizeNextPath('client/relative', '/login')).toBe('/login');
    expect(sanitizeNextPath(null, '/onboarding')).toBe('/onboarding');
  });
});

describe('localTomorrowIso & localDateIso', () => {
  it('returns YYYY-MM-DD format in Asia/Kolkata', () => {
    expect(localDateIso(0, 'Asia/Kolkata')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(localTomorrowIso('Asia/Kolkata')).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});

describe('safeHref', () => {
  it('allows relative /, https:, http:, and upi: URLs and rejects unsafe schemes', () => {
    expect(safeHref('/api/v1/invoices/123.pdf')).toBe('/api/v1/invoices/123.pdf');
    expect(safeHref('https://calendar.google.com/event?eid=1')).toBe(
      'https://calendar.google.com/event?eid=1'
    );
    expect(safeHref('http://localhost:8000/docs')).toBe('http://localhost:8000/docs');
    expect(safeHref('upi://pay?pa=merchant@upi&am=100')).toBe('upi://pay?pa=merchant@upi&am=100');
    expect(safeHref('//evil.example/file')).toBe('#');
    expect(safeHref('javascript:alert(1)')).toBe('#');
    expect(safeHref('data:text/html,<script>')).toBe('#');
    expect(safeHref(null)).toBe('#');
  });
});

describe('resolveSafeCheckoutRedirectUrl', () => {
  it('allows valid checkout bridge URLs and rejects unsafe schemes', () => {
    expect(
      resolveSafeCheckoutRedirectUrl(
        'https://tech.darion.in/pay.html?session_id=abc&mode=production&client_id=c1'
      )
    ).toBe('https://tech.darion.in/pay.html?session_id=abc&mode=production&client_id=c1');
    expect(resolveSafeCheckoutRedirectUrl('javascript:alert(1)')).toBeNull();
    expect(resolveSafeCheckoutRedirectUrl('//evil.example/pay')).toBeNull();
    expect(resolveSafeCheckoutRedirectUrl('')).toBeNull();
    expect(resolveSafeCheckoutRedirectUrl(null)).toBeNull();
  });
});

describe('apiFetch', () => {
  it('preserves Content-Type: application/json when custom headers are provided', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), { status: 200 })
    );

    const data = await apiFetch<{ ok: boolean }>('/api/v1/test', {
      method: 'POST',
      headers: { 'X-Trace-Id': 'trace-1' },
      body: JSON.stringify({ hello: 'world' }),
    });

    expect(data).toEqual({ ok: true });
    const [, init] = fetchSpy.mock.calls[0];
    const headers = new Headers(init?.headers);
    expect(headers.get('Content-Type')).toBe('application/json');
    expect(headers.get('X-Trace-Id')).toBe('trace-1');
  });

  it('handles 204 No Content and empty bodies without throwing', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response(null, { status: 204 }));
    await expect(apiFetch('/api/v1/item', { method: 'DELETE' })).resolves.toBeUndefined();

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(new Response('', { status: 200 }));
    await expect(apiFetch('/api/v1/empty')).resolves.toBeUndefined();
  });

  it('forwards AbortSignal and parses FastAPI detail errors', async () => {
    const controller = new AbortController();
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(JSON.stringify({ detail: 'Invalid workspace slug' }), { status: 400 })
    );

    await expect(
      apiFetch('/api/v1/bad', { signal: controller.signal })
    ).rejects.toThrow('Invalid workspace slug');

    expect(fetchSpy.mock.calls[0][1]?.signal).toBe(controller.signal);
  });
});
