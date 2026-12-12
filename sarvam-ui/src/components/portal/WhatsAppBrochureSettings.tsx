import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { apiFetch } from '../../lib/api';

type MetaSdk = {
  init: (options: { appId: string; version: string }) => void;
  login: (
    callback: (response: { authResponse?: { code?: string } }) => void,
    options: { config_id: string; response_type: 'code'; override_default_response_type: true; extras: { setup: object } },
  ) => void;
};

type MetaWindow = Window & { FB?: MetaSdk; fbAsyncInit?: () => void };
type AssetIds = { waba_id: string; phone_number_id: string };
type Connection = AssetIds & {
  token_expires_at: string | null;
  webhook_status: 'pending' | 'subscribed' | 'error';
  phone_registered: boolean;
  brochure_template_name: string;
  brochure_template_language: string;
  brochure_media_url: string;
  has_uploaded_pdf: boolean;
};
type Settings = {
  enabled: boolean;
  app_id: string;
  config_id: string;
  graph_version: string;
  uploads_enabled: boolean;
  connection: Connection | null;
};

let sdkLoad: Promise<MetaSdk> | undefined;

function loadMetaSdk(): Promise<MetaSdk> {
  const metaWindow = window as MetaWindow;
  if (metaWindow.FB) return Promise.resolve(metaWindow.FB);
  sdkLoad ??= new Promise<MetaSdk>((resolve, reject) => {
    const script = document.createElement('script');
    const previousInit = metaWindow.fbAsyncInit;
    metaWindow.fbAsyncInit = () => {
      previousInit?.();
      if (metaWindow.FB) resolve(metaWindow.FB);
      else reject(new Error('Meta login failed to initialize.'));
    };
    script.src = 'https://connect.facebook.net/en_US/sdk.js';
    script.async = true;
    script.crossOrigin = 'anonymous';
    script.onerror = () => {
      script.remove();
      metaWindow.fbAsyncInit = previousInit;
      sdkLoad = undefined;
      reject(new Error('Meta login could not load. Check browser settings and reload the page.'));
    };
    document.head.appendChild(script);
  });
  return sdkLoad;
}

export function MetaEmbeddedSignupButton({ appId, configId, version, onCode }: {
  appId: string;
  configId: string;
  version: string;
  onCode: (data: AssetIds & { code: string }) => Promise<void>;
}) {
  const [sdk, setSdk] = useState<MetaSdk>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const cancel = useRef<() => void>(() => {});

  useEffect(() => {
    let active = true;
    loadMetaSdk().then((loaded) => {
      if (!active) return;
      loaded.init({ appId, version });
      setSdk(loaded);
    }).catch((err: Error) => {
      if (active) setError(err.message);
    });
    return () => {
      active = false;
      cancel.current();
    };
  }, [appId, version]);

  function launch() {
    if (!sdk || pending) return;
    setPending(true);
    setError('');
    let code: string | undefined;
    let ids: AssetIds | undefined;
    let done = false;
    let timer: number;
    const cleanup = () => {
      done = true;
      window.removeEventListener('message', sessionMessage);
      window.clearTimeout(timer);
    };
    cancel.current = cleanup;
    const fail = (message: string) => {
      cleanup();
      setPending(false);
      setError(message);
    };
    const submitWhenReady = () => {
      if (done || !code || !ids) return;
      cleanup();
      void onCode({ ...ids, code })
        .catch((err: Error) => setError(err.message))
        .finally(() => setPending(false));
    };
    function sessionMessage(event: MessageEvent) {
      if (!['https://www.facebook.com', 'https://web.facebook.com', 'https://facebook.com'].includes(event.origin)) {
        return;
      }
      try {
        const message = typeof event.data === 'string' ? JSON.parse(event.data) : event.data;
        if (message?.type !== 'WA_EMBEDDED_SIGNUP') return;
        if (message.event === 'FINISH') {
          const wabaId = String(message.data?.waba_id ?? '');
          const phoneId = String(message.data?.phone_number_id ?? '');
          if (!/^\d+$/.test(wabaId) || !/^\d+$/.test(phoneId)) {
            fail('Meta did not return a WhatsApp account and phone.');
            return;
          }
          ids = { waba_id: wabaId, phone_number_id: phoneId };
          submitWhenReady();
        } else if (message.event === 'CANCEL' || message.event === 'ERROR') {
          fail('Meta signup ended before the phone was connected.');
        } else if (String(message.event).startsWith('FINISH_')) {
          fail('Choose the WhatsApp Cloud API flow with a business phone number.');
        }
      } catch {
        // The SDK can send other, unrelated messages.
      }
    }
    window.addEventListener('message', sessionMessage);
    timer = window.setTimeout(() => fail('Meta signup timed out. Try again.'), 10 * 60 * 1000);
    try {
      sdk.login((response) => {
        if (done) return;
        code = response.authResponse?.code;
        if (!code) {
          fail('Meta signup closed before authorization.');
          return;
        }
        window.clearTimeout(timer);
        timer = window.setTimeout(() => fail('Meta did not return the phone in time. Try again.'), 20_000);
        submitWhenReady();
      }, { config_id: configId, response_type: 'code', override_default_response_type: true, extras: { setup: {} } });
    } catch {
      fail('Meta signup could not open.');
    }
  }

  return (
    <>
      <button type="button" className="h-8 px-3 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-50 text-white font-medium" disabled={!sdk || pending} onClick={launch}>
        {pending ? 'Connecting…' : 'Connect with Meta'}
      </button>
      {error && <p role="alert" className="text-red-700">{error}</p>}
    </>
  );
}

