-- Apply this on a database that already stored an older warehouse name.
-- Shop rows stay as they are. A practice shop can still be in Chennai.
-- Fresh databases already insert this name from seed.sql.

UPDATE dim_warehouse
SET warehouse_name = 'Mandi House'
WHERE warehouse_name IN ('Chennai warehouse', 'India warehouse');
