CREATE OR REPLACE PACKAGE order_calc AUTHID DEFINER IS
  FUNCTION gross_total(p_net IN NUMBER, p_discount_pct IN NUMBER, p_customer_id IN NUMBER) RETURN NUMBER;
END order_calc;
/
