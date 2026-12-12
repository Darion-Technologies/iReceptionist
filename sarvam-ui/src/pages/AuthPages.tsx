import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { apiFetch, VerticalType } from '../lib/api';
import { sanitizeNextPath } from '../lib/navigation';
import { AuthFormLayout, AuthPasswordField } from './AuthFormLayout';

function GoogleGIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z" />
      <path fill="#34A853" d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z" />
      <path fill="#FBBC05" d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z" />
      <path fill="#EA4335" d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z" />
    </svg>
  );
}

export function LoginPage() {
  const navigate = useNavigate();
  const { authMe, refreshAuth } = useAuth();
  const [searchParams] = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get('next'), '');
  const urlError = searchParams.get('auth_error');

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(urlError);
  const [submitting, setSubmitting] = useState(false);
  const [googleSubmitting, setGoogleSubmitting] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<{ redirect_to: string }>('/api/v1/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      await refreshAuth();
      navigate(nextPath || sanitizeNextPath(res.redirect_to, '/client'));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to sign in.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleGoogleLogin = async () => {
    setErrorMsg(null);
    setGoogleSubmitting(true);
    try {
      const target = nextPath || '/client';
      const res = await apiFetch<{ auth_url: string | null; detail?: string }>(
        `/api/v1/auth/google/start?mode=json&next_path=${encodeURIComponent(target)}`
      );
      if (res.auth_url) {
        window.location.href = res.auth_url;
        return;
      }
      setErrorMsg(res.detail || 'Google Sign-In is not configured on this server yet.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not initiate Google sign-in.');
    }
    setGoogleSubmitting(false);
  };

  return (
    <AuthFormLayout title="Sign in" subtitle="Access your iReceptionist workspace.">
      <div className="auth-form-card space-y-5 text-sm">
        {errorMsg && <ErrorBanner message={errorMsg} />}
        <form onSubmit={handleLogin} className="space-y-4">
          <div>
            <label htmlFor="login-email" className="mb-1 block font-medium">Work email</label>
            <input
              id="login-email"
              autoComplete="username"
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="app-field"
            />
          </div>
          <div>
            <div className="mb-1 flex flex-wrap items-center justify-between gap-x-3">
              <label htmlFor="login-password" className="font-medium">Password</label>
              <Link to="/forgot-password" className="text-sr-indigo-700 hover:underline">Forgot password?</Link>
            </div>
            <AuthPasswordField
              id="login-password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
          </div>
          <button type="submit" disabled={submitting || googleSubmitting} className="action-link action-link-primary w-full">
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>

        {authMe?.oauth_configured && (
          <>
            <p className="auth-divider">or</p>
            <button
              type="button"
              onClick={handleGoogleLogin}
              disabled={submitting || googleSubmitting}
              className="action-link action-link-secondary w-full gap-2.5"
            >
              <GoogleGIcon />
              {googleSubmitting ? 'Connecting to Google…' : 'Continue with Google'}
            </button>
          </>
        )}
      </div>
    </AuthFormLayout>
  );
}

