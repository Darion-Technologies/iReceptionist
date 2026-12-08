import { useState } from 'react';
import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom';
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
import { AuthContactModal } from './components/AuthContactModal';
import { GlowButton } from './components/SarvamPrimitives';
import { ClientPortalPage } from './pages/ClientPortalPage';
import { AdminPortalPage } from './pages/AdminPortalPage';
import { PublicBookingPage } from './pages/PublicBookingPage';
import { VisitManagePage } from './pages/VisitManagePage';
import { VoiceDemoPage } from './pages/VoiceDemoPage';
import {
  AccountPage,
  ForgotPasswordPage,
  InviteAcceptPage,
  LoginPage,
  ResetPasswordPage,
  SignupPage,
} from './pages/AuthPages';
import { OnboardingWizardPage } from './pages/OnboardingWizardPage';

function LandingPage() {
  const [modalMode, setModalMode] = useState<'login' | 'contact' | null>(null);

  return (
    <div id="top" className="min-h-screen bg-white text-tx font-sans antialiased">
      <Header onOpenModal={setModalMode} />

      <main className="flex flex-col">
        <HeroSection onOpenModal={setModalMode} />

        <div className="flex flex-col gap-20 md:gap-28 pt-12 md:pt-16">
          <PlaygroundSection />
          <IndusCoworkAccordion />
          <DeveloperSection />
          <IndiaCanSection />
          <WhyIReceptionistSection />
          <FullStackSection />
          <EnterpriseSection onOpenModal={setModalMode} />
          <DeployAnywhereSection />
          <TestimonialSection />
          <ResearchSection />
          <FinalCtaSection />
        </div>
      </main>

      <Footer />
      <CookieConsent />
      <AuthContactModal mode={modalMode} onClose={() => setModalMode(null)} />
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
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/demo" element={<VoiceDemoPage />} />
        <Route path="/demo/:clientId" element={<VoiceDemoPage />} />
        <Route path="/book" element={<Navigate to="/book/darion_demo_realty" replace />} />
        <Route path="/book/:clientId" element={<PublicBookingPage />} />
        <Route path="/visit/:bookingId" element={<VisitManagePage />} />
        <Route path="/login" element={<LoginPage />} />
        <Route path="/signup" element={<SignupPage />} />
        <Route path="/forgot-password" element={<ForgotPasswordPage />} />
        <Route path="/reset-password" element={<ResetPasswordPage />} />
        <Route path="/invite/:token" element={<InviteAcceptPage />} />
        <Route path="/onboarding" element={<OnboardingWizardPage />} />
        <Route path="/account" element={<AccountPage />} />
        <Route path="/client" element={<Navigate to="/client/darion_demo_realty" replace />} />
        <Route path="/client/:clientId" element={<ClientPortalPage />} />
        <Route path="/admin" element={<AdminPortalPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </BrowserRouter>
  );
}
