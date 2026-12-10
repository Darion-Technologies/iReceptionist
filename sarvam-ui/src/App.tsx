import { lazy, Suspense, useEffect } from 'react';
import { BrowserRouter, Link, Route, Routes, useNavigate } from 'react-router-dom';
import { apiFetch, AuthMeResponse } from './lib/api';
import { Header } from './components/Header';
import { HeroSection } from './components/HeroSection';
import { PlaygroundSection } from './components/PlaygroundSection';
import { IndusCoworkAccordion } from './components/IndusCoworkAccordion';
import { DeveloperSection } from './components/DeveloperSection';
import {
  IndiaCanSection,
  WhyIReceptionistSection,
  FullStackSection,
} from './components/IndiaCanAndWhySections';
import {
  EnterpriseSection,
  DeployAnywhereSection,
} from './components/EnterpriseAndDeploySection';
import {
  TestimonialSection,
  ResearchSection,
  FinalCtaSection,
} from './components/TestimonialAndResearchSection';
import { Footer, CookieConsent } from './components/FooterAndConsent';
import { GlowButton } from './components/SarvamPrimitives';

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

function LandingPage() {
  return (
    <div id="top" className="min-h-screen bg-white text-tx font-sans antialiased">
      <Header />

      <main className="flex flex-col">
        <HeroSection />

        <div className="flex flex-col gap-20 md:gap-28 pt-12 md:pt-16">
          <PlaygroundSection />
          <IndusCoworkAccordion />
          <DeveloperSection />
          <IndiaCanSection />
          <WhyIReceptionistSection />
          <FullStackSection />
          <EnterpriseSection />
          <DeployAnywhereSection />
          <TestimonialSection />
          <ResearchSection />
          <FinalCtaSection />
        </div>
      </main>

      <Footer />
      <CookieConsent />
    </div>
  );
}

function ClientEntryRedirect() {
  const navigate = useNavigate();
  useEffect(() => {
    apiFetch<AuthMeResponse>('/api/v1/auth/me')
      .then((me) => {
        if (!me.authenticated || !me.user) {
          navigate('/login?next=/client', { replace: true });
          return;
        }
        if (me.user.global_role !== 'superadmin' && !me.user.phone_verified) {
          navigate('/verify-mobile?next=/client', { replace: true });
          return;
        }
        if (me.user.default_client_id) {
          navigate(`/client/${me.user.default_client_id}`, { replace: true });
          return;
        }
        if (me.user.global_role === 'superadmin') {
          navigate('/admin', { replace: true });
          return;
        }
        navigate('/onboarding', { replace: true });
      })
      .catch(() => navigate('/login', { replace: true }));
  }, [navigate]);

  return (
    <div className="min-h-screen bg-white flex items-center justify-center text-xs text-tx-secondary">
      Opening your workspace…
    </div>
  );
}

function BookWorkspaceNotice() {
  return (
    <div className="min-h-screen bg-white flex flex-col items-center justify-center px-6 text-center gap-4">
      <p className="font-matter-semi-mono text-xs uppercase tracking-widest text-sr-indigo-700">
        Workspace Booking Link Required
      </p>
      <h1 className="font-season-mix text-3xl text-tx">Sign in to open your booking page</h1>
      <p className="font-matter text-sm text-tx-secondary max-w-md">
        Public booking links are scoped per workspace (for example <code className="font-mono">/book/&lt;workspace-id&gt;</code>).
        Sign in or create a new account to launch yours.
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

function NotFoundPage() {
  return (
    <div className="min-h-screen bg-white flex flex-col items-center justify-center px-6 text-center gap-5">
      <p className="font-matter-semi-mono text-xs uppercase tracking-widest text-sr-indigo-700">404 Not Found</p>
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

export default function App() {
  return (
    <BrowserRouter>
      <Suspense
        fallback={
          <div className="min-h-screen bg-white flex items-center justify-center text-xs text-tx-secondary">
            Loading workspace…
          </div>
        }
      >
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
    </BrowserRouter>
  );
}