export function SignupPage() {
  const navigate = useNavigate();
  const { refreshAuth } = useAuth();
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [phone, setPhone] = useState('+91');
  const [password, setPassword] = useState('');
  const [agencyName, setAgencyName] = useState('');
  const [vertical, setVertical] = useState<VerticalType>('real_estate');
  const [city, setCity] = useState('Hyderabad');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [phoneError, setPhoneError] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    const digits = phone.replace(/\D+/g, '');
    if (digits.length < 10 || digits.length > 15) {
      setPhoneError(true);
      e.currentTarget.querySelector<HTMLInputElement>('#signup-phone')?.focus();
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiFetch<{
        redirect_to: string;
        dev_otp_preview?: string;
        otp_sent?: boolean;
        otp_error?: string;
        client_id?: string;
      }>('/api/v1/auth/signup', {
        method: 'POST',
        body: JSON.stringify({
          full_name: fullName,
          email,
          phone,
          password,
          agency_name: agencyName,
          vertical,
          city,
        }),
      });
      await refreshAuth();
      navigate(sanitizeNextPath(res.redirect_to, '/verify-mobile'), {
        state: {
          devOtpPreview: res.dev_otp_preview || '',
          otpError:
            res.otp_sent === false
              ? res.otp_error || 'Unable to send OTP automatically. Click "Send OTP" to retry.'
              : '',
        },
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Signup failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthFormLayout
      mode="signup"
      title="Create your business account"
      subtitle="Enter your details to set up your AI receptionist."
    >
      <div className="auth-form-card space-y-5 text-sm">
        {errorMsg && <ErrorBanner message={errorMsg} />}
        <form onSubmit={handleSubmit} className="space-y-5">
          <fieldset className="min-w-0">
            <legend className="mb-3 text-base font-semibold">Your details</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="signup-name" className="mb-1 block font-medium">Full name</label>
                <input id="signup-name" autoComplete="name" required value={fullName}
                  onChange={(event) => setFullName(event.target.value)} className="app-field" />
              </div>
              <div>
                <label htmlFor="signup-phone" className="mb-1 block font-medium">Mobile number</label>
                <input id="signup-phone" type="tel" autoComplete="tel" required minLength={10}
                  aria-invalid={phoneError ? true : undefined}
                  aria-describedby={phoneError ? 'signup-phone-error' : undefined}
                  value={phone} onChange={(event) => {
                    setPhone(event.target.value);
                    setPhoneError(false);
                  }} className="app-field" />
                {phoneError && (
                  <p id="signup-phone-error" role="alert" className="mt-1 text-xs text-red-700">
                    Enter a mobile number with 10 to 15 digits, including the country code.
                  </p>
                )}
              </div>
              <div>
                <label htmlFor="signup-email" className="mb-1 block font-medium">Work email</label>
                <input id="signup-email" type="email" autoComplete="email" required value={email}
                  onChange={(event) => setEmail(event.target.value)} className="app-field" />
              </div>
              <div>
                <label htmlFor="signup-password" className="mb-1 block font-medium">Password</label>
                <AuthPasswordField id="signup-password" required minLength={8} autoComplete="new-password"
                  aria-describedby="signup-password-hint" value={password}
                  onChange={(event) => setPassword(event.target.value)} />
                <p id="signup-password-hint" className="mt-1 text-xs text-tx-secondary">Use at least 8 characters.</p>
              </div>
            </div>
          </fieldset>

          <fieldset className="min-w-0 border-t border-st pt-1">
            <legend className="mb-3 pr-3 text-base font-semibold">Business details</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <label htmlFor="signup-agency" className="mb-1 block font-medium">Business or clinic name</label>
                <input id="signup-agency" autoComplete="organization" required value={agencyName}
                  onChange={(event) => setAgencyName(event.target.value)} className="app-field" />
              </div>
              <div>
                <label htmlFor="signup-vertical" className="mb-1 block font-medium">Industry</label>
                <select id="signup-vertical" value={vertical}
                  onChange={(event) => setVertical(event.target.value as VerticalType)} className="app-field">
                  <option value="real_estate">Real Estate &amp; Plots</option>
                  <option value="clinic">Clinics &amp; Care Centers</option>
                  <option value="service_firm">Service Firm &amp; Advisory</option>
                </select>
              </div>
              <div>
                <label htmlFor="signup-city" className="mb-1 block font-medium">Primary city</label>
                <input id="signup-city" autoComplete="address-level2" required value={city}
                  onChange={(event) => setCity(event.target.value)} className="app-field" />
              </div>
            </div>
          </fieldset>

          <div className="space-y-2">
            <button type="submit" disabled={submitting} className="action-link action-link-primary w-full">
              {submitting ? 'Creating account…' : 'Create account'}
            </button>
            <p className="text-center text-xs text-tx-secondary">Next, verify your mobile number.</p>
          </div>
        </form>
      </div>
    </AuthFormLayout>
  );
}

export function InviteAcceptPage() {
  const { token = '' } = useParams();
  const navigate = useNavigate();
  const { refreshAuth } = useAuth();
  const [inviteInfo, setInviteInfo] = useState<{
    agency_name: string;
    email: string;
    role: string;
  } | null>(null);
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('+91');
  const [password, setPassword] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    apiFetch<{ agency_name: string; email: string; role: string }>(
      `/api/v1/auth/invites/${encodeURIComponent(token)}`
    )
      .then(setInviteInfo)
      .catch((err) =>
        setErrorMsg(err instanceof Error ? err.message : 'Invite link is invalid or expired.')
      );
  }, [token]);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    const digits = phone.replace(/\D+/g, '');
    if (digits.length < 10 || digits.length > 15) {
      setErrorMsg('A valid 10 to 15 digit mobile number is required.');
      return;
    }
    setSubmitting(true);
    try {
      const res = await apiFetch<{
        redirect_to: string;
        dev_otp_preview?: string;
        otp_sent?: boolean;
        otp_error?: string;
      }>(
        `/api/v1/auth/invites/${encodeURIComponent(token)}/accept`,
        {
          method: 'POST',
          body: JSON.stringify({ full_name: fullName, phone, password }),
        }
      );
      await refreshAuth();
      navigate(sanitizeNextPath(res.redirect_to, '/client'), {
        state: {
          devOtpPreview: res.dev_otp_preview || '',
          otpError:
            res.otp_sent === false
              ? res.otp_error || 'Unable to send OTP automatically. Click "Send OTP" to retry.'
              : '',
        },
      });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Could not accept invite.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PortalShell
      audience="public"
      width="form"
      title={inviteInfo ? `Join ${inviteInfo.agency_name}` : 'Accept Workspace Invite'}
      subtitle={inviteInfo ? `Invited as ${inviteInfo.role.replace(/_/g, ' ')} (${inviteInfo.email})` : ''}
    >
      <div className="app-panel space-y-4 text-sm">
        {errorMsg && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-red-700">
            {errorMsg}
          </div>
        )}
        {inviteInfo && (
          <form onSubmit={handleAccept} className="space-y-3.5">
            <div>
              <label htmlFor="invite-name" className="block font-medium text-tx mb-1">Full Name</label>
              <input
                id="invite-name"
                autoComplete="name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="app-field"
              />
            </div>
            <div>
              <label htmlFor="invite-phone" className="block font-medium text-tx mb-1">
                Mobile Number <span className="text-red-600">*</span>
              </label>
              <input
                id="invite-phone"
                autoComplete="tel"
                type="tel"
                required
                minLength={10}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919848011223"
                className="app-field"
              />
            </div>
            <div>
              <label htmlFor="invite-password" className="block font-medium text-tx mb-1">Set Password (min 8 chars)</label>
              <input
                id="invite-password"
                autoComplete="new-password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="app-field"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="action-link action-link-primary w-full"
            >
              {submitting ? 'Accepting…' : 'Accept & Open Portal'}
            </button>
          </form>
        )}
      </div>
    </PortalShell>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState('');
  const [sentMsg, setSentMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<{ message: string }>('/api/v1/auth/forgot-password', {
        method: 'POST',
        body: JSON.stringify({ email }),
      });
      setSentMsg(res.message);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to send password reset instructions.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthFormLayout
      mode="recovery"
      title={sentMsg ? 'Check your email' : 'Forgot your password?'}
      subtitle={sentMsg ? undefined : 'Enter your work email to request a single-use reset link.'}
    >
      <div className="auth-form-card space-y-5 text-sm">
        {sentMsg ? (
          <>
            <p role="status">{sentMsg}</p>
            <button type="button" className="action-link action-link-secondary w-full" onClick={() => setSentMsg(null)}>
              Request another link
            </button>
          </>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMsg && <ErrorBanner message={errorMsg} />}
            <div>
              <label htmlFor="recovery-email" className="mb-1 block font-medium">Work email</label>
              <input
                id="recovery-email"
                autoComplete="email"
                type="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="app-field"
              />
            </div>
            <button type="submit" disabled={submitting} className="action-link action-link-primary w-full">
              {submitting ? 'Sending link…' : 'Send reset link'}
            </button>
          </form>
        )}
      </div>
    </AuthFormLayout>
  );
}

