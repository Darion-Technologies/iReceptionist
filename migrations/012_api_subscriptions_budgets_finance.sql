-- iReceptionist: Platform API/Vendor Subscriptions, Monthly Budgets & Finance Controls

CREATE TABLE IF NOT EXISTS api_vendor_subscriptions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vendor_name TEXT NOT NULL,
    service_category TEXT NOT NULL,
    plan_name TEXT NOT NULL DEFAULT '',
    billing_cycle TEXT NOT NULL DEFAULT 'monthly' CHECK (billing_cycle IN ('monthly', 'annual', 'usage_prepaid', 'pay_as_you_go')),
    currency TEXT NOT NULL DEFAULT 'INR' CHECK (currency IN ('INR', 'USD')),
    amount_original NUMERIC(12, 2) NOT NULL DEFAULT 0,
    fx_rate_to_inr NUMERIC(10, 4) NOT NULL DEFAULT 1.0,
    monthly_equivalent_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    credit_balance_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    low_credit_threshold_inr NUMERIC(12, 2) NOT NULL DEFAULT 0,
    next_renewal_date TEXT NOT NULL DEFAULT '',
    auto_renew BOOLEAN NOT NULL DEFAULT TRUE,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'trial', 'paused', 'cancelled')),
    owner_email TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_api_vendor_subs_status
    ON api_vendor_subscriptions (status, service_category);

CREATE TABLE IF NOT EXISTS finance_budgets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    budget_month TEXT NOT NULL,
    cost_category TEXT NOT NULL,
    budget_inr NUMERIC(12, 2) NOT NULL,
    warn_threshold_pct INTEGER NOT NULL DEFAULT 80,
    notes TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (budget_month, cost_category)
);

CREATE INDEX IF NOT EXISTS idx_finance_budgets_month
    ON finance_budgets (budget_month DESC, cost_category);

ALTER TABLE api_vendor_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE api_vendor_subscriptions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS platform_only_api_vendor_subscriptions ON api_vendor_subscriptions;
CREATE POLICY platform_only_api_vendor_subscriptions ON api_vendor_subscriptions
    USING (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*')
    WITH CHECK (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*');

ALTER TABLE finance_budgets ENABLE ROW LEVEL SECURITY;
ALTER TABLE finance_budgets FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS platform_only_finance_budgets ON finance_budgets;
CREATE POLICY platform_only_finance_budgets ON finance_budgets
    USING (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*')
    WITH CHECK (COALESCE(NULLIF(current_setting('app.current_client_id', true), ''), '*') = '*');

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'irecep_app') THEN
        GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO irecep_app;
    END IF;
EXCEPTION
    WHEN insufficient_privilege THEN
        NULL;
END
$$;
