BEGIN;
CREATE TABLE inventory (
    sku integer PRIMARY KEY CHECK (sku > 0),
    available integer NOT NULL CHECK (available >= 0)
);
CREATE TABLE reservations (
    request_id uuid PRIMARY KEY,
    sku integer NOT NULL REFERENCES inventory,
    quantity integer NOT NULL CHECK (quantity > 0),
    outcome text NOT NULL CHECK (outcome IN ('reserved', 'out_of_stock')),
    remaining integer NOT NULL CHECK (remaining >= 0)
);

-- One round trip from the HTTP adapter. VOLATILE uses a fresh snapshot for
-- each inner statement at READ COMMITTED, including the lookup after a wait.
CREATE FUNCTION reserve_stock(id uuid, item integer, qty integer)
RETURNS TABLE(result text, balance integer) LANGUAGE plpgsql VOLATILE AS $$
DECLARE
    prior reservations%ROWTYPE;
    left_in_stock integer;
    decision text;
BEGIN
    IF id IS NULL OR item IS NULL OR qty IS NULL OR item < 1 OR qty < 1 THEN
        RAISE EXCEPTION 'invalid reservation' USING ERRCODE = '22023';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended(id::text, 0));
    SELECT * INTO prior FROM reservations WHERE request_id = id;
    IF FOUND THEN
        IF prior.sku <> item OR prior.quantity <> qty THEN
            RETURN QUERY SELECT 'idempotency_conflict'::text, NULL::integer;
        ELSE
            RETURN QUERY SELECT prior.outcome, prior.remaining;
        END IF;
        RETURN;
    END IF;
    UPDATE inventory SET available = available - qty
      WHERE sku = item AND available >= qty RETURNING available INTO left_in_stock;
    IF FOUND THEN
        decision := 'reserved';
    ELSE
        SELECT available INTO left_in_stock FROM inventory WHERE sku = item FOR UPDATE;
        IF NOT FOUND THEN
            RETURN QUERY SELECT 'unknown_sku'::text, NULL::integer;
            RETURN;
        END IF;
        -- A restock or insert could have committed between the first update and the lock.
        IF left_in_stock >= qty THEN
            UPDATE inventory SET available = available - qty WHERE sku = item RETURNING available INTO left_in_stock;
            decision := 'reserved';
        ELSE
            decision := 'out_of_stock';
        END IF;
    END IF;
    INSERT INTO reservations VALUES (id, item, qty, decision, left_in_stock);
    RETURN QUERY SELECT decision, left_in_stock;
END;
$$;
COMMIT;
