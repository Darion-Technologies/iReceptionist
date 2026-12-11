import { Header } from '../components/Header';
import { HeroSection } from '../components/HeroSection';
import { PlaygroundSection } from '../components/PlaygroundSection';
import { IndusCoworkAccordion } from '../components/IndusCoworkAccordion';
import { DeveloperSection } from '../components/DeveloperSection';
import {
  IndiaCanSection,
  WhyIReceptionistSection,
  FullStackSection,
} from '../components/IndiaCanAndWhySections';
import {
  EnterpriseSection,
  DeployAnywhereSection,
} from '../components/EnterpriseAndDeploySection';
import {
  TestimonialSection,
  ResearchSection,
  FinalCtaSection,
} from '../components/TestimonialAndResearchSection';
import { Footer, CookieConsent } from '../components/FooterAndConsent';

export function LandingPage() {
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
