# iReceptionist UI clutter audit

| Screen | Element | Why it was in the way | Change |
| --- | --- | --- | --- |
| Workspace and admin | The same KPI strip above each section | Pushed the booking queue, settings and support work further down the page | Removed the workspace-wide strip. Platform totals appear on the admin overview. |
| Workspace and admin | Links back to the dashboard you were already using, duplicate Account links and a generic “API Connected” badge | Added navigation choices and implied the individual integrations had been checked | Grouped the sidebar by job, kept one Account link and left provider status in Integrations. |
| Workspace and admin | Booking, link copying and tenant creation actions on unrelated pages | Made an unrelated action look like the next step | Put booking and sharing on Schedule and tenant creation on Overview and Tenants. |
| Workspace and admin | Two notices for the same failed load | Repeated the problem and made recovery harder to find | Kept the page-level error with its retry action. |
| Schedule | Status and project filters over an empty queue | Offered filtering before there was anything to filter | Show filters when the queue contains bookings, including when filters return zero matches. |
| Setup | Agent Studio promoted in two places and a green completion message before saving | Competing actions obscured where to finish setup and suggested progress before the save succeeded | Kept one Studio link and made saving the primary action. |
| Agent Studio | A prefilled sample prompt and a timed sequence of progress steps | Asked users to erase example data and showed steps as finished before a real result arrived | Start with an empty prompt, offer examples on request and show a single pending status followed by the actual result. |
| Pricing | Four plan buttons that opened the same signup page, a “Popular” badge and repeated plan copy | Made the buttons look like different checkout choices and crowded out the price comparison | Kept one account action and put plan differences in the cards. |
| Public pages and forms | Repeated eyebrow headings and technical badges above straightforward page titles | Repeated information before the user reached the task | Use one plain-language page heading with help text where needed. |
| Sign-in | A Google sign-in button on deployments without Google OAuth | Offered an action that could only return an error | Show the method when the server reports it is configured. |
| Booking and visit lookup | Workspace URL syntax, a redundant “Visit Itinerary Lookup” heading and a “Book a new visit” link that led to workspace sign-in | Exposed routing details and sent visitors to the wrong place | Explain where the visitor gets a booking link and provide a direct reference lookup. |
| Missing page | “404 Not Found” above “Page not found,” followed by tenant routing terminology | Repeated the error and required users to understand the app’s structure | Use one heading, plain guidance and a home link. |

## Keep

Keep booking and delivery status, cancellation and rescheduling controls, form labels, current-page indicators, retry actions, policy links and provider diagnostics. Each helps users complete a task, understand its result or resolve a problem.
