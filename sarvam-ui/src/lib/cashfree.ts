/** Cashfree JS v3 SDK loader and singleton initializer. */

export type CashfreeMode = 'sandbox' | 'production';

export interface CashfreeCheckoutResult {
  error?: { message?: string; code?: string };
  redirect?: boolean;
  paymentDetails?: { paymentMessage?: string };
}

interface CashfreeInstance {
  checkout: (options: {
    paymentSessionId: string;
    redirectTarget?: '_modal' | '_self' | '_top' | '_blank';
  }) => Promise<CashfreeCheckoutResult>;
}

declare global {
  interface Window {
    Cashfree?: (options: { mode: CashfreeMode }) => CashfreeInstance;
  }
}

const CASHFREE_SDK_URL = 'https://sdk.cashfree.com/js/v3/cashfree.js';
let sdkLoadPromise: Promise<void> | null = null;
const cachedInstances = new Map<CashfreeMode, CashfreeInstance>();

function loadCashfreeSdk(): Promise<void> {
  if (typeof window === 'undefined') {
    return Promise.reject(new Error('Cashfree checkout requires a browser environment.'));
  }
  if (typeof window.Cashfree === 'function') {
    return Promise.resolve();
  }
  if (!sdkLoadPromise) {
    sdkLoadPromise = new Promise<void>((resolve, reject) => {
      const existing = document.querySelector<HTMLScriptElement>(
        `script[src="${CASHFREE_SDK_URL}"]`
      );
      if (existing) {
        existing.addEventListener('load', () => resolve(), { once: true });
        existing.addEventListener(
          'error',
          () => reject(new Error('Unable to load Cashfree Checkout SDK.')),
          { once: true }
        );
        return;
      }
      const script = document.createElement('script');
      script.src = CASHFREE_SDK_URL;
      script.async = true;
      script.onload = () => resolve();
      script.onerror = () => {
        sdkLoadPromise = null;
        reject(new Error('Unable to load Cashfree Checkout SDK.'));
      };
      document.head.appendChild(script);
    });
  }
  return sdkLoadPromise;
}

export async function openCashfreeCheckout(params: {
  paymentSessionId: string;
  mode: CashfreeMode;
  redirectTarget?: '_modal' | '_self' | '_top' | '_blank';
}): Promise<CashfreeCheckoutResult> {
  await loadCashfreeSdk();
  const factory = window.Cashfree;
  if (typeof factory !== 'function') {
    throw new Error('Cashfree Checkout SDK failed to initialize.');
  }
  let instance = cachedInstances.get(params.mode);
  if (!instance) {
    instance = factory({ mode: params.mode });
    cachedInstances.set(params.mode, instance);
  }
  return instance.checkout({
    paymentSessionId: params.paymentSessionId,
    redirectTarget: params.redirectTarget ?? '_modal',
  });
}
