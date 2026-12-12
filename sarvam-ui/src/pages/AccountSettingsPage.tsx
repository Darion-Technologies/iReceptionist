import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { Modal } from '../components/ui/Modal';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { apiFetch, type AuthUser } from '../lib/api';

type Section = 'profile' | 'mobile' | 'password' | 'sessions' | 'google';
type Action = Section | 'send-code' | 'sign-out';
type Feedback = { section: Section; message: string; error?: boolean };

const membershipLabels = {
  client_owner: 'Workspace owner',
  client_manager: 'Workspace manager',
  rm_coordinator: 'Coordinator',
  viewer: 'Viewer',
} satisfies Record<AuthUser['memberships'][number]['role'], string>;

const labelClass = 'mb-1 block text-sm font-medium text-tx';

function SettingsFeedback({ feedback, section }: { feedback: Feedback | null; section: Section }) {
  if (feedback?.section !== section) return null;
  return feedback.error
    ? <ErrorBanner message={feedback.message} />
    : <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-950">{feedback.message}</p>;
}

function AccountSettings({ user }: { user: AuthUser }) {
  const navigate = useNavigate();
  const { refreshAuth } = useAuth();
  const [draftName, setDraftName] = useState<string | null>(null);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [newPhone, setNewPhone] = useState('');
  const [challenge, setChallenge] = useState<{ phone: string; preview?: string } | null>(null);
  const [code, setCode] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [confirmSessions, setConfirmSessions] = useState(false);
  const [pending, setPending] = useState<Action | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const phoneInput = useRef<HTMLInputElement>(null);
  const codeInput = useRef<HTMLInputElement>(null);
  const mobileButton = useRef<HTMLButtonElement>(null);
  const mobileHeading = useRef<HTMLHeadingElement>(null);
  const sessionsHeading = useRef<HTMLHeadingElement>(null);
  const name = draftName ?? user.full_name;
  const hasPassword = user.has_password !== false;
  const isSuperadmin = user.global_role === 'superadmin';

  useEffect(() => {
    if (challenge) codeInput.current?.focus();
    else if (mobileOpen) phoneInput.current?.focus();
  }, [challenge, mobileOpen]);

  async function run(action: Action, section: Section, operation: () => Promise<void>) {
    if (pending) return;
    setPending(action);
    setFeedback(null);
    try {
      await operation();
    } catch (error) {
      setFeedback({ section, error: true, message: error instanceof Error ? error.message : 'Try again in a moment.' });
    } finally {
      setPending(null);
    }
  }

  function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run('profile', 'profile', async () => {
      await apiFetch('/api/v1/auth/account', { method: 'PATCH', body: JSON.stringify({ full_name: name.trim() }) });
      const updated = await refreshAuth();
      if (updated?.user) setDraftName(null);
      setFeedback({ section: 'profile', message: 'Profile saved.' });
    });
  }

  function savePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (password !== confirmation) {
      setFeedback({ section: 'password', error: true, message: 'The new passwords don’t match.' });
      return;
    }
    void run('password', 'password', async () => {
      await apiFetch('/api/v1/auth/account', {
        method: 'PATCH',
        body: JSON.stringify({ ...(hasPassword ? { current_password: currentPassword } : {}), new_password: password }),
      });
      setCurrentPassword('');
      setPassword('');
      setConfirmation('');
      await refreshAuth();
      setFeedback({ section: 'password', message: 'Password saved. Other sessions were signed out.' });
    });
  }

  function sendCode() {
    return run('send-code', 'mobile', async () => {
      const result = await apiFetch<{ sent: boolean; phone: string; error?: string; dev_otp_preview?: string }>(
        '/api/v1/auth/mobile/send-otp',
        { method: 'POST', body: JSON.stringify({ phone: challenge?.phone ?? newPhone }) },
      );
      if (!result.sent && !result.dev_otp_preview) throw new Error(result.error || 'We couldn’t send a code. Try again.');
      setCode('');
      setChallenge({ phone: result.phone, preview: result.dev_otp_preview });
      setFeedback({ section: 'mobile', message: result.dev_otp_preview ? 'A test code is ready.' : 'Verification code sent.' });
    });
  }

  function closeMobile(verified = false) {
    setMobileOpen(false);
    setChallenge(null);
    setCode('');
    setNewPhone('');
    setFeedback(null);
    if (verified) mobileHeading.current?.focus();
    else mobileButton.current?.focus();
  }

  function verifyMobile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!challenge) return;
    void run('mobile', 'mobile', async () => {
      await apiFetch('/api/v1/auth/mobile/verify-otp', {
        method: 'POST',
        body: JSON.stringify({ otp: code, phone: challenge.phone }),
      });
      await refreshAuth();
      closeMobile(true);
      setFeedback({ section: 'mobile', message: 'Mobile number verified and saved.' });
    });
  }

  return (
    <div className="space-y-5">
      <section aria-labelledby="account-identity" className="rounded-2xl bg-[#171942] p-5 text-white sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 id="account-identity" className="wrap-break-word text-[clamp(1.55rem,4vw,2.15rem)] leading-tight font-semibold tracking-tight">{user.full_name}</h2>
            <p className="mt-1 wrap-break-word text-sm text-indigo-100">{user.email}</p>
          </div>
          <span className="rounded-md bg-white/10 px-3 py-1.5 text-sm text-indigo-50">{isSuperadmin ? 'Platform superadmin' : 'Workspace account'}</span>
        </div>
        <p className="mt-3 text-sm text-indigo-100">{user.email_verified ? 'Email verified' : 'Email verification pending'}</p>
      </section>

      <div className="grid min-w-0 items-start gap-4 lg:grid-cols-2">
        <div className="min-w-0 space-y-4">
          <form aria-labelledby="account-profile" onSubmit={saveProfile} className="app-panel space-y-4">
            <h2 id="account-profile" className="text-lg font-semibold">Profile</h2>
            <SettingsFeedback feedback={feedback} section="profile" />
            <div>
              <label htmlFor="account-name" className={labelClass}>Full name</label>
              <input id="account-name" autoComplete="name" value={name} required minLength={2} maxLength={120}
                onChange={(event) => setDraftName(event.target.value)} className="app-field" />
            </div>
            <button disabled={pending !== null || name.trim() === user.full_name} className="action-link action-link-primary">{pending === 'profile' ? 'Saving profile…' : 'Save profile'}</button>
          </form>

          <section aria-labelledby="account-mobile" className="app-panel space-y-4">
            <h2 id="account-mobile" ref={mobileHeading} tabIndex={-1} className="text-lg font-semibold">Mobile number</h2>
            <p className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">{user.phone || 'No mobile number on file'}</span>
              {user.phone && <span className={`rounded-md px-2 py-1 text-xs font-medium ${user.phone_verified ? 'bg-emerald-50 text-emerald-950' : 'bg-amber-50 text-amber-950'}`}>{user.phone_verified ? 'Verified' : 'Verification pending'}</span>}
            </p>
            <SettingsFeedback feedback={feedback} section="mobile" />
            <button ref={mobileButton} type="button" aria-expanded={mobileOpen} aria-controls="account-mobile-flow" disabled={pending !== null}
              onClick={() => {
                if (mobileOpen) closeMobile();
                else {
                  setNewPhone(user.phone_verified ? '' : user.phone);
                  setFeedback(null);
                  setMobileOpen(true);
                }
              }} className="action-link action-link-secondary">
              {mobileOpen ? 'Cancel verification' : user.phone_verified ? 'Change mobile number' : 'Verify mobile number'}
            </button>
            <div id="account-mobile-flow" hidden={!mobileOpen}>
              {mobileOpen && (challenge ? (
                <form onSubmit={verifyMobile} className="space-y-3 border-t border-portal-border pt-4">
                  <p className="text-sm text-tx-secondary">Enter the code for <strong className="text-tx">{challenge.phone}</strong>.</p>
                  {challenge.preview && <p className="rounded-lg bg-amber-50 p-2 text-sm text-amber-950">Staging test code <strong>{challenge.preview}</strong></p>}
                  <label htmlFor="account-mobile-code" className={labelClass}>Verification code</label>
                  <input ref={codeInput} id="account-mobile-code" autoComplete="one-time-code" inputMode="numeric" required pattern="[0-9]{6}" maxLength={6}
                    value={code} onChange={(event) => setCode(event.target.value)} className="app-field sm:max-w-52" />
                  <div className="flex flex-wrap gap-2">
                    <button type="submit" disabled={pending !== null} className="action-link action-link-primary">{pending === 'mobile' ? 'Verifying…' : 'Verify and save'}</button>
                    <button type="button" disabled={pending !== null} onClick={() => void sendCode()} className="action-link action-link-secondary">Resend code</button>
                    <button type="button" disabled={pending !== null} onClick={() => { setChallenge(null); setCode(''); setFeedback(null); }} className="action-link action-link-secondary">Edit number</button>
                  </div>
                </form>
              ) : (
                <form onSubmit={(event) => { event.preventDefault(); void sendCode(); }} className="space-y-3 border-t border-portal-border pt-4">
                  <p id="account-phone-help" className="text-sm text-tx-secondary">Include your country code. Your saved number changes after verification succeeds.</p>
                  <label htmlFor="account-new-mobile" className={labelClass}>Mobile number to verify</label>
                  <input ref={phoneInput} id="account-new-mobile" type="tel" autoComplete="tel" aria-describedby="account-phone-help"
                    required maxLength={32} value={newPhone} onChange={(event) => setNewPhone(event.target.value)} className="app-field" />
                  <button disabled={pending !== null} className="action-link action-link-primary">{pending === 'send-code' ? 'Sending code…' : 'Send verification code'}</button>
                </form>
              ))}
            </div>
          </section>
        </div>

        <div className="min-w-0 space-y-4">
          <form aria-labelledby="account-password" onSubmit={savePassword} className="app-panel space-y-4">
            <div>
              <h2 id="account-password" className="text-lg font-semibold">Password</h2>
              <p className="mt-1 text-sm text-tx-secondary">Saving a new password signs out other sessions. This device stays signed in.</p>
            </div>
            <SettingsFeedback feedback={feedback} section="password" />
            {hasPassword && (
              <div><label htmlFor="account-current-password" className={labelClass}>Current password</label>
                <input id="account-current-password" autoComplete="current-password" type="password" required
                  value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} className="app-field" /></div>
            )}
            <div>
              <label htmlFor="account-new-password" className={labelClass}>New password</label>
              <input id="account-new-password" autoComplete="new-password" type="password" required minLength={8} maxLength={128}
                aria-describedby="account-password-help" value={password} onChange={(event) => setPassword(event.target.value)} className="app-field" />
              <p id="account-password-help" className="mt-1 text-xs text-tx-secondary">Use at least 8 characters.</p>
            </div>
            <div>
              <label htmlFor="account-confirm-password" className={labelClass}>Confirm new password</label>
              <input id="account-confirm-password" autoComplete="new-password" type="password" required minLength={8} maxLength={128}
                value={confirmation} onChange={(event) => setConfirmation(event.target.value)} className="app-field" />
            </div>
            <button disabled={pending !== null} className="action-link action-link-primary">{pending === 'password' ? 'Saving password…' : 'Save password'}</button>
          </form>

          <section aria-labelledby="account-google" className="app-panel space-y-3">
            <h2 id="account-google" className="text-lg font-semibold">Google sign-in</h2>
            <SettingsFeedback feedback={feedback} section="google" />
            {user.google_connected ? (
              <p className="text-sm text-tx-secondary">Google is connected.</p>
            ) : user.email_verified ? (
              <button type="button" disabled={pending !== null} className="action-link action-link-secondary"
                onClick={() => void run('google', 'google', async () => {
                  const result = await apiFetch<{ auth_url: string | null; detail?: string }>(
                    '/api/v1/auth/google/start?mode=json&next_path=%2Faccount',
                  );
                  if (!result.auth_url) throw new Error(result.detail || 'Google sign-in is unavailable.');
                  window.location.assign(result.auth_url);
                })}>Connect Google</button>
            ) : (
              <>
                <p className="text-sm text-tx-secondary">Verify {user.email} to connect Google.</p>
                <button type="button" disabled={pending !== null} className="action-link action-link-secondary"
                  onClick={() => void run('google', 'google', async () => {
                    const result = await apiFetch<{ already_verified: boolean }>(
                      '/api/v1/auth/resend-verification', { method: 'POST' },
                    );
                    if (result.already_verified) await refreshAuth();
                    else setFeedback({ section: 'google', message: 'Verification email requested.' });
                  })}>Send verification email</button>
              </>
            )}
          </section>

          <section aria-labelledby="account-sessions" className="app-panel space-y-3">
            <h2 id="account-sessions" ref={sessionsHeading} tabIndex={-1} className="text-lg font-semibold">Sessions</h2>
            <SettingsFeedback feedback={feedback} section="sessions" />
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={pending !== null} onClick={() => setConfirmSessions(true)} className="action-link action-link-secondary">Sign out other devices</button>
              <button type="button" disabled={pending !== null} onClick={() => void run('sign-out', 'sessions', async () => {
                await apiFetch('/api/v1/auth/logout', { method: 'POST' });
                await refreshAuth();
                navigate('/login', { replace: true });
              })} className="action-link action-link-secondary">Sign out</button>
            </div>
          </section>
        </div>
      </div>

      {user.memberships.length > 0 && (
        <section aria-labelledby="account-workspaces" className="app-panel space-y-2">
          <h2 id="account-workspaces" className="text-lg font-semibold">Workspace access</h2>
          <ul className="divide-y divide-portal-border">
            {user.memberships.map((membership) => (
              <li key={membership.client_id} className="flex flex-wrap items-center justify-between gap-x-3 py-2 text-sm">
                <Link className="inline-flex min-h-11 items-center break-all font-medium text-sr-indigo-800 underline underline-offset-4" to={`/client/${encodeURIComponent(membership.client_id)}`}>{membership.client_id}</Link>
                <span className="text-tx-secondary">{membershipLabels[membership.role]}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <Modal open={confirmSessions} onClose={() => setConfirmSessions(false)} title="Sign out other devices?"
        subtitle="Other sessions will need to sign in again. This device will stay signed in.">
        <div className="flex flex-wrap gap-2">
          <button type="button" className="action-link action-link-secondary" onClick={() => setConfirmSessions(false)}>Cancel</button>
          <button type="button" className="action-link action-link-primary" onClick={() => {
            setConfirmSessions(false);
            void run('sessions', 'sessions', async () => {
              await apiFetch('/api/v1/auth/sessions/revoke-others', { method: 'POST' });
              setFeedback({ section: 'sessions', message: 'Other sessions signed out.' });
            }).finally(() => sessionsHeading.current?.focus());
          }}>Sign out other devices</button>
        </div>
      </Modal>
    </div>
  );
}

export function AccountPage() {
  const { authMe, loading, error } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const loginPath = `/login?next=${encodeURIComponent(location.pathname + location.search)}`;
  const user = authMe?.user;

  useEffect(() => {
    if (!loading && authMe?.auth_mode === 'enforced' && !user) navigate(loginPath, { replace: true });
  }, [authMe?.auth_mode, loading, loginPath, navigate, user]);

  return (
    <PortalShell title="Account Settings">
      {user ? <AccountSettings key={user.id} user={user} /> : loading ? (
        <p role="status" className="app-panel text-sm">Loading account settings…</p>
      ) : (
        <div className="app-panel max-w-md space-y-3">
          <p className="text-sm text-tx-secondary">{error ? 'We couldn’t confirm your session. Sign in to open account settings.' : 'Sign in to manage your profile and security.'}</p>
          <Link to={loginPath} className="action-link action-link-primary">Sign in</Link>
        </div>
      )}
    </PortalShell>
  );
}