export function WhatsAppBrochureSettings({ clientId }: { clientId: string }) {
  const endpoint = `/api/v1/clients/${encodeURIComponent(clientId)}/whatsapp/brochure`;
  const [settings, setSettings] = useState<Settings>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let active = true;
    apiFetch<Settings>(endpoint).then((value) => {
      if (active) setSettings(value);
    }).catch(() => {});
    return () => { active = false; };
  }, [endpoint]);

  if (!settings?.enabled) return null;
  const connection = settings.connection;
  const ready = connection?.phone_registered && connection.webhook_status === 'subscribed';

  async function submit(event: FormEvent<HTMLFormElement>, register: boolean) {
    event.preventDefault();
    const form = event.currentTarget;
    setBusy(true);
    setNotice('');
    try {
      const data = new FormData(form);
      if (register) {
        await apiFetch(`${endpoint}/register`, { method: 'POST', body: JSON.stringify({ pin: data.get('pin') }) });
      } else {
        const file = data.get('pdf');
        if (file instanceof File && file.size) data.delete('media_url');
        else data.delete('pdf');
        await apiFetch(endpoint, { method: 'PUT', body: data });
      }
      if (register) form.reset();
      else {
        const input = form.elements.namedItem('pdf');
        if (input instanceof HTMLInputElement) input.value = '';
      }
      setSettings(await apiFetch<Settings>(endpoint));
      setNotice(register ? 'WhatsApp phone activated.' : 'Brochure settings saved.');
    } catch (err) {
      setNotice(err instanceof Error ? err.message : 'The settings could not be saved.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-3 border-t border-portal-border pt-4" aria-label="Post-call WhatsApp brochure">
      <h4 className="font-semibold text-tx">Post-call WhatsApp brochure</h4>
      {connection && (
        <p className="text-tx-secondary">
          Phone ID {connection.phone_number_id} · {ready ? 'Ready to send' : 'Activation required'}
          {connection.token_expires_at && ` · Meta authorization expires ${new Date(connection.token_expires_at).toLocaleString()}`}
        </p>
      )}
      {settings.config_id && (
        <MetaEmbeddedSignupButton appId={settings.app_id} configId={settings.config_id} version={settings.graph_version}
          onCode={async (data) => {
            try {
              await apiFetch(`${endpoint}/exchange`, { method: 'POST', body: JSON.stringify(data) });
            } finally {
              const updated = await apiFetch<Settings>(endpoint).catch(() => undefined);
              if (updated) setSettings(updated);
            }
          }}
        />
      )}
      {connection && !ready && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => void submit(event, true)}>
          {!connection.phone_registered && (
            <label className="flex flex-col gap-1">
              Six-digit WhatsApp two-step verification PIN
              <input className="rounded-lg border border-portal-border bg-white px-2 py-1.5 text-tx" name="pin" type="password" inputMode="numeric" pattern="[0-9]{6}" required />
            </label>
          )}
          <button className="h-8 px-3 rounded-lg border border-portal-border bg-portal-surface hover:bg-sr-fog disabled:opacity-50 text-tx font-medium" disabled={busy}>Activate WhatsApp phone</button>
        </form>
      )}
      {connection && ready && (
        <form className="grid gap-3" key={`${connection.phone_number_id}:${connection.brochure_media_url}:${connection.has_uploaded_pdf}`} onSubmit={(event) => void submit(event, false)}>
          <label className="flex flex-col gap-1">
            Approved template name
            <input className="rounded-lg border border-portal-border bg-white px-2 py-1.5 text-tx" name="template_name" required pattern="[a-z0-9_]+" defaultValue={connection.brochure_template_name} />
          </label>
          <label className="flex flex-col gap-1">
            Template language
            <input className="rounded-lg border border-portal-border bg-white px-2 py-1.5 text-tx" name="template_language" required defaultValue={connection.brochure_template_language} />
          </label>
          <p className="text-tx-secondary">The template needs a document header and three body fields in order: caller name, visit time, and listing details.</p>
          <label className="flex flex-col gap-1">
            Public HTTPS PDF link
            <input className="rounded-lg border border-portal-border bg-white px-2 py-1.5 text-tx" name="media_url" type="url" defaultValue={connection.brochure_media_url} />
          </label>
          {settings.uploads_enabled && (
            <label className="flex flex-col gap-1">
              {connection.has_uploaded_pdf ? 'Replace uploaded PDF' : 'Or upload a PDF'}
              <input name="pdf" type="file" accept="application/pdf,.pdf" />
            </label>
          )}
          <button className="h-8 px-3 rounded-lg border border-portal-border bg-portal-surface hover:bg-sr-fog disabled:opacity-50 text-tx font-medium justify-self-start" disabled={busy}>Save brochure settings</button>
        </form>
      )}
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
