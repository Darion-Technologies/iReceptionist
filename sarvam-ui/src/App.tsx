import React, { lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter, Link, Route, Routes, useNavigate } from 'react-router-dom';
import { GlowButton } from './components/SarvamPrimitives';
import { ErrorBoundary } from './components/ui/ErrorBoundary';
import { SkeletonBlock } from './components/ui/StateViews';
import { AuthProvider, useAuth } from './context/AuthContext';

const LandingPage = lazy(() =>
  import('./pages/LandingPage').then((m) => ({ default: m.LandingPage }))
);
const ClientPortalPage = lazy(() =>
  import('./pages/ClientPortalPage').then((m) => ({ default: m.ClientPortalPage }))
);
const AdminPortalPage = lazy(() =>
  import('./pages/AdminPortalPage').then((m) => ({ default: m.AdminPortalPage }))
);
const PublicBookingPage = lazy(() =>
  import('./pages/PublicBookingPage').then((m) => ({ default: m.PublicBookingPage }))
);
const VisitManagePage = lazy(() =>
  import('./pages/VisitManagePage').then((m) => ({ default: m.VisitManagePage }))
);
const VoiceDemoPage = lazy(() =>
  import('./pages/VoiceDemoPage').then((m) => ({ default: m.VoiceDemoPage }))
);
const OnboardingWizardPage = lazy(() =>
  import('./pages/OnboardingWizardPage').then((m) => ({ default: m.OnboardingWizardPage }))
);
const AgentBuilderPage = lazy(() =>
  import('./pages/AgentBuilderPage').then((m) => ({ default: m.AgentBuilderPage }))
);
const AccountPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.AccountPage }))
);
const ForgotPasswordPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.ForgotPasswordPage }))
);
const InviteAcceptPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.InviteAcceptPage }))
);
const LoginPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.LoginPage }))
);
const ResetPasswordPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.ResetPasswordPage }))
);
const SignupPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.SignupPage }))
);
const VerifyMobilePage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.VerifyMobilePage }))
);
const VerifyEmailPage = lazy(() =>
  import('./pages/AuthPages').then((m) => ({ default: m.VerifyEmailPage }))
);
const PricingPage = lazy(() =>
  import('./pages/CompliancePages').then((m) => ({ default: m.PricingPage }))
);
const ContactPage = lazy(() =>
  import('./pages/CompliancePages').then((m) => ({ default: m.ContactPage }))
);
const TermsPage = lazy(() =>
  import('./pages/CompliancePages').then((m) => ({ default: m.TermsPage }))
);
const RefundPolicyPage = lazy(() =>
  import('./pages/CompliancePages').then((m) => ({ default: m.RefundPolicyPage }))
);
const PrivacyPolicyPage = lazy(() =>
  import('./pages/CompliancePages').then((m) => ({ default: m.PrivacyPolicyPage }))
);

function RouteLoadingSkeleton() {
  return (
    <div className="min-h-screen bg-portal-bg flex items-center justify-center p-6">
      <div className="w-full max-w-md rounded-2xl border border-portal-border bg-white p-6 space-y-4">
        <div className="flex items-center justify-between">
          <span className="font-matter-semi-mono text-[10px] uppercase tracking-wider text-sr-indigo-800">
            Loading workspace
          </span>
        </div>
        <SkeletonBlock lines={4} />
      </div>
    </div>
  );
}

function ClientEntryRedirect() {
  const navigate = useNavigate();
  const { authMe, loading, error } = useAuth();

  useEffect(() => {
    if (loading) return;
    if (error || !authMe || !authMe.authenticated || !authMe.user) {
      navigate('/login?next=%2Fclient', { replace: true });
      return;
    }
    if (authMe.user.global_role !== 'superadmin' && !authMe.user.phone_verified) {
      navigate('/verify-mobile?next=%2Fclient', { replace: true });
      return;
    }
    if (authMe.user.default_client_id) {
      navigate(`/client/${authMe.user.default_client_id}`, { replace: true });
      return;
    }
    if (authMe.user.global_role === 'superadmin') {
      navigate('/admin', { replace: true });
      return;
    }
    navigate('/onboarding', { replace: true });
  }, [authMe, loading, error, navigate]);

  return <RouteLoadingSkeleton />;
}

function BookWorkspaceNotice() {
  return (
    <div className="min-h-screen bg-white flex flex-col items-center justify-center px-6 text-center gap-4">
      <p className="font-matter-semi-mono text-xs uppercase tracking-widest text-sr-indigo-800">
        Workspace Booking Link Required
      </p>
      <h1 className="font-season-mix text-3xl text-tx">Sign in to open your booking page</h1>
      <p className="font-matter text-sm text-tx-secondary max-w-md">
        Public booking links are scoped per workspace (for example{' '}
        <code className="font-mono">/book/&lt;workspace-id&gt;</code>). Sign in or create a new
        account to launch yours.
      </p>
      <div className="flex gap-3 pt-2">
        <Link to="/login">
          <GlowButton variant="secondary">Sign in</GlowButton>
        </Link>
        <Link to="/signup">
          <GlowButton variant="primary">Create account</GlowButton>
        </Link>
      </div>
    </div>
  );
}

