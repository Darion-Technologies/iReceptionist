# `tech.darion.in` Cashfree Checkout Bridge

Upload these two static files to the root of your existing `tech.darion.in` site (leaving all landing pages untouched):

- `pay.html` → `https://tech.darion.in/pay.html`
- `pay-return.html` → `https://tech.darion.in/pay-return.html`

Then set these environment variables in your iReceptionist `.env` and restart `api`:

```env
PUBLIC_BASE_URL=https://ireceptionist.darion.in
CASHFREE_CHECKOUT_URL=https://tech.darion.in/pay.html
CASHFREE_RETURN_URL=https://tech.darion.in/pay-return.html
```

## Switching back once `ireceptionist.darion.in` is Approved

Clear both overrides in `.env` and restart `api` (no code changes required):

```env
CASHFREE_CHECKOUT_URL=
CASHFREE_RETURN_URL=
```
