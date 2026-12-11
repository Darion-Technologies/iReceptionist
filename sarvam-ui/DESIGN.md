# iReceptionist Design System (`sarvam-ui`)

This document defines the visual tokens, typography, layout containers, table density, WCAG AA contrast standards, and modal/error-state patterns used across the iReceptionist web application.

---

## 1. Typography

| Role | CSS Token / Utility | Font Stack | Usage |
| :--- | :--- | :--- | :--- |
| **UI Sans** | `--font-matter` (`font-matter`, default body) | `"Matter", ui-sans-serif, system-ui, sans-serif` | Portal controls, forms, navigation, tables, body copy |
| **Display Serif** | `--font-display`, `--font-season-mix` (`font-display`, `font-season-mix`) | `"Season Mix", Georgia, serif` | Marketing headlines, modal display headings, confirmation banners |
| **Monospace / Eyebrows** | `--font-matter-semi-mono` (`font-matter-semi-mono`) | `"Matter Semi Mono", ui-monospace, monospace` | Uppercase micro-badges, section eyebrows, SLA/status pills |
| **Tabular / Code Mono** | `--font-matter-mono` (`font-matter-mono`, `font-mono`) | `"Matter Mono", ui-monospace, monospace` | Client IDs, phone numbers, UTRs, tool-call inspector, JSON config |

- Always apply `tabular-nums` to numeric KPIs, currency amounts (`₹`), slot timestamps, and table columns containing counts or percentages.
- Preserve `.type-*` utility classes (`type-display-sm`, `type-heading-3`, `type-heading-5`, `type-body-lg`, `type-body`, `type-caption`, `type-label`, `type-supporting`) defined in `src/index.css`.

---

## 2. Semantic Color & Surface Tokens (`src/index.css` `@theme`)

### Text Tokens
- `--color-tx`: `#1f1f1f` (primary body & headings)
- `--color-tx-secondary`: `#3d3d3d` (supporting descriptions, table sub-cells)
- `--color-tx-tertiary`: `#666666` (captions, timestamps, eyebrow labels)
- `--color-tx-inverse`: `#faf8f5` (text on dark backgrounds)
- `--color-tx-brand`: `#29211d`
- `--color-tx-accent`: `#c4733d`

### Marketing & Portal Surface Tokens
- `--color-sf`: `#fcfcfc`, `--color-sf-secondary`: `#f5f5f5`, `--color-st`: `#e6e6e6`, `--color-st-secondary`: `#f0f0f0`
- `--color-portal-bg`: `#f4f5f8` (portal & dashboard canvas background)
- `--color-portal-surface`: `#fafbfe` (table headers, nested panel headers, workspace cards)
- `--color-portal-border`: `#e4e6ef` (card & header dividers)
- `--color-portal-border-strong`: `#dcdfe9` (inputs, secondary buttons, modals)
- `--color-portal-subtle`: `#eef0f6` (subtle section dividers & progress tracks)
- `--color-brand-wordmark`: `#0b0b0d`, `--color-brand-mark`: `#131313`, `--color-brand-accent`: `#5162f6`

Avoid introducing raw ad-hoc hexes in shell or primitive components—reference semantic tokens (`bg-portal-bg`, `bg-portal-surface`, `border-portal-border`, `border-portal-border-strong`, `divide-portal-subtle`).

---

## 3. Accessible Button & Badge Contrast (WCAG AA `>= 4.5:1`)

White text (`text-white`) on `#556adc` (`sr-indigo-600`) or `#059669` (`emerald-600`) falls short of the 4.5:1 WCAG AA contrast ratio for normal UI text.