export function ResetPasswordPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const token = searchParams.get('token') || '';
  const [newPassword, setNewPassword] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    try {
      await apiFetch('/api/v1/auth/reset-password', {
        method: 'POST',
        body: JSON.stringify({ token, new_password: newPassword }),
      });
      navigate('/login', { replace: true });
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to reset password.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthFormLayout
      mode="recovery"
      title={token ? 'Choose a new password' : 'Reset link missing'}
      subtitle={token ? 'Changing your password signs you out on other devices.' : 'Open the link in your email or request a new one.'}
    >
      <div className="auth-form-card space-y-4 text-sm">
        {errorMsg && <ErrorBanner message={errorMsg} />}
        {token && (
          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="reset-password" className="mb-1 block font-medium">New password</label>
              <AuthPasswordField
                id="reset-password"
                autoComplete="new-password"
                required
                minLength={8}
                aria-describedby="reset-password-hint"
                value={newPassword}
                onChange={(event) => setNewPassword(event.target.value)}
              />
              <p id="reset-password-hint" className="mt-1 text-xs text-tx-secondary">Use at least 8 characters.</p>
            </div>
            <button type="submit" disabled={submitting} className="action-link action-link-primary w-full">
              {submitting ? 'Updating password…' : 'Update password'}
            </button>
          </form>
        )}
        {(!token || errorMsg) && (
          <Link to="/forgot-password" className="action-link action-link-secondary w-full">
            Request a new reset link
          </Link>
        )}
      </div>
    </AuthFormLayout>
  );
}

