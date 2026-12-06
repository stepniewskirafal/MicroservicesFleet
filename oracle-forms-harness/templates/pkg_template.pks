CREATE OR REPLACE PACKAGE order_pricing AUTHID DEFINER IS
  /**
   * Wyliczanie wartości zamówienia.
   * Replikuje logikę: ORDERS.ORDERS.GROSS_TOTAL (analyses/ORDERS.ORDERS.GROSS_TOTAL.md).
   * Transakcje: pakiet nie wykonuje COMMIT/ROLLBACK – granice wyznacza wywołujący.
   */

  SUBTYPE t_amount IS NUMBER(14, 2);

  c_err_order_locked    CONSTANT PLS_INTEGER := -20101;
  c_err_order_not_found CONSTANT PLS_INTEGER := -20102;
  e_order_locked    EXCEPTION;
  e_order_not_found EXCEPTION;
  PRAGMA EXCEPTION_INIT(e_order_locked, -20101);
  PRAGMA EXCEPTION_INIT(e_order_not_found, -20102);

  /** Czyste obliczenie (bez SQL) – reguła R1 z raportu. */
  FUNCTION gross_total(
    p_net          IN t_amount,
    p_discount_pct IN NUMBER,
    p_vat_rate     IN NUMBER
  ) RETURN t_amount DETERMINISTIC;

  /**
   * Przelicza i zapisuje wartość brutto zamówienia.
   * Blokuje nagłówek zamówienia (czeka maks. p_lock_wait_s sekund).
   * @throws e_order_not_found, e_order_locked
   */
  PROCEDURE recalculate(
    p_order_id    IN ord_headers.order_id%TYPE,
    p_lock_wait_s IN PLS_INTEGER DEFAULT 5
  );
END order_pricing;
/
