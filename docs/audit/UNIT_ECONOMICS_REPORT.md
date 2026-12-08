# Unit economics

The repository plans list monthly prices from ₹999 to ₹29,999. The following scenario uses listed monthly prices and assumes a 65% direct gross margin target. The maximum direct cost is 35% of list price, before tax, discounts, refunds, support overhead and acquisition cost.

| Plan | Monthly price | Customers for ₹50,000 average weekly revenue | Direct cost ceiling/customer/month |
| --- | ---: | ---: | ---: |
| Pilot | ₹999 | 217 | ₹349.65 |
| Starter | ₹4,999 | 44 | ₹1,749.65 |
| Growth | ₹12,999 | 17 | ₹4,549.65 |
| Enterprise | ₹29,999 | 8 | ₹10,499.65 |

Weekly conversion uses 52 weeks divided by 12 months and rounds customer counts upward. Gross profit is earned revenue minus direct provider and service cost. Contribution also deducts variable sales, payment and support costs. Break-even tenant count is fixed monthly costs divided by realized contribution per tenant, rounded up. Actual values cannot be derived from test invoices or fixed config rates. [Pricing source](../../src/ireceptionist/integrations/billing_storage.py#L52)

Pilot measurements needed include paid net revenue by plan, PSTN minutes and call failure rates, STT/LLM/TTS charges, messaging, DID and hosting bills, refunds, variable support and actual onboarding conversion. Keep cash collected, recognized revenue, recurring revenue, outstanding invoices and estimated opportunity value in separate ledger concepts. Actual gross margin and break-even remain unverified.