- **Primary Indigo CTA (`text-white`)**: Always use `bg-sr-indigo-700 hover:bg-sr-indigo-800` (`#4250d5` -> `#3333cc`, >= 6.4:1 contrast with white).
- **Success / Checkout CTA (`text-white`)**: Always use `bg-emerald-700 hover:bg-emerald-800` (>= 5.4:1 contrast with white).
- **Dark Slate CTA (`text-white`)**: `bg-sr-slate` (`#2a2c33`, > 13:1 contrast with white).
- **Secondary / Neutral Button**: `border border-portal-border-strong bg-white hover:bg-portal-bg text-tx`.
- **Destructive Action**: `border border-red-200 bg-white hover:bg-red-50 text-red-700` (or `bg-red-50 hover:bg-red-100`).

---

## 4. Layout Containers & Spacing Rhythm

| Surface | Width Rule | Padding / Rhythm |
| :--- | :--- | :--- |
| **Marketing Landing** | `w-[88%] md:w-10/12 2xl:max-w-width-mx` (`1400px`) | Vertical section gap `gap-20 md:gap-28` |
| **PortalShell** (Auth, Onboarding, Booking, Visit, Demo, Studio) | `w-[94%] max-w-[1440px]` | Sticky header `h-14`; main vertical padding `py-5`; hero header card `px-5 py-4 mb-5` |
| **DashboardShell** (Client & Admin Portals) | `248px` sticky left sidebar (`lg+`) + fluid main `max-w-[1600px]` | Top command bar `h-14`; body `p-4 md:p-6 space-y-5`; grid gap `gap-3.5` / `gap-4` |
| **Auth / Notice Cards** | `max-w-md` (`448px`) or `max-w-lg` (`512px`) | `rounded-2xl border border-portal-border bg-white p-6 md:p-8 space-y-5` |
| **Modals** | `max-w-md` (default) / `max-w-lg` | `rounded-xl border border-portal-border-strong bg-white p-5 shadow-2xl` |

---

## 5. Table Density & Responsiveness

- Always wrap `<table>` elements in `<div className="overflow-x-auto">` so wide operational tables scroll horizontally on narrow viewports without breaking page layout.
- Table headers: `border-b border-portal-border bg-portal-surface text-[10.5px] font-matter-semi-mono uppercase text-tx-tertiary`.
- Table cells: `text-xs`, compact vertical padding `py-2.5` or `py-3`, `divide-y divide-portal-subtle`, `hover:bg-portal-surface`.
- Action columns: `text-right whitespace-nowrap` with compact `px-2 py-1 rounded text-[11px]` controls.

---

## 6. Modal, Async State & Error-State Rules

1. **Modals (`src/components/ui/Modal.tsx`)**:
   - Must render with `role="dialog"`, `aria-modal="true"`, and `aria-labelledby` (or `aria-label`).
   - Must dismiss on `Escape` key press and backdrop click.
   - Must expose an accessible close button with `aria-label="Close"`.
2. **Error, Empty & Loading States (`src/components/ui/StateViews.tsx`, `src/components/ui/ErrorBoundary.tsx`)**:
   - Never swallow fetch errors silently (`catch(() => {})`) on user-facing panels. Render `<ErrorBanner message={...} onRetry={...} />`.
   - Use `<EmptyState />` for zero-row tables/lists with clear next-step guidance.
   - Use `<SkeletonBlock />` during route/suspense transitions and initial data loads.
   - Wrap workspace shells and router `<Routes>` in `<ErrorBoundary>` so unexpected render exceptions present a calm recovery screen with Retry/Reload actions.
3. **Mutation Guards**:
   - Every async submit/delete/action button must disable (`disabled={busy}`) during flight to prevent double-submissions, and catch errors into user-visible feedback (`ErrorBanner` or toast).
4. **Safe Navigation & URLs**:
   - Use `sanitizeNextPath` for `?next=` post-auth redirects (rejecting `//`, `/\`, `http:`, `javascript:`).
   - Use `safeHref` for dynamic external/API-returned links (allowing only `/`, `https:`, `http:`, `upi:`).
   - Use `<SmartLink>` for all internal SPA routes instead of raw `<a href="/...">`.
