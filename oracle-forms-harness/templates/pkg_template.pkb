CREATE OR REPLACE PACKAGE BODY order_pricing IS

  e_resource_busy EXCEPTION;
  PRAGMA EXCEPTION_INIT(e_resource_busy, -54);     -- NOWAIT
  e_lock_timeout EXCEPTION;
  PRAGMA EXCEPTION_INIT(e_lock_timeout, -30006);   -- WAIT n

  FUNCTION gross_total(
    p_net          IN t_amount,
    p_discount_pct IN NUMBER,
    p_vat_rate     IN NUMBER
  ) RETURN t_amount DETERMINISTIC IS
  BEGIN
    -- R1; źródło: repos/db/packages/order_calc.pkb:14 (rabat przed VAT, brak rabatu = 0)
    RETURN ROUND(p_net * (1 - NVL(p_discount_pct, 0) / 100) * (1 + p_vat_rate), 2);
  END gross_total;

  -- Blokada nagłówka pełni rolę muteksu dla całego zamówienia (nagłówek -> pozycje: ta sama kolejność co w formatce).
  PROCEDURE lock_order(
    p_order_id    IN ord_headers.order_id%TYPE,
    p_lock_wait_s IN PLS_INTEGER
  ) IS
    l_dummy ord_headers.order_id%TYPE;
  BEGIN
    -- WAIT wymaga literału, stąd dynamiczny SQL; wartość liczbową wymusza typ PLS_INTEGER, id idzie bindem.
    EXECUTE IMMEDIATE
      'SELECT h.order_id FROM ord_headers h WHERE h.order_id = :id FOR UPDATE WAIT '
      || TO_CHAR(GREATEST(NVL(p_lock_wait_s, 0), 0))
      INTO l_dummy USING p_order_id;
  EXCEPTION
    WHEN NO_DATA_FOUND THEN
      RAISE_APPLICATION_ERROR(c_err_order_not_found, 'Brak zamówienia ' || p_order_id, TRUE);
    WHEN e_resource_busy OR e_lock_timeout THEN
      RAISE_APPLICATION_ERROR(c_err_order_locked, 'Zamówienie ' || p_order_id || ' jest edytowane przez inną sesję', TRUE);
  END lock_order;

  PROCEDURE recalculate(
    p_order_id    IN ord_headers.order_id%TYPE,
    p_lock_wait_s IN PLS_INTEGER DEFAULT 5
  ) IS
    l_net          t_amount;
    l_discount_pct customers.discount_pct%TYPE;
    l_vat_rate     tax_rates.rate%TYPE;
  BEGIN
    -- Najpierw blokada, dopiero potem odczyt danych do obliczeń (ochrona przed lost update).
    lock_order(p_order_id => p_order_id, p_lock_wait_s => p_lock_wait_s);

    -- R2; źródło: work/map/forms/ORDERS/_summary.md (NET_TOTAL = Sum(LINES.LINE_NET), LINE_NET = QTY * UNIT_PRICE)
    SELECT NVL(SUM(l.qty * l.unit_price), 0)
      INTO l_net
      FROM ord_lines l
     WHERE l.order_id = p_order_id;

    -- R3; źródło: work/map/forms/ORDERS/triggers/ORDERS__POST-QUERY.pls:3, repos/db/packages/order_calc.pkb:6
    SELECT c.discount_pct, t.rate
      INTO l_discount_pct, l_vat_rate
      FROM ord_headers h
      JOIN customers c ON c.customer_id = h.customer_id
      JOIN tax_rates t ON t.tax_code = c.tax_code
     WHERE h.order_id = p_order_id;

    UPDATE ord_headers h
       SET h.gross_total = gross_total(p_net => l_net, p_discount_pct => l_discount_pct, p_vat_rate => l_vat_rate)
     WHERE h.order_id = p_order_id;
  END recalculate;

END order_pricing;
/
