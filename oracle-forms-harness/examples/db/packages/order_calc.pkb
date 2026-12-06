CREATE OR REPLACE PACKAGE BODY order_calc IS

  FUNCTION vat_rate(p_customer_id IN NUMBER) RETURN NUMBER IS
    l_rate NUMBER;
  BEGIN
    SELECT t.rate INTO l_rate
      FROM customers c JOIN tax_rates t ON t.tax_code = c.tax_code
     WHERE c.customer_id = p_customer_id;
    RETURN l_rate;
  END vat_rate;

  FUNCTION gross_total(p_net IN NUMBER, p_discount_pct IN NUMBER, p_customer_id IN NUMBER) RETURN NUMBER IS
  BEGIN
    RETURN ROUND(p_net * (1 - NVL(p_discount_pct, 0) / 100) * (1 + vat_rate(p_customer_id)), 2);
  END gross_total;

END order_calc;
/
