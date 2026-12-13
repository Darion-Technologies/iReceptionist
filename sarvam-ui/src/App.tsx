import React, { lazy, Suspense, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate, useNavigationType, useParams } from 'react-router-dom';
import { PortalShell } from './components/PortalShell';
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
  import('./pages/AccountSettingsPage').then((m) => ({ default: m.AccountPage }))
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
      <div className="app-panel w-full max-w-md space-y-4" role="status">
        <p className="text-sm font-medium text-tx">Loading page…</p>
        <SkeletonBlock lines={4} />
      </div>
    </div>
  );
}

function HomePage() {
  const { authMe, loading, error } = useAuth();
  if (loading) return <RouteLoadingSkeleton />;
  if (error || !authMe?.authenticated || !authMe.user) return <LandingPage />;
  if (authMe.user.global_role === 'superadmin') return <Navigate to="/admin" replace />;
  return <ClientEntryRedirect />;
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
    <PortalShell
      title="Open a booking page"
      audience="visitor"
      subtitle="To book a visit, use the booking link from the business. To open your own booking page, sign in to your workspace."
      width="form"
    >
      <div className="app-panel flex flex-wrap gap-3">
        <Link to="/login" className="action-link action-link-primary">Sign in</Link>
        <Link to="/signup" className="action-link action-link-secondary">Create account</Link>
      </div>
    </PortalShell>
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
    <PortalShell
      title="Manage your scheduled visit"
      subtitle="Enter the booking reference from your WhatsApp or SMS confirmation."
      width="form"
      audience="visitor"
    >
      <form onSubmit={handleLookup} className="app-panel space-y-4">
        <div>
          <label htmlFor="visit-ref-input" className="mb-1 block text-sm font-medium text-tx">Booking Reference ID</label>
          <input
            id="visit-ref-input"
            type="text"
            autoCapitalize="none"
            spellCheck={false}
            required
            value={bookingRef}
            onChange={(e) => setBookingRef(e.target.value)}
            className="app-field"
          />
        </div>
        <button type="submit" className="action-link action-link-primary w-full">
          Find my visit
        </button>
      </form>
    </PortalShell>
  );
}

function NotFoundPage() {
  return (
    <PortalShell
      title="Page not found"
      subtitle="Check the link you opened or return to the home page."
      width="form"
    >
      <Link to="/" className="action-link action-link-primary">Back to home</Link>
    </PortalShell>
  );
}

function RouteFocus() {
  const { pathname, hash } = useLocation();
  const navigationType = useNavigationType();
  const previousPath = useRef(pathname);

  useLayoutEffect(() => {
    if (previousPath.current === pathname) return;
    previousPath.current = pathname;
    if (hash) return;
    const destination = document.querySelector<HTMLElement>('main h1, [role="main"] h1') ?? document.querySelector('main');
    if (!destination) return;
    if (!destination.hasAttribute('tabindex')) destination.tabIndex = -1;
    destination.focus({ preventScroll: true });
    if (navigationType !== 'POP') window.scrollTo(0, 0);
  }, [pathname, hash, navigationType]);

  return null;
}

function TenantWorkspace() {
  const { clientId } = useParams();
  return <ClientPortalPage key={clientId} />;
}

export function AppRoutes() {
  return (
    <ErrorBoundary title="Unable to render this page">
      <Suspense fallback={<RouteLoadingSkeleton />}>
        <Routes>
          <Route path="/" element={<HomePage />} />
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
          <Route path="/client/:clientId" element={<TenantWorkspace />} />
          <Route path="/admin" element={<AdminPortalPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
        <RouteFocus />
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
