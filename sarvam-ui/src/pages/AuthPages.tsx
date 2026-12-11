import React, { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { ErrorBanner } from '../components/ui/StateViews';
import { useAuth } from '../context/AuthContext';
import { apiFetch, VerticalType } from '../lib/api';
import { sanitizeNextPath } from '../lib/navigation';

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
  const { refreshAuth } = useAuth();
  const [searchParams] = useSearchParams();
  const nextPath = sanitizeNextPath(searchParams.get('next'), '');
  const urlError = searchParams.get('auth_error');

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(urlError);
  const [submitting, setSubmitting] = useState(false);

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
  };

  return (
    <PortalShell
      badge="Workspace Sign In"
      title="Sign in to iReceptionist"
      subtitle="Access your Client Portal, live call summaries, and Google Calendar sync."
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-5 shadow-xs">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
            {errorMsg}
          </div>
        )}

        <button
          type="button"
          onClick={handleGoogleLogin}
          className="w-full h-10 rounded-xl border border-[#dcdfe9] bg-white hover:bg-[#f7f8fc] flex items-center justify-center gap-2.5 text-xs font-semibold text-tx cursor-pointer transition-colors"
        >
          <GoogleGIcon />
          <span>Continue with Google</span>
        </button>

        <div className="flex items-center gap-3 text-[11px] text-tx-tertiary">
          <div className="flex-1 h-px bg-[#eef0f6]" />
          <span>or sign in with work email</span>
          <div className="flex-1 h-px bg-[#eef0f6]" />
        </div>

        <form onSubmit={handleLogin} className="space-y-4 text-xs">
          <div>
            <label htmlFor="login-email" className="block font-medium text-tx mb-1">
              Work Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="founder@signatureestates.in"
              className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9] text-xs"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label htmlFor="login-password" className="block font-medium text-tx">
                Password
              </label>
              <Link to="/forgot-password" className="text-[11px] text-sr-indigo-700 hover:underline">
                Forgot password?
              </Link>
            </div>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9] text-xs"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-semibold cursor-pointer transition-colors"
          >
            {submitting ? 'Signing in…' : 'Sign In'}
          </button>
        </form>

        <p className="text-center text-xs text-tx-secondary pt-2 border-t border-[#eef0f6]">
          Setting up a new office or clinic?{' '}
          <Link to="/signup" className="font-semibold text-sr-indigo-700 hover:underline">
            Create Business Account
          </Link>
        </p>
      </div>
    </PortalShell>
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

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const digits = phone.replace(/\D+/g, '');
    if (digits.length < 10 || digits.length > 15) {
      setErrorMsg('Please enter a valid 10 to 15 digit mobile number (e.g. +919848011223).');
      return;
    }
    setSubmitting(true);
    setErrorMsg(null);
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
    <PortalShell
      badge="New Workspace · Step 1 of 3"
      title="Create your business account"
      subtitle="Verify your mobile number and configure your AI receptionist from scratch."
    >
      <div className="max-w-lg mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-5 shadow-xs">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
            {errorMsg}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4 text-xs">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="signup-name" className="block font-medium text-tx mb-1">
                Your Full Name
              </label>
              <input
                id="signup-name"
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Ananya Rao"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label htmlFor="signup-phone" className="block font-medium text-tx mb-1">
                Mobile Number <span className="text-red-600">*</span> (OTP Required)
              </label>
              <input
                id="signup-phone"
                type="tel"
                required
                minLength={10}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919848011223"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="signup-agency" className="block font-medium text-tx mb-1">
                Business / Clinic Name
              </label>
              <input
                id="signup-agency"
                type="text"
                required
                value={agencyName}
                onChange={(e) => setAgencyName(e.target.value)}
                placeholder="CarePlus Dental Studio"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label htmlFor="signup-vertical" className="block font-medium text-tx mb-1">
                Industry
              </label>
              <select
                id="signup-vertical"
                value={vertical}
                onChange={(e) => setVertical(e.target.value as VerticalType)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] bg-white text-xs"
              >
                <option value="real_estate">Real Estate &amp; Plots</option>
                <option value="clinic">Clinics &amp; Care Centers</option>
                <option value="service_firm">Service Firm &amp; Advisory</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="signup-city" className="block font-medium text-tx mb-1">
                Primary City
              </label>
              <input
                id="signup-city"
                type="text"
                required
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
            <div>
              <label htmlFor="signup-email" className="block font-medium text-tx mb-1">
                Work Email
              </label>
              <input
                id="signup-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.in"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
              />
            </div>
          </div>

          <div>
            <label htmlFor="signup-password" className="block font-medium text-tx mb-1">
              Password (minimum 8 characters)
            </label>
            <input
              id="signup-password"
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9] text-xs"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-semibold cursor-pointer transition-colors"
          >
            {submitting ? 'Creating workspace…' : 'Create Account & Start Setup →'}
          </button>
        </form>

        <p className="text-center text-xs text-tx-secondary pt-2 border-t border-[#eef0f6]">
          Already have an account?{' '}
          <Link to="/login" className="font-semibold text-sr-indigo-700 hover:underline">
            Sign in here
          </Link>
        </p>
      </div>
    </PortalShell>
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
      badge="Team Invitation"
      title={inviteInfo ? `Join ${inviteInfo.agency_name}` : 'Accept Workspace Invite'}
      subtitle={inviteInfo ? `Invited as ${inviteInfo.role.replace(/_/g, ' ')} (${inviteInfo.email})` : ''}
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-xs">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-red-700">
            {errorMsg}
          </div>
        )}
        {inviteInfo && (
          <form onSubmit={handleAccept} className="space-y-3.5">
            <div>
              <label className="block font-medium text-tx mb-1">Full Name</label>
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
              />
            </div>
            <div>
              <label className="block font-medium text-tx mb-1">
                Mobile Number <span className="text-red-600">*</span>
              </label>
              <input
                type="tel"
                required
                minLength={10}
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+919848011223"
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
              />
            </div>
            <div>
              <label className="block font-medium text-tx mb-1">Set Password (min 8 chars)</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
            >
              {submitting ? 'Accepting…' : 'Accept & Open Portal'}
            </button>
          </form>
        )}
      </div>
    </PortalShell>
  );
}

