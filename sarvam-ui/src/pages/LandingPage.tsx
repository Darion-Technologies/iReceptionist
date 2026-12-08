import { Link } from 'react-router-dom';
import { BrandWordmark } from '../components/SarvamPrimitives';
import './landing.css';

const workspaceFeatures: ReadonlyArray<{ title: string; description: string }> = [
  {
    title: 'Answer common enquiries',
    description: 'Configure the receptionist with your business hours, services, and approved answers.',
  },
  {
    title: 'Capture details for follow-up',
    description: 'Give your team a workspace to review call records and leads.',
  },
  {
    title: 'Offer appointment times',
    description: 'Share a workspace-specific booking link so customers can check availability.',
  },
];

export function LandingPage() {
  return (
    <div className="landing">
      <a className="landing-skip" href="#main-content">Skip to content</a>
      <header className="landing-wrap landing-header">
        <Link to="/" aria-label="iReceptionist home"><BrandWordmark /></Link>
        <nav aria-label="Main navigation">
          <a href="#workspace">How it works</a>
          <Link to="/login">Sign in</Link>
        </nav>
      </header>
      <main id="main-content" tabIndex={-1} className="landing-wrap">
        <section className="landing-hero" aria-labelledby="landing-heading">
          <div>
            <h1 id="landing-heading">Answer calls.<br />Give your team a next step.</h1>
            <p className="landing-intro">
              iReceptionist is an AI voice receptionist for teams that handle customer enquiries and appointments.
            </p>
            <div className="landing-actions">
              <Link className="landing-action" to="/demo">Try the voice demo</Link>
              <Link className="landing-action landing-action-secondary" to="/signup">Create a workspace</Link>
            </div>
          </div>
          <figure className="landing-sample">
            <figcaption>Example call</figcaption>
            <div aria-hidden="true" className="landing-waveform">
              {[18, 28, 37, 51, 32, 63, 79, 49, 72, 94, 59, 34, 54, 67, 43, 25, 36, 15].map((height, index) => (
                <i key={index} style={{ height: `${height}%` }} />
              ))}
            </div>
            <blockquote>
              <p><span>Caller</span> Do you have any viewing appointments on Saturday?</p>
              <p><span>Receptionist</span> Which property would you like to visit?</p>
            </blockquote>
          </figure>
        </section>
        <section id="workspace" className="landing-workspace" aria-labelledby="workspace-heading">
          <h2 id="workspace-heading">What you can set up</h2>
          <div className="landing-features">
            {workspaceFeatures.map(({ title, description }) => (
              <article key={title}>
                <h3>{title}</h3>
                <p>{description}</p>
              </article>
            ))}
          </div>
        </section>
      </main>
      <footer className="landing-wrap landing-footer">
        <span>iReceptionist by Darion Technologies</span>
        <Link to="/client">Open your workspace</Link>
      </footer>
    </div>
  );
}