export function VisitLookupNotice() {
  const navigate = useNavigate();
  const [bookingRef, setBookingRef] = useState('');

  const handleLookup = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = bookingRef.trim();
    if (!cleaned) return;
    navigate(`/visit/${encodeURIComponent(cleaned)}`);
  };

  return (
    <div className="min-h-screen bg-portal-bg flex flex-col items-center justify-center px-6 py-10 text-center">
      <div className="w-full max-w-md rounded-2xl border border-portal-border bg-white p-6 md:p-8 space-y-4 shadow-xs">
        <p className="font-matter-semi-mono text-[11px] uppercase tracking-widest text-sr-indigo-800">
          Visit Itinerary Lookup
        </p>
        <h1 className="font-season-mix text-3xl text-tx">Manage your scheduled visit</h1>
        <p className="font-matter text-xs text-tx-secondary leading-relaxed">
          Enter your booking reference ID from your WhatsApp or SMS confirmation, or open the full
          link sent to your mobile.
        </p>
        <form onSubmit={handleLookup} className="space-y-3 text-left text-xs">
          <div>
            <label htmlFor="visit-ref-input" className="block font-medium text-tx mb-1">
              Booking Reference ID
            </label>
            <input
              id="visit-ref-input"
              type="text"
              required
              value={bookingRef}
              onChange={(e) => setBookingRef(e.target.value)}
              placeholder="e.g. bk-1234abcd"
              className="w-full h-10 px-3 rounded-lg border border-portal-border-strong font-mono text-xs"
            />
          </div>
          <button
            type="submit"
            className="w-full h-10 rounded-xl bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-semibold cursor-pointer transition-colors"
          >
            Open Visit Itinerary
          </button>
        </form>
        <div className="pt-2 border-t border-portal-subtle flex items-center justify-between text-xs">
          <Link to="/" className="text-tx-secondary hover:text-tx hover:underline">
            ← Back to Home
          </Link>
          <Link to="/book" className="text-sr-indigo-800 font-medium hover:underline">
            Book a new visit →
          </Link>
        </div>
      </div>
    </div>
  );
}

function NotFoundPage() {
  return (
    <div className="min-h-screen bg-white flex flex-col items-center justify-center px-6 text-center gap-5">
      <p className="font-matter-semi-mono text-xs uppercase tracking-widest text-sr-indigo-800">
        404 Not Found
      </p>
      <h1 className="font-season-mix text-4xl text-tx">Page not found</h1>
      <p className="font-matter text-base text-tx-secondary max-w-md">
        The route you requested does not match an active tenant portal or workspace.
      </p>
      <Link to="/">
        <GlowButton variant="primary">Back to Home</GlowButton>
      </Link>
    </div>
  );
}

export function AppRoutes() {
  return (
    <ErrorBoundary title="Unable to render this page">
      <Suspense fallback={<RouteLoadingSkeleton />}>
        <Routes>
          <Route path="/" element={<LandingPage />} />
          <Route path="/pricing" element={<PricingPage />} />
          <Route path="/contact" element={<ContactPage />} />
          <Route path="/terms" element={<TermsPage />} />
          <Route path="/refunds" element={<RefundPolicyPage />} />
          <Route path="/privacy" element={<PrivacyPolicyPage />} />
          <Route path="/demo" element={<VoiceDemoPage />} />
          <Route path="/demo/:clientId" element={<VoiceDemoPage />} />
          <Route path="/book" element={<BookWorkspaceNotice />} />
          <Route path="/book/:clientId" element={<PublicBookingPage />} />
          <Route path="/visit" element={<VisitLookupNotice />} />
          <Route path="/visit/:bookingId" element={<VisitManagePage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/signup" element={<SignupPage />} />
          <Route path="/verify-mobile" element={<VerifyMobilePage />} />
          <Route path="/verify-email" element={<VerifyEmailPage />} />
          <Route path="/forgot-password" element={<ForgotPasswordPage />} />
          <Route path="/reset-password" element={<ResetPasswordPage />} />
          <Route path="/invite/:token" element={<InviteAcceptPage />} />
          <Route path="/onboarding" element={<OnboardingWizardPage />} />
          <Route path="/agent-builder" element={<AgentBuilderPage />} />
          <Route path="/agent-builder/:clientId" element={<AgentBuilderPage />} />
          <Route path="/account" element={<AccountPage />} />
          <Route path="/client" element={<ClientEntryRedirect />} />
          <Route path="/client/:clientId" element={<ClientPortalPage />} />
          <Route path="/admin" element={<AdminPortalPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <AppRoutes />
      </AuthProvider>
    </BrowserRouter>
  );
}
