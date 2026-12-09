-- Migration 002: link each sale's stock-out to its sale.
--
-- Why: reports used to tell sales apart from manual stock-outs by the reason text
-- "Item sold", which anyone can also type by hand. Now a sale's stock-out carries
-- sale_id, a real reference to the sale.
--
-- Run ONCE after 001 (Supabase SQL Editor: paste, then Run). It only adds a column,
-- an index and a check, fills in sale_id for existing sales, deletes nothing, runs as
-- one transaction (all or nothing) and is safe to run again.

BEGIN;

ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS sale_id UUID REFERENCES sales(id);
CREATE INDEX IF NOT EXISTS idx_stock_movements_sale_id ON stock_movements(sale_id);

-- Existing data: stock-outs written by a sale have reason 'Item sold', the sale's
-- receipt number as reference, and a product that is in that sale. Only rows matching
-- all three are linked, so a hand-typed "Item sold" stock-out stays a manual removal.
UPDATE stock_movements sm
SET sale_id = s.id
FROM sales s
WHERE sm.sale_id IS NULL
  AND sm.movement_type = 'STOCK_OUT'
  AND sm.reason = 'Item sold'
  AND sm.reference_code = s.receipt_number
  AND EXISTS (SELECT 1 FROM sale_items si WHERE si.sale_id = s.id AND si.product_id = sm.product_id);

-- Only stock-outs can belong to a sale.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'stock_movements_sale_link_check') THEN
        ALTER TABLE stock_movements
            ADD CONSTRAINT stock_movements_sale_link_check CHECK (sale_id IS NULL OR movement_type = 'STOCK_OUT');
    END IF;
END $$;

COMMIT;
