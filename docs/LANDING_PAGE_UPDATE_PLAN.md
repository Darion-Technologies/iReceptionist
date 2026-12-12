# iReceptionist landing page update

## Audience and goal

Lead with appointment-based businesses, including clinics, real estate teams, and service businesses. Show how callers get answers, book appointments, or leave callback details. Use a general appointment in the homepage transcript and identify the existing browser demo as a real-estate example.

The current homepage shows a short example call and a three-step overview. This release adds product detail where buyers have practical questions about setup, caller experience, staff follow-up, and pricing. Keep the homepage public and preserve the role-aware entry to Sign in, Workspace, or Platform admin.

## Page structure and proposed copy

| Section | Content and behavior |
| --- | --- |
| Header | iReceptionist wordmark, Product and How it works anchors, Pricing, and the existing role-aware account link. Repeat the voice-demo action in the hero and closing section. |
| Hero | **Answer enquiries and book appointments by phone.** Supporting copy reads “Let callers ask about services, book appointments, or request callbacks in Indian English, Telugu, or Hindi.” Use **Try the voice demo** as the primary action and **See how it works** as the secondary action. Explain that the browser demo uses a microphone and offers a text example. |
| Example call | Show a four-turn transcript beside a labeled sample outcome. A caller asks for a Saturday appointment, gives a preferred time, and receives a confirmation. The companion panel shows the time in IST and appointment status. Use fictional data and label both the transcript and result as examples. Link to the existing demo for a live interaction. |
| What the product does | Use three short, distinct sections. **Answer common questions** shows a question about services and an answer drawn from approved business information. **Arrange appointments and callbacks** shows the available-slot path and a callback-request path when staff input is needed. **Give your team the details** shows a sanitized workspace view of a call transcript, follow-up lead, or scheduled visit. Each section describes the input, the outcome, and what staff do next. |
| Setup | Explain the working sequence in buyer language. Add service details and the questions your team can answer, choose languages and booking rules, test the receptionist in your browser, then confirm business-number routing and booking integrations before going live. Name the prerequisites and link to Contact for setup help. |
| Plans | Explain voice minutes, booking alerts, and extra-minute charges in plain English. Link **Compare plans** to `/pricing`. Feature the 14-day guided pilot only after confirming availability, inclusions, taxes, renewal terms, and checkout behavior against the billing catalog. |
| FAQ | Answer which languages the demo supports, how business-number setup works, how calendar and message integrations are enabled, what staff can review, and what happens when there is no available time. Link to Privacy for recording and transcript information. Keep each answer short and use native disclosure controls for longer answers. |
| Closing and footer | Repeat **Try the voice demo** and add **Talk to Darion Technologies** linking to `/contact`. Keep Manage a visit, Privacy, Terms, and Refunds available in the footer. |

## Visual and interaction direction

Use the current Season Mix display face for headlines and Matter for body copy and controls. Keep the existing white (`#FFFFFF`), pale gray (`#F4F5F8`), muted blue (`#E8EFFC`), deep navy (`#11115B`), and body text (`#1F1F1F`) palette. Reserve green for a labeled booking outcome.

On desktop, place the left-aligned headline and actions beside the transcript and resulting appointment. On mobile, stack the headline, actions, transcript, and outcome in that order. Use a single focused workspace preview with fictional records. Let the rest of the page read as short sections with clear headings, readable line lengths, and consistent spacing. Remove the ribbon behind the hero if it competes with the transcript.

Build the transcript in HTML. Keep the example usable without sound, JavaScript-driven animation, or microphone permission. Use visible focus, descriptive links, one page heading, ordered transcript turns with speaker labels, and status text that works without color. Test at 320px, tablet, and desktop widths, at 200% zoom, and with a screen reader. Mark passages in Telugu and Hindi with language attributes if examples in those languages are added.

## Claim and launch checks

| Claim or feature | Evidence needed before publication |
| --- | --- |
| Browser voice demo | The staging guide records a successful two-way LiveKit Cloud browser test. Recheck the public `/demo` link as a signed-out visitor, including permission denied, text fallback, and a short call in each language advertised on the page. |
| Business-number call answering or 24/7 availability | Validate inbound telephony routing and confirm supported operating hours. Keep the hero focused on the workflow until those checks pass. |
| Google Calendar booking | Verify create, reschedule, and cancel against a dedicated staging calendar before naming Google Calendar as ready for live use. |
| WhatsApp and SMS confirmations | Verify provider acceptance and handset delivery separately for each advertised channel. The existing staging checklist records dry-run messaging and no confirmed live delivery. |
| Workspace data and proof | Confirm available transcript, lead, and appointment fields. Use synthetic previews. Publish customer names, logos, outcomes, and service guarantees only with evidence and permission. |
| Plans and pilot | Compare public pricing with the billing source of truth and validate the contact or checkout path. Keep rupee prices and entitlements in one source if they appear in both places. |

## Release sequence

1. **Content and design.** Approve the positioning for appointment-based businesses, write the actual FAQ answers, and prepare the example call and sanitized workspace preview. Agree on which claims are cleared for the first release.
2. **Build.** Update the existing home route and shared public navigation. Reuse demo, pricing, contact, and legal routes. Add homepage-specific title and description metadata, with a brand-approved social preview if available.
3. **Verify on staging.** Check all signed-out and signed-in links, demo behavior, copy against the evidence above, accessible reading order, keyboard navigation, mobile layout, and load performance. Require the text example to remain readable when microphone access or the voice service is unavailable.
4. **Measure after launch.** Use existing privacy-approved analytics, if available, to compare homepage-to-demo clicks, demo starts, pricing visits, and contact or signup completions. Keep call content and personal details out of marketing analytics. Set targets after establishing a baseline.

## Repository references

- [Current landing page](../sarvam-ui/src/pages/LandingPage.tsx)
- [Public navigation and footer](../sarvam-ui/src/components/PublicChrome.tsx)
- [Voice demo](../sarvam-ui/src/pages/VoiceDemoPage.tsx)
- [Public pricing](../sarvam-ui/src/pages/CompliancePages.tsx) and [billing catalog](../src/ireceptionist/integrations/billing_storage.py)
- [Live integration checklist](LIVE_INTEGRATION_CHECKLIST.md)
