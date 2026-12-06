# 02. PL/SQL – czysty kod, struktura, błędy, bezpieczeństwo (Oracle 21c)

## Struktura
- Cała logika w pakietach; brak samodzielnych procedur/funkcji. Jeden pakiet = jedna odpowiedzialność
  (np. `order_pricing`, nie `utils`). Specyfikacja to kontrakt: tylko to, co publiczne, z komentarzem
  opisującym cel, parametry, wyjątki i zachowanie transakcyjne.
- Warstwy: API (walidacja wejścia, kontrakt) → logika domenowa (czyste obliczenia, bez DML tam, gdzie to możliwe)
  → dostęp do danych. Obliczenia oddzielone od DML dają testowalność i możliwość porównania ze starą logiką.
- `AUTHID DEFINER` jawnie dla pakietów domenowych, `AUTHID CURRENT_USER` dla narzędziowych działających
  na obiektach wywołującego. Pakiety wewnętrzne zawężaj klauzulą `ACCESSIBLE BY (…)`.
- Podprogram robi jedną rzecz, mieści się na ekranie (~50 linii), maks. 3 poziomy zagnieżdżenia;
  wczesne wyjścia (`RETURN`, `CONTINUE`) zamiast piramid IF.
- Funkcja nie ma efektów ubocznych (żadnego DML, żadnych OUT). Coś zmienia stan → procedura.

## Nazewnictwo i typy
- Trzymaj się konwencji schematu, jeśli istnieje. Domyślnie: parametry `p_`, zmienne lokalne `l_`,
  stałe `c_`, zmienne pakietowe `g_` (unikać), kursory `cur_`, typy `t_…`/`…_t`, wyjątki `e_`.
- Typy kotwiczone: `tab.col%TYPE`, `tab%ROWTYPE`, `SUBTYPE` w specyfikacji dla pojęć domenowych.
- Zawsze tryb parametru (`IN`/`OUT`/`IN OUT`) i notacja nazwana przy >2 argumentach (`p_x => …`).
- Żadnych magicznych liczb/kodów w ciele – stałe w specyfikacji albo tabela konfiguracyjna.
- Aliasy tabel w każdym SQL i kwalifikowanie kolumn aliasem, a zmiennych nazwą podprogramu przy ryzyku
  kolizji (kolumna wygrywa z nazwą zmiennej w SQL – to klasyczny cichy błąd).
- `VARCHAR2(n CHAR)`, daty jako `DATE`/`TIMESTAMP` (nigdy tekst), pieniądze jako `NUMBER(p,s)` z jawnym `ROUND`.

## NULL i konwersje
- Trójwartościowa logika: `x = NULL` nigdy nie jest prawdą; `NOT IN` z NULL-em w liście nie zwraca nic;
  `''` to NULL. Każde porównanie pól opcjonalnych rozważ świadomie.
- Żadnych niejawnych konwersji: `TO_DATE/TO_CHAR/TO_NUMBER` zawsze z maską (i `NLS_NUMERIC_CHARACTERS`, gdy istotne).
  Przy replikacji logiki z Forms zwróć uwagę, że formatka mogła polegać na masce formatu itemu i ustawieniach NLS klienta.

## Błędy
- Łap tylko to, co umiesz obsłużyć. `WHEN OTHERS` wyłącznie na granicy (job, API) i zawsze: log + `RAISE`.
  Nigdy `WHEN OTHERS THEN NULL`.
- Błędy biznesowe: nazwane wyjątki z `PRAGMA EXCEPTION_INIT` i jeden rejestr kodów -20000..-20999
  (pakiet `…_errors`), `RAISE_APPLICATION_ERROR(kod, komunikat, TRUE)` – `TRUE` zachowuje stos.
- Diagnostyka: `DBMS_UTILITY.FORMAT_ERROR_STACK || FORMAT_ERROR_BACKTRACE` albo `UTL_CALL_STACK`.
- `SELECT INTO`: jawnie zdecyduj, co znaczy brak wiersza i wiele wierszy; nie maskuj `NO_DATA_FOUND`
  wartością domyślną bez powodu biznesowego. Uwaga: `NO_DATA_FOUND` w funkcji wołanej z SQL jest cicho
  zamieniany na NULL.
- Logowanie przez jeden pakiet (jedyne uzasadnione miejsce na `PRAGMA AUTONOMOUS_TRANSACTION`).
- Instrumentacja długich procesów: `DBMS_APPLICATION_INFO.SET_MODULE/SET_ACTION`.

## Bezpieczeństwo
- Statyczny SQL domyślnie. Dynamiczny tylko gdy konieczny: wartości wyłącznie przez bindy (`USING`),
  identyfikatory przez `DBMS_ASSERT` (`ENQUOTE_NAME`, `SQL_OBJECT_NAME`, `SIMPLE_SQL_NAME`).
- Najmniejsze uprawnienia: granty na pakiety API, nie na tabele. Bez haseł i danych wrażliwych w kodzie i logach.

## Kompilacja
- `ALTER SESSION SET PLSQL_WARNINGS = 'ENABLE:ALL'` – kod bez ostrzeżeń (wyjątki wyłączane jawnie i z komentarzem).
- Komentarz mówi „dlaczego”, nie „co”. Przy replikacji: `-- źródło: <plik:linia>` i numer reguły z raportu.
- Martwy kod usuwamy (historia jest w gicie), nie komentujemy.