export function VerifyMobilePage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { authMe, loading: authLoading, error: authError, refreshAuth } = useAuth();
  const [searchParams] = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get('next'), '');
  const initialPreview =
    ((location.state as { devOtpPreview?: string } | null)?.devOtpPreview ?? '').trim();
  const initialOtpError =
    ((location.state as { otpError?: string } | null)?.otpError ?? '').trim();

  const [phone, setPhone] = useState('');
  const [otp, setOtp] = useState('');
  const [devPreview, setDevPreview] = useState(initialPreview);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(initialOtpError || null);
  const [sending, setSending] = useState(false);
  const [verifying, setVerifying] = useState(false);

  useEffect(() => {
    if (authLoading) return;
    if (authError || !authMe) {
      navigate('/login');
      return;
    }
    if (!authMe.authenticated || !authMe.user) {
      navigate(`/login?next=${encodeURIComponent(`${location.pathname}${location.search}`)}`);
      return;
    }
    setPhone(authMe.user.phone || '+91');
    if (authMe.user.phone_verified || authMe.user.global_role === 'superadmin') {
      navigate(
        nextPath ||
          (authMe.user.global_role === 'superadmin'
            ? '/admin'
            : authMe.user.default_client_id
            ? `/client/${authMe.user.default_client_id}`
            : '/onboarding')
      );
    }
  }, [authLoading, authError, authMe, location.pathname, location.search, navigate, nextPath]);

  const handleSendOtp = async () => {
    const digits = phone.replace(/\D+/g, '');
    if (digits.length < 10 || digits.length > 15) {
      setErrorMsg('Enter a valid 10 to 15 digit mobile number first.');
      return;
    }
    setSending(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const res = await apiFetch<{
        sent: boolean;
        phone: string;
        provider?: string;
        error?: string;
        dev_otp_preview?: string;
      }>(
        '/api/v1/auth/mobile/send-otp',
        { method: 'POST', body: JSON.stringify({ phone }) }
      );
      setPhone(res.phone);
      if (res.dev_otp_preview) {
        setDevPreview(res.dev_otp_preview);
      }
      if (!res.sent) {
        setErrorMsg(
          res.error ||
            `Failed to send OTP via ${res.provider || 'configured messaging provider'}.`
        );
        return;
      }
      setNotice(`Verification code dispatched to ${res.phone}.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to send OTP.');
    } finally {
      setSending(false);
    }
  };

  const handleVerifyOtp = async (e: React.FormEvent) => {
    e.preventDefault();
    setVerifying(true);
    setErrorMsg(null);
    try {
      const res = await apiFetch<{ verified: boolean; redirect_to: string }>(
        '/api/v1/auth/mobile/verify-otp',
        { method: 'POST', body: JSON.stringify({ otp }) }
      );
      await refreshAuth();
      navigate(nextPath || sanitizeNextPath(res.redirect_to, '/client'));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Invalid verification code.');
    } finally {
      setVerifying(false);
    }
  };

  return (
    <PortalShell
      audience="public"
      width="form"
      title="Verify your mobile number"
      subtitle="Enter the code sent to your mobile number to continue."
    >
      <div className="app-panel space-y-5 text-sm ">
        {errorMsg && (
          <div role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-red-700">
            {errorMsg}
          </div>
        )}
        {notice && (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-emerald-800">
            {notice}
          </div>
        )}
        {devPreview && (
          <div className="rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-amber-900">
            Dry-run SMS mode active (local testing): OTP code is <strong className="font-mono">{devPreview}</strong>
          </div>
        )}

        <div className="space-y-2">
          <label htmlFor="verify-phone" className="block font-medium text-tx">
            Registered Mobile Number
          </label>
          <div className="flex gap-2">
            <input
              id="verify-phone"
              type="tel"
              required
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+919848011223"
              className="flex-1 h-9 px-3 rounded-lg border border-[#dcdfe9]"
            />
            <button
              type="button"
              disabled={sending}
              onClick={handleSendOtp}
              className="h-9 px-3 rounded-lg border border-[#dcdfe9] bg-[#f7f8fc] hover:bg-[#eef0f6] font-medium text-tx cursor-pointer shrink-0"
            >
              {sending ? 'Sending…' : 'Send OTP'}
            </button>
          </div>
        </div>

        <form onSubmit={handleVerifyOtp} className="space-y-4">
          <div>
            <label htmlFor="verify-otp" className="block font-medium text-tx mb-1">
              6-Digit Verification Code
            </label>
            <input
              id="verify-otp"
              type="text"
              inputMode="numeric"
              required
              minLength={6}
              maxLength={8}
              value={otp}
              onChange={(e) => setOtp(e.target.value)}
              placeholder="Enter 6-digit OTP"
              className="app-field font-mono tracking-widest text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={verifying}
            className="action-link action-link-primary w-full"
          >
            {verifying ? 'Verifying…' : 'Verify Mobile & Continue'}
          </button>
        </form>
      </div>
    </PortalShell>
  );
}

export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const token = (searchParams.get('token') || '').trim();
  const [status, setStatus] = useState<'verifying' | 'verified' | 'error'>(
    token ? 'verifying' : 'error'
  );
  const [message, setMessage] = useState(
    token ? 'Verifying your email address…' : 'Missing or invalid email verification token.'
  );

  useEffect(() => {
    if (!token) return;
    apiFetch<{ verified: boolean }>('/api/v1/auth/verify-email', {
      method: 'POST',
      body: JSON.stringify({ token }),
    })
      .then(() => {
        setStatus('verified');
        setMessage('Your work email address has been verified.');
      })
      .catch((err) => {
        setStatus('error');
        setMessage(err instanceof Error ? err.message : 'Verification link is invalid or expired.');
      });
  }, [token]);

  return (
    <PortalShell
      audience="public"
      width="form"
      title="Verify your work email"
      subtitle="Confirming your email secures account recovery and GST billing receipts."
    >
      <div className="app-panel space-y-4 text-sm ">
        <div
          className={`rounded-lg border px-3.5 py-3 ${
            status === 'verified'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : status === 'error'
              ? 'border-red-200 bg-red-50 text-red-700'
              : 'border-[#e4e6ef] bg-[#fafbfe] text-tx-secondary'
          }`}
        >
          {message}
        </div>
        <div className="flex items-center justify-end gap-3 pt-1">
          <Link
            to="/client"
            className="h-9 px-4 inline-flex items-center justify-center rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-semibold"
          >
            Continue to Portal
          </Link>
        </div>
      </div>
    </PortalShell>
  );
}
