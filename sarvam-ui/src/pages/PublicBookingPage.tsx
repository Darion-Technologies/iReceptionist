import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useParams } from 'react-router-dom';
import { PortalShell } from '../components/PortalShell';
import { EmptyState, ErrorBanner } from '../components/ui/StateViews';
import { apiFetch, type ClientConfig, type ClientSlotsResponse, type EnrichedBooking } from '../lib/api';
import { localDateIso, localTomorrowIso } from '../lib/navigation';

const fieldClass = 'app-field mt-1 block';
const optionClass = 'flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border border-form-control bg-white p-3 text-sm has-checked:border-sr-indigo-700 has-checked:bg-sr-indigo-100';

export function PublicBookingPage() {
  const { clientId = '' } = useParams();
  return <BookingPage key={clientId} clientId={clientId} />;
}

function BookingPage({ clientId }: { clientId: string }) {
  const [config, setConfig] = useState<ClientConfig | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const request = new AbortController();
    apiFetch<ClientConfig>(`/api/v1/public/clients/${encodeURIComponent(clientId)}`, { signal: request.signal })
      .then((data) => {
        if (!request.signal.aborted) setConfig(data);
      })
      .catch(() => {
        if (!request.signal.aborted) setFailed(true);
      });
    return () => request.abort();
  }, [clientId, attempt]);

  return (
    <PortalShell audience="visitor" title={config ? `Schedule a visit with ${config.agency.name}` : 'Schedule a visit'}>
      {config ? (
        config.inventory.length ? (
          <BookingForm config={config} />
        ) : (
          <div className="rounded-xl border border-portal-border bg-white">
            <EmptyState title="Online booking is unavailable" description="Contact the business directly to arrange a visit." />
          </div>
        )
      ) : failed ? (
        <ErrorBanner
          message="We couldn’t open this booking page. Check the link or try again."
          onRetry={() => {
            setFailed(false);
            setAttempt((value) => value + 1);
          }}
        />
      ) : (
        <p role="status" className="text-sm text-tx-secondary">Loading booking page…</p>
      )}
    </PortalShell>
  );
}

