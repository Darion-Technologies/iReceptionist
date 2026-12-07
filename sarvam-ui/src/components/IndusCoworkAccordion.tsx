import React, { useState } from 'react';
import { INTEGRATIONS_MARQUEE_ROWS } from '../data/sarvamData';
import { GlowButton, SmartLink } from './SarvamPrimitives';

type ColId = 'research' | 'data-analysis' | 'presentations' | 'workflows' | 'integrations';

export function IndusCoworkAccordion() {
  const [activeCol, setActiveCol] = useState<ColId>('research');

  const isSelected = (id: ColId) => (activeCol === id ? { 'data-active': '' } : {});

  return (
    <section id="indus-cowork" aria-labelledby="home-cowork-heading" className="mx-auto w-[85%] md:w-10/12 max-w-width-mx">
      <header className="flex md:flex-row flex-col md:justify-between md:items-end gap-6 md:gap-12 mb-10 md:mb-14">
        <div className="flex flex-col gap-4 max-w-2xl">
          <p className="font-matter font-medium text-tx-tertiary text-xs uppercase tracking-[2px]">
            Vertical Workflows
          </p>
          <h2
            id="home-cowork-heading"
            className="font-season-mix text-tx text-3xl md:text-[36px] leading-tight tracking-tight text-balance"
          >
            Reception intelligence, adapted to every industry.
          </h2>
          <p className="font-matter text-tx-secondary text-base md:text-lg leading-relaxed text-pretty">
            iReceptionist binds your agency inventory, qualification guardrails, and live calendar so every inbound call
            converts cleanly.
          </p>
        </div>

        <SmartLink href="/client/darion_demo_realty">
          <GlowButton variant="secondary">Open Client Portal</GlowButton>
        </SmartLink>
      </header>

      <div className="cw-row font-matter">
        {/* 01 Research */}
        <article
          className="cw-col"
          tabIndex={0}
          aria-labelledby="cw-title-research"
          onClick={() => setActiveCol('research')}
          onFocus={() => setActiveCol('research')}
          {...isSelected('research')}
        >
          <div className="cw-rail" aria-hidden="true">
            <span className="cw-num">01</span>
            <span className="cw-rail-foot">
              <span className="cw-rail-label">Real Estate</span>
              <img src="/assets/pages/home/cowork/plus.svg" alt="" width={20} height={20} />
            </span>
          </div>
          <div
            className="cw-glow"
            aria-hidden="true"
            style={
              {
                '--cw-g1': 'var(--color-sr-orange-800)',
                '--cw-g2': 'var(--color-sr-pink-200)',
                '--cw-g3': 'var(--color-sr-pink-50)',
              } as React.CSSProperties
            }
          />
          <div className="cw-body">
            <p className="cw-body-num" aria-hidden="true">01</p>
            <h3 id="cw-title-research" className="cw-title">Real Estate</h3>
            <p className="cw-desc text-pretty">
              Qualifies INR budget, checks locality fit across plots or villas, and schedules RM site visits.
            </p>
          </div>

          <div className="cw-rs cw-frame" aria-hidden="true">
            <div className="cw-rs-card cw-frame-card">
              <div className="cw-rs-main">
                <div className="cw-rs-head">
                  <span>Mokila &amp; Kokapet Lead Intake</span>
                  <img src="/assets/pages/home/cowork/research/side-panel.svg" alt="" width={12} height={12} />
                </div>
                <div className="cw-rs-q">
                  <div className="cw-rs-q-top">
                    <span className="cw-rs-muted">Qualification Checks</span>
                    <div className="cw-rs-pager">
                      <span className="is-on">1</span>
                      <span>2</span>
                      <span>3</span>
                      <span>4</span>
                    </div>
                  </div>
                  <p className="cw-rs-ask">Which property criteria match the caller?</p>
                  <ul className="cw-rs-opts">
                    <li className="bg-sf-secondary text-tx">1. Locality: Mokila, Tellapur, Kokapet, Shankarpally, Narsingi</li>
                    <li>2. Asset category: open_plots, gated_villas, high_rise_apartments</li>
                    <li>3. Minimum budget floor: ₹45 Lakhs (INR Lakhs / Crores)</li>
                    <li>4. RERA &amp; HMDA FAQ guardrails + Sunday site visits</li>
                    <li className="cw-rs-faint">5. Spot discounts escalate directly to Relationship Manager</li>
                  </ul>
                </div>
              </div>
              <div className="cw-rs-side">
                <div className="cw-rs-sec cw-rs-sec--progress">
                  <span className="cw-rs-h">Pipeline</span>
                  <span className="cw-rs-faint">5/5</span>
                  <img src="/assets/pages/home/cowork/research/chevron.svg" alt="" width={8} height={8} />
                </div>
                <div className="cw-rs-sec">
                  <span className="cw-rs-h">Inventory</span>
                  <span className="cw-rs-faint">3</span>
                  <img src="/assets/pages/home/cowork/research/chevron.svg" alt="" width={8} height={8} className="is-down" />
                </div>
                <ul className="cw-rs-files">
                  {[
                    { icon: '/assets/pages/home/cowork/research/word-doc.png', name: 'Darion-Meadows-Mokila.yaml', size: '₹48L–96L' },
                    { icon: '/assets/pages/home/cowork/research/html-file.svg', name: 'Darion-Crest-Tellapur.yaml', size: '₹2.4–3.4Cr' },
                    { icon: '/assets/pages/home/cowork/research/word-doc.png', name: 'Darion-Skyline-Kokapet.yaml', size: '₹1.45–2.25Cr' },
                    { icon: '/assets/pages/home/cowork/research/word-doc.png', name: 'RERA-Bank-TieUps-FAQ.md', size: 'Approved' },
                  ].map((f) => (
                    <li key={f.name}>
                      <div className="cw-rs-file">
                        <img src={f.icon} alt="" width={24} height={24} />
                        <div className="cw-rs-file-text">
                          <span className="cw-rs-file-name">{f.name}</span>
                          <span className="cw-rs-file-size">{f.size}</span>
                        </div>
                        <img src="/assets/pages/home/cowork/research/dots.svg" alt="" width={12} height={12} />
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </div>
        </article>

        {/* 02 Data analysis */}
        <article
          className="cw-col"
          tabIndex={0}
          aria-labelledby="cw-title-data-analysis"
          onClick={() => setActiveCol('data-analysis')}
          onFocus={() => setActiveCol('data-analysis')}
          {...isSelected('data-analysis')}
        >
          <div className="cw-rail" aria-hidden="true">
            <span className="cw-num">02</span>
            <span className="cw-rail-foot">
              <span className="cw-rail-label">Conversion Metrics</span>
              <img src="/assets/pages/home/cowork/plus.svg" alt="" width={20} height={20} />
            </span>
          </div>
          <div
            className="cw-glow"
            aria-hidden="true"
            style={
              {
                '--cw-g1': 'var(--color-sr-green-400)',
                '--cw-g2': 'var(--color-sr-green-200)',
                '--cw-g3': 'var(--color-sr-green-50)',
              } as React.CSSProperties
            }
          />
          <div className="cw-body">
            <p className="cw-body-num" aria-hidden="true">02</p>
            <h3 id="cw-title-data-analysis" className="cw-title">Conversion Analytics</h3>
            <p className="cw-desc text-pretty">
              Tracks inbound calls, qualification rates, and booked visits per locality and language.
            </p>
          </div>

          <div className="cw-da cw-frame" aria-hidden="true">
            <div className="cw-da-card cw-frame-card">
              <div className="cw-da-chat">
                <div className="cw-da-head">
                  <span>Weekly Helpline Funnel</span>
                  <img src="/assets/pages/home/cowork/data-analysis/side-panel.svg" alt="" width={12} height={12} />
                </div>
                <div className="cw-da-thread">
                  <p>
                    Summary synced from <strong>call_sessions</strong>, <strong>leads</strong>, and <strong>bookings</strong> tables.
                  </p>
                  <span className="cw-da-meta">en-IN · te-IN · hi-IN</span>
                  <p>
                    Booked <strong>48 confirmed visits</strong> from 192 inbound calls.
                  </p>
                  <div className="cw-da-tools">
                    <span><img src="/assets/pages/home/cowork/data-analysis/copy.svg" alt="" width={12} height={12} /></span>
                    <span><img src="/assets/pages/home/cowork/data-analysis/download-sm.svg" alt="" width={12} height={12} /></span>
                    <span><img src="/assets/pages/home/cowork/data-analysis/expand.svg" alt="" width={12} height={12} /></span>
                  </div>
                  <table className="cw-da-table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        <th>This week</th>
                        <th>Last week</th>
                        <th>Change</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>Answered</td>
                        <td>192</td>
                        <td>168</td>
                        <td>+14.3%</td>
                      </tr>
                      <tr className="is-flag">
                        <td>Site Visits</td>
                        <td>48</td>
                        <td>39</td>
                        <td>+23.1%</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="cw-da-side">
                <div className="cw-da-sheet-head">
                  <img src="/assets/pages/home/cowork/data-analysis/back.svg" alt="" width={12} height={12} />
                  <span className="cw-da-file">weekly-funnel.csv</span>
                  <img src="/assets/pages/home/cowork/data-analysis/download.svg" alt="" width={12} height={12} />
                  <img src="/assets/pages/home/cowork/data-analysis/share.svg" alt="" width={12} height={12} />
                </div>
                <div className="cw-sh">
                  <div className="cw-sh-row cw-sh-cols">
                    <span className="cw-sh-num" />
                    <span>A</span><span>B</span><span>C</span><span>D</span><span>E</span><span>F</span><span>G</span>
                  </div>
                  <div className="cw-sh-row is-title">
                    <span className="cw-sh-num">1</span>
                    <span className="cw-sh-span font-semibold">Inbound Call Funnel · Signature Estates</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">2</span>
                    <span className="cw-sh-span text-tx-tertiary">Dedicated Phone Line · Google Calendar synced</span>
                  </div>
                  <div className="cw-sh-row is-th">
                    <span className="cw-sh-num">4</span>
                    <span>Stage</span><span>This wk</span><span>Last wk</span><span>Delta</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">5</span>
                    <span>Inbound Calls</span><span className="is-num">192</span><span className="is-num">168</span><span className="is-num">+14.3%</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">6</span>
                    <span className="cw-sh-flag">Qualified Leads</span><span className="is-num cw-sh-flag">114</span><span className="is-num cw-sh-flag">95</span><span className="is-num cw-sh-flag">+20.0%</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">7</span>
                    <span>Visits Booked</span><span className="is-num">48</span><span className="is-num">39</span><span className="is-num">+23.1%</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">8</span>
                    <span>RM Callbacks</span><span className="is-num">17</span><span className="is-num">21</span><span className="is-num">-19.0%</span>
                  </div>
                  <div className="cw-sh-row">
                    <span className="cw-sh-num">10</span>
                    <span className="cw-sh-span cw-sh-insight">Top locality: Mokila (41%) · Telugu switch used on 28% calls</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </article>

        {/* 03 Presentations */}
        <article
          className="cw-col"
          tabIndex={0}
          aria-labelledby="cw-title-presentations"
          onClick={() => setActiveCol('presentations')}
          onFocus={() => setActiveCol('presentations')}
          {...isSelected('presentations')}
        >
          <div className="cw-rail" aria-hidden="true">
            <span className="cw-num">03</span>
            <span className="cw-rail-foot">
              <span className="cw-rail-label">Clinics &amp; Services</span>
              <img src="/assets/pages/home/cowork/plus.svg" alt="" width={20} height={20} />
            </span>
          </div>
          <div
            className="cw-glow"
            aria-hidden="true"
            style={
              {
                '--cw-g1': 'var(--color-sr-indigo-300)',
                '--cw-g2': 'var(--color-sr-indigo-200)',
                '--cw-g3': 'var(--color-sr-indigo-100)',
              } as React.CSSProperties
            }
          />
          <div className="cw-body">
            <p className="cw-body-num" aria-hidden="true">03</p>
            <h3 id="cw-title-presentations" className="cw-title">Clinics &amp; Service Firms</h3>
            <p className="cw-desc text-pretty">
              Switches terminology automatically across doctor appointments, branches, consultations, and coordinators.
            </p>
          </div>

          <div className="cw-pr" aria-hidden="true">
            <div className="cw-pr-composer">
              <div className="cw-pr-tray">
                <img src="/assets/pages/home/cowork/presentations/composer-canvas.png" alt="" className="cw-pr-canvas" />
                <span className="cw-pr-agent">
                  <span className="cw-pr-agent-icon">
                    <img src="/assets/pages/home/cowork/presentations/agent-badge.png" alt="" />
                    <img src="/assets/pages/home/cowork/presentations/agent-face.svg" alt="" />
                  </span>
                  Prompt Studio
                </span>
              </div>
              <div className="cw-pr-field">
                <p className="cw-pr-text">
                  Set vertical: &quot;clinic&quot;, bind Jubilee Hills doctor slots, and enable bilingual Telugu + English intake.
                </p>
                <div className="cw-pr-bar">
                  <span><img src="/assets/pages/home/cowork/presentations/attach.svg" alt="" width={12} height={12} /></span>
                  <span className="cw-pr-gap" />
                  <span><img src="/assets/pages/home/cowork/presentations/mic.svg" alt="" width={12} height={12} /></span>
                  <span className="cw-pr-send">
                    <img src="/assets/pages/home/cowork/presentations/send.svg" alt="" width={10} height={10} />
                  </span>
                </div>
              </div>
            </div>

            <div className="cw-pr-deck">
              {[1, 2, 3, 4, 5].map((n, idx) => (
                <span key={n} className="cw-pr-slot" style={{ '--i': idx } as React.CSSProperties}>
                  <img
                    src={`/assets/pages/home/cowork/presentations/slide-${n}.webp`}
                    alt=""
                    width={404}
                    height={227}
                  />
                </span>
              ))}
            </div>
          </div>
        </article>

        {/* 04 Workflow automations */}
        <article
          className="cw-col"
          tabIndex={0}
          aria-labelledby="cw-title-workflows"
          onClick={() => setActiveCol('workflows')}
          onFocus={() => setActiveCol('workflows')}
          {...isSelected('workflows')}
        >
          <div className="cw-rail" aria-hidden="true">
            <span className="cw-num">04</span>
            <span className="cw-rail-foot">
              <span className="cw-rail-label">Calendar &amp; Alerts</span>
              <img src="/assets/pages/home/cowork/plus.svg" alt="" width={20} height={20} />
            </span>
          </div>
          <div
            className="cw-glow"
            aria-hidden="true"
            style={
              {
                '--cw-g1': 'var(--color-sr-yellow-400)',
                '--cw-g2': 'var(--color-sr-yellow-200)',
                '--cw-g3': 'var(--color-sr-yellow-50)',
              } as React.CSSProperties
            }
          />
          <div className="cw-body">
            <p className="cw-body-num" aria-hidden="true">04</p>
            <h3 id="cw-title-workflows" className="cw-title">Calendar &amp; Notifications</h3>
            <p className="cw-desc text-pretty">
              Reserves Google Calendar slots without conflicts and dispatches instant WhatsApp and SMS confirmations.
            </p>
          </div>

          <div className="cw-wf cw-frame" aria-hidden="true">
            <div className="cw-frame-card">
              <table className="cw-wf-table">
                <thead>
                  <tr>
                    <th>Workflow</th>
                    <th>Trigger</th>
                    <th>Status</th>
                    <th>Channel</th>
                    <th>Target</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {[
                    { name: 'Site visit calendar invite', schedule: 'On booking', agent: 'Google Cal', target: '45m slot' },
                    { name: 'Prospect confirmation', schedule: 'Immediate', agent: 'WhatsApp', target: '+91 Caller' },
                    { name: 'Warm failover escalation', schedule: 'Priority', agent: 'SMS + Portal', target: 'RM phone' },
                  ].map((row) => (
                    <tr key={row.name}>
                      <td>
                        <div className="cw-wf-name">
                          <span className="cw-wf-tile">
                            <img src="/assets/pages/home/cowork/workflows/calendar.svg" alt="" width={16} height={16} />
                          </span>
                          <span>{row.name}</span>
                        </div>
                      </td>
                      <td><span className="cw-wf-pill is-green">{row.schedule}</span></td>
                      <td><span className="cw-wf-pill is-green">Active</span></td>
                      <td>{row.agent}</td>
                      <td><span className="cw-wf-next">{row.target}</span></td>
                      <td className="cw-wf-act">
                        <img src="/assets/pages/home/cowork/workflows/row-actions.svg" alt="" width={16} height={16} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </article>

        {/* 05 Integrations */}
        <article
          className="cw-col"
          tabIndex={0}
          aria-labelledby="cw-title-integrations"
          onClick={() => setActiveCol('integrations')}
          onFocus={() => setActiveCol('integrations')}
          {...isSelected('integrations')}
        >
          <div className="cw-rail" aria-hidden="true">
            <span className="cw-num">05</span>
            <span className="cw-rail-foot">
              <span className="cw-rail-label">Integrations</span>
              <img src="/assets/pages/home/cowork/plus.svg" alt="" width={20} height={20} />
            </span>
          </div>
          <div
            className="cw-glow"
            aria-hidden="true"
            style={
              {
                '--cw-g1': 'var(--color-sr-indigo-700)',
                '--cw-g2': 'var(--color-sr-indigo-400)',
                '--cw-g3': 'var(--color-sr-indigo-100)',
              } as React.CSSProperties
            }
          />
          <div className="cw-body">
            <p className="cw-body-num" aria-hidden="true">05</p>
            <h3 id="cw-title-integrations" className="cw-title">Calendars &amp; Alerts</h3>
            <p className="cw-desc text-pretty">
              Connects your business phone line seamlessly with Google Calendar, WhatsApp confirmations, SMS alerts, and your CRM.
            </p>
          </div>

          <div className="cw-in" aria-hidden="true">
            {INTEGRATIONS_MARQUEE_ROWS.map((row, rowIdx) => (
              <div key={rowIdx} className={`cw-in-row ${rowIdx % 2 === 1 ? 'is-reverse' : ''}`}>
                <div className="cw-in-track">
                  {[0, 1, 2].map((dup) =>
                    row.map((item, idx) => (
                      <span key={`${dup}-${item.name}-${idx}`} className="cw-in-card">
                        <span className="cw-in-logo" style={{ width: 22, height: 22 }}>
                          <img src={item.icon} alt="" style={{ width: 22, height: 22 }} />
                        </span>
                        <span>{item.name}</span>
                      </span>
                    ))
                  )}
                </div>
              </div>
            ))}
          </div>
        </article>
      </div>
    </section>
  );
}
