# 05. Testy i wdrożenia

## Testy (utPLSQL v3)
- Każdy pakiet z logiką ma pakiet testowy `test_<pakiet>` (`--%suite`, `--%test`, `--%beforeeach`); testy są
  niezależne i sprzątają po sobie (domyślny rollback utPLSQL – dlatego testowany kod nie może commitować).
- Jeden test = jedna reguła. Nazwa mówi o zachowaniu: `gross_total_applies_discount_before_vat`.
- Obowiązkowe przypadki: wartości graniczne, NULL w każdym opcjonalnym wejściu, brak danych, wiele wierszy,
  zaokrąglenia, oczekiwane wyjątki (`--%throws`).
- **Testy zgodności przy replikacji logiki z Forms**: dla każdej reguły z raportu `analyses/…` (sekcja 8) co najmniej
  jeden test z numerem reguły w opisie. Wartości oczekiwane pochodzą ze starego systemu (zrzut danych, wynik starej
  funkcji wywołanej na tych samych danych), a nie z nowej implementacji.
- Współbieżność: testy dwusesyjne opisane jako scenariusz ręczny lub przez `DBMS_SCHEDULER`; minimum to test
  zachowania przy zablokowanym wierszu (ORA-00054 / timeout).

## Wdrożenia
- Jeden obiekt = jeden plik (`.pks`, `.pkb`, osobno DDL tabel). Pliki pakietów są re-uruchamialne (`CREATE OR REPLACE`),
  zakończone `/`; skrypty DDL idempotentne albo wersjonowane (Liquibase/Flyway/kolejne numery).
- Skrypt instalacyjny: `WHENEVER SQLERROR EXIT FAILURE ROLLBACK`, kolejność: typy → tabele → specyfikacje → ciała → granty → testy.
- Po instalacji: zero obiektów `INVALID` (`USER_OBJECTS`), zero wpisów w `USER_ERRORS`, komplet testów zielony.
- Zmiana specyfikacji pakietu unieważnia zależności i stan sesji (ORA-04068) – na produkcji z działającymi sesjami
  Forms planuj okno albo rozważ Edition-Based Redefinition.
- Zmiana sygnatury używanej przez formatki wymaga rekompilacji `.fmx` – sprawdź `formsmap.py who-uses PAKIET` przed zmianą
  i preferuj dodawanie nowych podprogramów/przeciążeń zamiast zmiany istniejących.