function BookingForm({ config }: { config: ClientConfig }) {
  const { client_id: clientId, agency: { timezone }, inventory } = config;
  const [projectId, setProjectId] = useState(() => inventory.length === 1 ? inventory[0].project_id : '');
  const [date, setDate] = useState(() => localTomorrowIso(timezone));
  const [slots, setSlots] = useState<ClientSlotsResponse | null>(null);
  const [slotsFailed, setSlotsFailed] = useState(false);
  const [availabilityAttempt, setAvailabilityAttempt] = useState(0);
  const [time, setTime] = useState('');
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [notes, setNotes] = useState('');
  const [booking, setBooking] = useState<EnrichedBooking | null>(null);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const confirmationRef = useRef<HTMLHeadingElement>(null);
  const formRef = useRef<HTMLFormElement>(null);

  useEffect(() => {
    if (!date || booking) return;
    const request = new AbortController();
    apiFetch<ClientSlotsResponse>(
      `/api/v1/clients/${encodeURIComponent(clientId)}/slots?date=${encodeURIComponent(date)}`,
      { signal: request.signal },
    )
      .then((data) => {
        if (!request.signal.aborted) setSlots(data);
      })
      .catch(() => {
        if (!request.signal.aborted) setSlotsFailed(true);
      });
    return () => request.abort();
  }, [availabilityAttempt, booking, clientId, date]);

  useEffect(() => {
    if (booking) confirmationRef.current?.focus();
  }, [booking]);

  const selectedProject = inventory.find((item) => item.project_id === projectId);
  const availableTimes = slots?.date === date ? slots.slots.filter((slot) => slot.available) : [];
  const canBook = selectedProject && availableTimes.some((slot) => slot.time_hhmm === time);

  const resetAvailability = () => {
    setSlots(null);
    setSlotsFailed(false);
    setTime('');
  };

  const retryAvailability = () => {
    resetAvailability();
    setAvailabilityAttempt((value) => value + 1);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!canBook || submitting) return;
    setError('');
    setSubmitting(true);

    try {
      const result = await apiFetch<EnrichedBooking>('/api/v1/bookings', {
        method: 'POST',
        body: JSON.stringify({
          client_id: clientId,
          project_name: selectedProject.name,
          prospect_name: name.trim(),
          prospect_phone: phone.trim(),
          scheduled_start: `${date}T${time}:00`,
          notes: notes.trim(),
        }),
      });
      setBooking(result);
    } catch {
      setError('We couldn’t confirm your visit. Check the refreshed times and try again.');
      retryAvailability();
    } finally {
      setSubmitting(false);
    }
  };

  if (booking) {
    const visitDate = new Intl.DateTimeFormat('en-IN', {
      dateStyle: 'full',
      timeStyle: 'short',
      timeZone: timezone,
    }).format(new Date(booking.scheduled_start));
    const needsReview = booking.confirmation_status === 'reconciliation_required';
    const manageLink = `/visit/${encodeURIComponent(booking.id)}`;
    return (
      <section className="app-panel max-w-xl space-y-4">
        <h2 ref={confirmationRef} tabIndex={-1} className="text-2xl font-semibold">
          {needsReview ? 'Visit request received' : 'Visit confirmed'}
        </h2>
        <p className="text-lg font-medium">{booking.project_name}</p>
        <p className="text-tx-secondary">{visitDate} ({timezone})</p>
        {needsReview && <p className="text-sm text-tx-secondary">The calendar couldn’t confirm this time. Check the status under Manage visit.</p>}
        <div className="flex flex-wrap gap-3">
          <Link
            className="action-link action-link-primary"
            to={booking.manage_token ? `${manageLink}?token=${encodeURIComponent(booking.manage_token)}` : manageLink}
          >
            Manage visit
          </Link>
          <button
            type="button"
            className="action-link action-link-secondary"
            onClick={() => {
              resetAvailability();
              setBooking(null);
              setNotes('');
              requestAnimationFrame(() => formRef.current?.focus());
            }}
          >
            Book another visit
          </button>
        </div>
      </section>
    );
  }

  return (
    <form ref={formRef} tabIndex={-1} onSubmit={handleSubmit} className="max-w-4xl rounded-xl border border-portal-border bg-white">
      <fieldset disabled={submitting} className="min-w-0 space-y-6 p-4 sm:p-7">
        <div className="grid gap-8 md:grid-cols-2">
          <div className="min-w-0 space-y-5">
            <fieldset className="min-w-0">
              <legend className="mb-2 text-lg font-semibold">1. Choose a property or service</legend>
              <div className="space-y-2">
                {inventory.map((item) => (
                  <label key={item.project_id} className={optionClass}>
                    <input required type="radio" name="project" className="size-4 shrink-0 accent-sr-indigo-700"
                      value={item.project_id} checked={projectId === item.project_id}
                      onChange={() => setProjectId(item.project_id)} />
                    <span className="min-w-0 wrap-break-word">
                      <span className="block font-semibold">{item.name}</span>
                      {[item.locality, item.area_range_sqft, item.price_band_inr].filter(Boolean).join(' · ')}
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>
            <section aria-labelledby="booking-time-heading" className="space-y-3">
              <h2 id="booking-time-heading" className="text-lg font-semibold">2. Pick a date and time</h2>
              <label className="block text-sm font-medium">
                Visit date
                <input
                  type="date"
                  required
                  className={fieldClass}
                  min={localDateIso(0, timezone)}
                  value={date}
                  onChange={(event) => {
                    resetAvailability();
                    setDate(event.target.value);
                  }}
                />
              </label>
              <fieldset>
                <legend className="text-sm font-semibold">
                  Available times<span className="sr-only"> in {timezone}</span>
                </legend>
                <p className="mb-2 text-sm text-tx-secondary">
                  {timezone} · {config.integrations.visit_duration_minutes} minutes
                </p>
                {slotsFailed ? (
                  <ErrorBanner message="We couldn’t load times for this date." onRetry={retryAvailability} />
                ) : (
                  <p role="status" className="text-sm text-tx-secondary">
                    {!date ? 'Choose a date to see available times.' : !slots ? 'Checking availability…' :
                      availableTimes.length === 0 ? 'No times available. Choose another date.' :
                      `${availableTimes.length} ${availableTimes.length === 1 ? 'time' : 'times'} available.`}
                  </p>
                )}
                {availableTimes.length > 0 && (
                  <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
                    {availableTimes.map((slot) => (
                      <label key={slot.time_hhmm} className={optionClass}>
                        <input type="radio" name="time" required className="size-4 shrink-0 accent-sr-indigo-700"
                          value={slot.time_hhmm} checked={time === slot.time_hhmm}
                          onChange={() => setTime(slot.time_hhmm)} />
                        <span className="tabular-nums">{slot.time_hhmm}</span>
                      </label>
                    ))}
                  </div>
                )}
              </fieldset>
            </section>
          </div>
          <section aria-labelledby="booking-details-heading" className="min-w-0 space-y-3">
            <h2 id="booking-details-heading" className="text-lg font-semibold">3. Enter your contact details</h2>
            <label className="block text-sm font-medium">
              Full name
              <input required autoComplete="name" className={fieldClass} value={name} onChange={(event) => setName(event.target.value)} />
            </label>
            <label className="block text-sm font-medium">
              Mobile number
              <input type="tel" required autoComplete="tel" aria-describedby="booking-phone-help" className={fieldClass}
                placeholder="+91 98765 43210" value={phone} onChange={(event) => setPhone(event.target.value)} />
            </label>
            <p id="booking-phone-help" className="text-sm text-tx-secondary">Include your country code so the business can contact you about your visit.</p>
            <label className="block text-sm font-medium">
              Notes (optional)
              <textarea rows={3} className={fieldClass} value={notes} onChange={(event) => setNotes(event.target.value)} />
            </label>
          </section>
        </div>
        <div className="space-y-3 border-t border-portal-border pt-4">
          {error && <ErrorBanner message={error} />}
          <p className="text-sm text-tx-secondary">
            {canBook ? `${selectedProject.name} · ${date} at ${time} (${timezone})` : 'Choose a property or service and an available time to continue.'}
          </p>
          <button type="submit" className="action-link action-link-primary" disabled={!canBook || submitting}>
            {submitting ? 'Confirming visit…' : 'Confirm visit'}
          </button>
        </div>
      </fieldset>
    </form>
  );
}