export function AccountPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const { authMe: me, loading: authLoading, refreshAuth } = useAuth();
  const [fullName, setFullName] = useState('');
  const [phone, setPhone] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);

  useEffect(() => {
    if (authLoading || !me) return;
    if (me.user) {
      setFullName(me.user.full_name);
      setPhone(me.user.phone);
    } else if (me.auth_mode === 'enforced') {
      navigate(`/login?next=${encodeURIComponent(`${location.pathname}${location.search}`)}`);
    }
  }, [authLoading, me, location.pathname, location.search, navigate]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setNotice(null);
    setErrorMsg(null);
    setSaving(true);
    try {
      await apiFetch('/api/v1/auth/account', {
        method: 'PATCH',
        body: JSON.stringify({
          full_name: fullName,
          phone,
          ...(newPassword ? { current_password: currentPassword, new_password: newPassword } : {}),
        }),
      });
      setCurrentPassword('');
      setNewPassword('');
      await refreshAuth();
      setNotice('Account details updated.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to save changes.');
    } finally {
      setSaving(false);
    }
  };

  const handleRevokeOthers = async () => {
    setNotice(null);
    setErrorMsg(null);
    setActionBusy(true);
    try {
      await apiFetch('/api/v1/auth/sessions/revoke-others', { method: 'POST' });
      setNotice('Signed out all other active devices.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to revoke other sessions.');
    } finally {
      setActionBusy(false);
    }
  };

  const handleLogout = async () => {
    setErrorMsg(null);
    setActionBusy(true);
    try {
      await apiFetch('/api/v1/auth/logout', { method: 'POST' });
      await refreshAuth();
      navigate('/login');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to sign out.');
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <PortalShell
      badge="Personal Account & Security"
      title="Account Settings"
      subtitle={me?.user ? `${me.user.email} · Role: ${me.user.global_role}` : 'Sign in to manage personal security settings'}
      rightSlot={
        me?.user ? (
          <Link
            to={me.user.default_client_id ? `/client/${me.user.default_client_id}` : '/admin'}
            className="h-9 px-4 rounded-xl border border-[#dcdfe9] bg-white flex items-center text-xs font-medium text-tx hover:bg-[#f4f5f8]"
          >
            ← Back to Portal
          </Link>
        ) : (
          <Link
            to="/login"
            className="h-9 px-4 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white flex items-center text-xs font-medium"
          >
            Sign In
          </Link>
        )
      }
    >
      {!me?.user ? (
        <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 text-center space-y-3 text-xs">
          <p className="text-tx-secondary">
            You are browsing in open preview mode. Sign in or create a business account to manage team seats and security settings.
          </p>
          <div className="flex justify-center gap-2">
            <Link to="/login" className="px-4 py-2 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium">
              Sign In
            </Link>
            <Link to="/signup" className="px-4 py-2 rounded-lg border border-[#dcdfe9] text-tx font-medium">
              Create Account
            </Link>
          </div>
        </div>
      ) : (
        <div className="max-w-2xl mx-auto space-y-4">
          {errorMsg && <ErrorBanner message={errorMsg} onDismiss={() => setErrorMsg(null)} />}
          {notice && (
            <div className="rounded-xl border border-sr-indigo-200 bg-sr-indigo-50 px-4 py-2.5 text-xs text-sr-indigo-900">
              {notice}
            </div>
          )}
          <form onSubmit={handleSaveProfile} className="rounded-2xl border border-[#e4e6ef] bg-white p-6 space-y-4 text-xs">
            <h2 className="font-matter font-semibold text-sm text-tx">Profile &amp; Password</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block font-medium text-tx mb-1">Full Name</label>
                <input
                  type="text"
                  required
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">Mobile Number</label>
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2 border-t border-[#eef0f6]">
              <div>
                <label className="block font-medium text-tx mb-1">Current Password</label>
                <input
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="Required only if changing password"
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
              <div>
                <label className="block font-medium text-tx mb-1">New Password (Optional)</label>
                <input
                  type="password"
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full h-9 px-3 rounded-lg border border-[#dcdfe9]"
                />
              </div>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 pt-2">
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={actionBusy || saving}
                  onClick={handleRevokeOthers}
                  className="h-9 px-3.5 rounded-lg border border-[#dcdfe9] hover:bg-[#f4f5f8] disabled:opacity-60 text-tx-secondary cursor-pointer"
                >
                  Revoke Other Devices
                </button>
                <button
                  type="button"
                  disabled={actionBusy || saving}
                  onClick={handleLogout}
                  className="h-9 px-3.5 rounded-lg border border-red-200 text-red-700 hover:bg-red-50 disabled:opacity-60 cursor-pointer"
                >
                  Sign Out
                </button>
              </div>
              <button
                type="submit"
                disabled={saving || actionBusy}
                className="h-9 px-4 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
              >
                {saving ? 'Saving…' : 'Save Changes'}
              </button>
            </div>
          </form>
        </div>
      )}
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
    <PortalShell
      badge="Account Recovery"
      title="Reset Your Password"
      subtitle="Enter your work email and we will send a single-use reset link."
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-5 text-xs">
        {sentMsg ? (
          <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-emerald-800 space-y-2">
            <p>{sentMsg}</p>
            <Link to="/login" className="inline-block font-semibold text-sr-indigo-700 hover:underline">
              Back to Sign In →
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMsg && <ErrorBanner message={errorMsg} onDismiss={() => setErrorMsg(null)} />}
            <div>
              <label className="block font-medium text-tx mb-1">Work Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="founder@signatureestates.in"
                className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9]"
              />
            </div>
            <button
              type="submit"
              disabled={submitting}
              className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
            >
              {submitting ? 'Sending link…' : 'Send Reset Instructions'}
            </button>
            <p className="text-center text-tx-secondary">
              Remembered your password?{' '}
              <Link to="/login" className="text-sr-indigo-700 font-semibold hover:underline">
                Sign In
              </Link>
            </p>
          </form>
        )}
      </div>
    </PortalShell>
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
      navigate('/login');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Unable to reset password.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PortalShell
      badge="Set New Password"
      title="Choose a New Password"
      subtitle="All existing sessions on other devices will be signed out after reset."
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-4 text-xs">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-red-700">
            {errorMsg}
          </div>
        )}
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block font-medium text-tx mb-1">New Password (min 8 characters)</label>
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9]"
            />
          </div>
          <button
            type="submit"
            disabled={submitting || !token}
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
          >
            {submitting ? 'Updating password…' : 'Update Password & Sign In'}
          </button>
        </form>
      </div>
    </PortalShell>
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
      badge="Mandatory Mobile Verification"
      title="Verify your mobile number"
      subtitle="A verified mobile number is required to secure notifications, call failover, and workspace access."
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-5 text-xs shadow-xs">
        {errorMsg && (
          <div className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-red-700">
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
              className="w-full h-10 px-3 rounded-lg border border-[#dcdfe9] font-mono tracking-widest text-sm"
            />
          </div>
          <button
            type="submit"
            disabled={verifying}
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-semibold cursor-pointer"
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
      badge="Email Verification"
      title="Verify your work email"
      subtitle="Confirming your email secures account recovery and GST billing receipts."
    >
      <div className="max-w-md mx-auto rounded-2xl border border-[#e4e6ef] bg-white p-6 md:p-8 space-y-4 text-xs shadow-xs">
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
