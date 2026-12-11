import { useState, FormEvent, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { DEMO_INVENTORY } from '../data/sarvamData';
import { apiFetch } from '../lib/api';
import { localTomorrowIso } from '../lib/navigation';
import { BrandWordmark } from './SarvamPrimitives';

interface AuthContactModalProps {
  mode: 'login' | 'contact' | null;
  onClose: () => void;
}

export function AuthContactModal({ mode, onClose }: AuthContactModalProps) {
  const navigate = useNavigate();
  const [submitted, setSubmitted] = useState(false);
  const [apiNotice, setApiNotice] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [clientId, setClientId] = useState('darion_demo_realty');
  const [projectName, setProjectName] = useState(DEMO_INVENTORY[0].name);
  const [callerName, setCallerName] = useState('');
  const [callerPhone, setCallerPhone] = useState('+91');

  useEffect(() => {
    if (!mode) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [mode, onClose]);

  if (!mode) return null;

  const isLogin = mode === 'login';

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (isLogin) {
      const slug = encodeURIComponent(clientId.trim() || 'darion_demo_realty');
      onClose();
      navigate(`/client/${slug}`);
      return;
    }

    const tomorrow = localTomorrowIso();
    const scheduledStart = `${tomorrow}T11:00:00`;
    setSubmitting(true);
    try {
      await apiFetch('/api/v1/bookings', {
        method: 'POST',
        body: JSON.stringify({
          client_id: 'darion_demo_realty',
          project_name: projectName,
          prospect_name: callerName,
          prospect_phone: callerPhone,
          scheduled_start: scheduledStart,
          notes: 'Booked from modal',
        }),
      });
      setApiNotice(`Confirmed visit for ${projectName} on your live calendar.`);
      setSubmitted(true);
    } catch (err) {
      setErrorMsg(
        err instanceof Error ? err.message : 'Unable to schedule site visit right now.'
      );
    } finally {
      setSubmitting(false);
    }
  };

  const resetAndClose = () => {
    setSubmitted(false);
    setApiNotice('');
    setErrorMsg(null);
    setSubmitting(false);
    setCallerName('');
    setCallerPhone('+91');
    onClose();
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={isLogin ? 'Open Client Portal' : 'Book Site Visit Demo'}
      className="fixed inset-0 z-[100001] bg-black/50 backdrop-blur-sm flex items-center justify-center p-4"
      onClick={resetAndClose}
    >
      <div
        className="w-full max-w-md rounded-2xl bg-white border border-st-secondary shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-6 py-5 border-b border-st-secondary flex items-center justify-between bg-gradient-to-r from-[#f8f9ff] to-[#fdf6ee]">
          <div className="flex items-center gap-3">
            <BrandWordmark />
            <span className="text-xs font-matter-semi-mono uppercase px-2 py-0.5 rounded-full bg-sr-indigo-50 text-sr-indigo-600">
              {isLogin ? 'Portals' : 'Booking'}
            </span>
          </div>
          <button
            type="button"
            onClick={resetAndClose}
            aria-label="Close modal"
            className="p-1.5 rounded-lg text-tx-tertiary hover:text-tx hover:bg-white/80 cursor-pointer"
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M18 6 6 18M6 6l12 12" />
            </svg>
          </button>
        </div>

        <div className="p-6">
          {submitted ? (
            <div className="text-center py-6 space-y-3">
              <div className="w-12 h-12 rounded-full bg-sr-indigo-50 text-sr-indigo-600 flex items-center justify-center mx-auto">
                <svg className="w-6 h-6" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <path d="M5 12l5 5L20 7" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </div>
              <h3 className="font-display text-2xl font-medium text-tx">Visit Scheduled</h3>
              <p className="text-sm text-tx-secondary">{apiNotice}</p>
              <button
                type="button"
                onClick={resetAndClose}
                className="mt-2 inline-flex items-center justify-center px-6 py-2.5 rounded-full bg-tx text-white text-sm font-medium hover:bg-black/80 cursor-pointer"
              >
                Done
              </button>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <h3 className="font-display text-2xl font-medium text-tx">
                  {isLogin ? 'Open iReceptionist Portals' : 'Book a Live Site Visit'}
                </h3>
                <p className="text-sm text-tx-secondary mt-1">
                  {isLogin
                    ? 'Jump into an isolated tenant portal or open the Superadmin Control Plane.'
                    : 'Submits straight to POST /api/v1/bookings with Google Calendar + WhatsApp sync.'}
                </p>
              </div>

              {errorMsg && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
                  {errorMsg}
                </div>
              )}

              {isLogin ? (
                <>
                  <div>
                    <label className="block text-xs font-medium text-tx mb-1.5" htmlFor="modal-client-id">
                      Tenant Client ID
                    </label>
                    <input
                      id="modal-client-id"
                      type="text"
                      required
                      value={clientId}
                      onChange={(e) => setClientId(e.target.value)}
                      placeholder="darion_demo_realty"
                      className="w-full h-11 px-3.5 rounded-xl border border-st text-sm text-tx focus:outline-none focus:border-sr-indigo-600"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2.5 pt-1">
                    <button
                      type="submit"
                      className="h-11 rounded-full bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-sm font-medium transition-colors cursor-pointer"
                    >
                      Client Portal
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        navigate('/admin');
                      }}
                      className="h-11 rounded-full border border-st bg-sf-secondary hover:bg-white text-tx text-sm font-medium flex items-center justify-center transition-colors cursor-pointer"
                    >
                      Admin Console
                    </button>
                  </div>
                  <div className="pt-2 border-t border-st-secondary flex items-center justify-between text-xs text-tx-secondary">
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        navigate('/login');
                      }}
                      className="font-medium text-sr-indigo-700 hover:underline cursor-pointer"
                    >
                      Sign In with Email / Google →
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        navigate('/signup');
                      }}
                      className="font-medium text-tx hover:underline cursor-pointer"
                    >
                      New Business Signup
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <div>
                    <label className="block text-xs font-medium text-tx mb-1.5" htmlFor="modal-project">
                      Project / Inventory
                    </label>
                    <select
                      id="modal-project"
                      value={projectName}
                      onChange={(e) => setProjectName(e.target.value)}
                      className="w-full h-11 px-3.5 rounded-xl border border-st text-sm text-tx bg-white focus:outline-none focus:border-sr-indigo-600"
                    >
                      {DEMO_INVENTORY.map((item) => (
                        <option key={item.project_id} value={item.name}>
                          {item.name} ({item.locality} · {item.price_band_inr})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-tx mb-1.5" htmlFor="modal-name">
                      Your Name
                    </label>
                    <input
                      id="modal-name"
                      type="text"
                      required
                      value={callerName}
                      onChange={(e) => setCallerName(e.target.value)}
                      placeholder="Karthik Reddy"
                      className="w-full h-11 px-3.5 rounded-xl border border-st text-sm text-tx focus:outline-none focus:border-sr-indigo-600"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium text-tx mb-1.5" htmlFor="modal-phone">
                      Phone Number (E.164)
                    </label>
                    <input
                      id="modal-phone"
                      type="tel"
                      required
                      value={callerPhone}
                      onChange={(e) => setCallerPhone(e.target.value)}
                      placeholder="+919849012345"
                      className="w-full h-11 px-3.5 rounded-xl border border-st text-sm text-tx focus:outline-none focus:border-sr-indigo-600"
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={submitting}
                    className="w-full h-11 rounded-full bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-sm font-medium transition-colors cursor-pointer"
                  >
                    {submitting ? 'Scheduling…' : 'Confirm 11:00 AM IST Slot'}
                  </button>
                </>
              )}
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
