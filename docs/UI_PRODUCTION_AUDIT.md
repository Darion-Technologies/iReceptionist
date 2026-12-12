# iReceptionist UI production audit

This audit covers the web app’s public entry points, appointment journey, authentication and setup, and shared workspace interfaces. It uses WCAG 2.2 and the WAI-ARIA dialog pattern as review references.

| Priority | Surface | Finding and disposition |
| --- | --- | --- |
| High | Public booking and visit management | Date changes could leave old times selectable. The booking confirmation depended on mutable picker state, and rescheduling showed sample times when availability was missing. Both flows now require a time returned for the chosen date and offer recovery when availability fails. Booking confirmation uses the saved appointment. Cancellation now asks for confirmation. |
| High | Voice demo | A failed voice call silently switched to a scripted conversation. The page now separates the live call and text demo, explains microphone access and transcription before starting a call, and reports connection failures. |
| High | Shared navigation and dialogs | Focus could reach the page behind a modal. Shared dialogs now use native modal behavior and return focus when dismissed. Shared shells expose a skip link, current location, and mobile navigation expansion. |
| Medium | Homepage | Competing messages and moving content obscured the introductory task. The new page leads with one example conversation and gives the demo, sign-in, pricing, and visit management clear entry points. The previous cookie panel stored its selections only in component state. The homepage now links directly to the privacy policy. |
| High | Workspace calendars | An API failure could display generated times as available. The dashboard now uses availability for the selected date and shows a retry action on failure. A saved request awaiting calendar reconciliation no longer displays as confirmed on the public receipt. |
| Medium | Workspace panels | At narrow widths, the toolbar could cover the navigation button. The toolbar now wraps, tables that overflow expose named keyboard scroll areas, and form controls expose their labels. Selected dashboard sections are stored in the URL. |
| Medium | Authentication and onboarding | Several forms had visually adjacent labels without programmatic associations. The updated forms pair those labels with their fields and the setup navigation identifies the current step. |

## Verification

- The production build, TypeScript checks, and all 26 frontend tests passed with Node 24.
- Headless Chromium, using the production build and mocked API responses, exercised 320px and desktop layouts, the skip link, mobile navigation, native dialog focus, text demo, voice connection cancellation and failure, booking conflicts and confirmation, rescheduling, and cancellation.
- Axe reported zero WCAG A/AA violations across 34 sampled public routes and dashboard sections at 320 CSS pixels. The scan covered the rendered test data and states.
- A second Chromium pass used the FastAPI application and an isolated local database. It booked, rescheduled, and cancelled a visit and checked that each change updated availability. It also exercised forced colors, keyboard scrolling, section restoration on reload, focus after navigation, and session recovery via the sign-in return path. Calendar and messaging ran in local/dry-run mode.
- Three backend tests passed for token generation, calendar availability and conflicts, and mocked WhatsApp/SMS delivery.
- The build reports a 638 kB minified LiveKit chunk. The page loads that chunk when a visitor starts a voice call. Real media performance and provider behavior still require a configured environment.

## Manual screen-reader and media checks

| Check | Observed result |
| --- | --- |
| Orca 51.2 with desktop Chromium | Keyboard navigation announced the skip link, main landmark, page and section headings, a dashboard table and column headers, booking radio groups, date parts, contact fields, and visit confirmation. The tenant dialog announced its title and returned focus to the launch button on Escape. |
| Demo announcements | Orca announced the connection failure and read the scripted receptionist reply after activation. The text demo now announces the reply without re-reading the selected question. |
| LiveKit Server 1.14 on loopback | The real FastAPI route minted the browser token. A scripted peer received browser microphone frames, sent audio frames the browser received over WebRTC, and published a transcript rendered by the page. Mute, unmute, end, server-initiated disconnect, and starting a new call after disconnection passed. Microphone input and the peer response were synthetic. |
| Staging LiveKit Cloud | The deployed voice demo connected to LiveKit Cloud, sent synthetic microphone audio, received WebRTC audio, transcribed the caller question and the receptionist reply, and ended cleanly. |
| Staging booking and visit management | Orca on desktop Chromium announced labelled date and contact fields, the confirmed booking, the rescheduled time, the cancellation dialog and the cancellation result. Escape restored focus to the cancellation button. The staging calendar and messaging ran in dry-run mode. |
| Staging mobile workspace navigation | Orca announced the menu control and the Calls destination. After the menu closed, focus stayed on the selected section heading. |
| Staging sign-in and admin | Orca form navigation announced Work Email and Password. Keyboard navigation reached the admin tenant section, and Orca heading navigation announced Tenants. |
| Staging demo | Orca announced the Start voice call control and read the sample receptionist reply after keyboard activation. |

The booking receipt no longer treats the API's channel dispatch flags as proof that the visitor received a message. Those flags can include a coordinator dispatch or a dry run. See the [staging integration checklist](./LIVE_INTEGRATION_CHECKLIST.md) for the evidence needed from each provider.

## Remaining release checks

- Check physical microphone behavior and permission denial against the staging voice demo. Verify Google Calendar event creation, movement, and cancellation. Verify both WhatsApp and SMS using a consenting test visitor and a test coordinator if the tenant sends both parties a message.
- Cross-check the tested flows with VoiceOver/Safari and NVDA/Firefox or Chromium. Include real browser zoom, speech announcements, focus visibility, and recovery from validation errors.
- Review data-dependent dashboard states with representative staging fixtures, particularly populated transcripts, integrations, payment history, and permission-specific controls.
- Review onboarding with first-time operators and public booking with actual visitors. Confirm that users understand what will happen before starting a call, launching the receptionist, or changing a visit.
- Confirm the deployment’s actual analytics, cookie, and call-recording behavior against the published privacy disclosures.

References include [WCAG 2.2 Focus Not Obscured](https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html), [WCAG 2.2 Target Size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html), and the [WAI-ARIA Modal Dialog Pattern](https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/).
