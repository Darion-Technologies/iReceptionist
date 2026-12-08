DO $$
BEGIN
    ALTER TABLE public.tenant_subscriptions
        ADD COLUMN IF NOT EXISTS razorpay_event_created_at BIGINT NOT NULL DEFAULT 0;
    CREATE UNIQUE INDEX IF NOT EXISTS tenant_subscriptions_provider_identity
        ON public.tenant_subscriptions (razorpay_subscription_id)
        WHERE razorpay_subscription_id <> '';
    CREATE UNIQUE INDEX IF NOT EXISTS invoices_provider_payment
        ON public.invoices (razorpay_payment_id)
        WHERE razorpay_payment_id <> '';
END
$$;
