import { useState, type ComponentProps, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { BrandWordmark } from '../components/SarvamPrimitives';
import './auth-form.css';

interface AuthFormLayoutProps {
  title: string;
  subtitle?: string;
  mode?: 'login' | 'signup' | 'recovery';
  children: ReactNode;
}

const waveform = [12, 20, 32, 16, 42, 56, 26, 34, 14, 28, 47, 60, 34, 20, 38, 50, 28, 14, 31, 46, 20, 10];

export function AuthFormLayout({ title, subtitle, mode = 'login', children }: AuthFormLayoutProps) {
  const signup = mode === 'signup';
  const recovery = mode === 'recovery';

  return (
    <main className="auth-layout">
      <header className="auth-header">
        <Link to="/" className="auth-brand" aria-label="iReceptionist home">
          <BrandWordmark />
        </Link>
        <div className="auth-switch">
          {!recovery && <span>{signup ? 'Already have an account?' : 'New to iReceptionist?'}</span>}
          <Link to={mode === 'login' ? '/signup' : '/login'}>
            {recovery ? 'Back to sign in' : signup ? 'Sign in' : 'Create an account'}
          </Link>
        </div>
      </header>
      <div className="auth-body">
        <div className="auth-pane">
          <section className={signup ? 'auth-content auth-content-wide' : 'auth-content'} aria-labelledby="auth-title">
            {signup && (
              <ol className="auth-steps" aria-label="Workspace setup progress">
                <li aria-current="step"><span>1</span> Account</li>
                <li><span>2</span> Verify mobile</li>
                <li><span>3</span> Setup</li>
              </ol>
            )}
            <h1 id="auth-title">{title}</h1>
            {subtitle && <p className="auth-subtitle">{subtitle}</p>}
            {children}
          </section>
        </div>
        <aside className="auth-preview" aria-labelledby="auth-preview-title">
          <div className="auth-preview-content">
            <h2 id="auth-preview-title">{signup ? 'Give callers a helpful first answer.' : 'Pick up where the call left off.'}</h2>
            <figure className="auth-call">
              <figcaption>Example call summary</figcaption>
              <div className="auth-waveform" aria-hidden="true">
                {waveform.map((height, index) => <span key={index} style={{ height }} />)}
              </div>
              <blockquote>“Is there a dental appointment after 5 pm?”</blockquote>
              <dl>
                <div><dt>Details captured</dt><dd>Preferred time and callback number</dd></div>
                <div><dt>Next step</dt><dd>Front desk confirms availability</dd></div>
              </dl>
            </figure>
          </div>
        </aside>
      </div>
    </main>
  );
}

export function AuthPasswordField(props: ComponentProps<'input'>) {
  const [visible, setVisible] = useState(false);

  return (
    <div className="auth-password">
      <input {...props} type={visible ? 'text' : 'password'} className="app-field" />
      <button
        type="button"
        aria-controls={props.id}
        aria-label={visible ? 'Hide password' : 'Show password'}
        onClick={() => setVisible(!visible)}
      >
        {visible ? 'Hide' : 'Show'}
      </button>
    </div>
  );
}
