-- Migration 001: staff (users) with Telegram linking, and "who did it" tracking.
--
-- Run ONCE on the existing Supabase database (SQL Editor → paste → Run).
-- It only adds a table and columns; it does not change or delete existing data,
-- and it is safe to run again.

-- Staff who use the Telegram bot. The admin manages them on the Users page.
CREATE TABLE IF NOT EXISTS staff (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name VARCHAR(120) NOT NULL,
    phone VARCHAR(32),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    low_stock_alerts BOOLEAN NOT NULL DEFAULT FALSE,  -- receive low-stock messages in Telegram
    telegram_user_id BIGINT UNIQUE,                   -- set when the person opens their invite link
    telegram_username VARCHAR(64),
    invite_code VARCHAR(32) UNIQUE,                   -- one-time code inside the invite link
    linked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Who made each stock change / sale, and where (web or telegram).
-- staff_id is empty for changes made by the admin on the website.
ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS staff_id UUID REFERENCES staff(id) ON DELETE SET NULL;
ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS source VARCHAR(16) NOT NULL DEFAULT 'web';
ALTER TABLE sales ADD COLUMN IF NOT EXISTS staff_id UUID REFERENCES staff(id) ON DELETE SET NULL;
ALTER TABLE sales ADD COLUMN IF NOT EXISTS source VARCHAR(16) NOT NULL DEFAULT 'web';

CREATE INDEX IF NOT EXISTS idx_stock_movements_staff_id ON stock_movements(staff_id);
CREATE INDEX IF NOT EXISTS idx_sales_staff_id ON sales(staff_id);
