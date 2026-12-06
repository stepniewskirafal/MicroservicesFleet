# 03. SQL i wydajność (Oracle 21c)

## Zasada główna
Jeśli da się to zrobić jednym SQL-em – zrób to SQL-em. PL/SQL służy do sterowania, nie do iterowania po danych.
Pętla z SQL-em w środku (row-by-row) wymaga uzasadnienia.

## Operacje masowe
- Odczyt: `BULK COLLECT … LIMIT n` (100–1000) w pętli; kursorowa pętla `FOR` jest OK do samego czytania.
- Zapis: `FORALL` (+ `SAVE EXCEPTIONS` i obsługa `SQL%BULK_EXCEPTIONS`, ORA-24381) albo `INSERT … SELECT` / `MERGE`.
- `RETURNING … BULK COLLECT INTO` zamiast ponownego SELECT-u.
- Duże kolekcje jako parametry: `NOCOPY` (świadomie – przy wyjątku stan OUT jest nieokreślony).

## Funkcje w SQL
- Unikaj wołania PL/SQL z SQL (przełączanie kontekstu, brak spójności odczytu wewnątrz funkcji).
  Gdy trzeba: `PRAGMA UDF`, `DETERMINISTIC` (tylko gdy naprawdę), scalar subquery caching `(SELECT f(x) FROM dual)`,
  `RESULT_CACHE` dla rzadko zmienianych słowników.
- **SQL Macros (21c)**: `SQL_MACRO(SCALAR)` / `SQL_MACRO(TABLE)` – logika wielokrotnego użytku rozwijana do SQL-a,
  bez przełączania kontekstu. Dobre miejsce na reguły wyliczeń przenoszone z Forms, jeśli mają być używane w zapytaniach.
- Nie obkładaj kolumn funkcjami w `WHERE` (blokuje indeksy) – przekształcaj stronę z wartością.

## Jakość zapytań
- Zawsze bindy; jawna lista kolumn (nigdy `SELECT *` ani `INSERT` bez listy kolumn w kodzie produkcyjnym).
- Składnia ANSI JOIN; `EXISTS` zamiast `IN` przy podzapytaniach skorelowanych/z NULL-ami; `UNION ALL`, gdy duplikaty niemożliwe.
- Funkcje analityczne zamiast samo-złączeń; `FETCH FIRST n ROWS` do stronicowania; `LISTAGG … ON OVERFLOW`.
- Spójność i reguły danych wymuszają constrainty (PK/UK/FK/CHECK, NOT NULL), nie kod. Indeks pod każdy klucz obcy.
- Plan sprawdzaj realny: `DBMS_XPLAN.DISPLAY_CURSOR(format => 'ALLSTATS LAST')`. Hinty to ostateczność i mają komentarz.

## Przydatne elementy języka (wersja wprowadzenia)
- 21c: iteratory pętli `FOR` (`FOR i IN 1..n BY 2`, `VALUES OF`, `INDICES OF`, `PAIRS OF`, wiele zakresów, `WHEN`/`WHILE`),
  rozszerzone qualified expressions z iteratorami, natywny typ `JSON`, `JSON_TRANSFORM`, SQL Macros skalarne,
  `PRAGMA SUPPRESSES_WARNING_6009`.
- 18c: qualified expressions dla rekordów i tablic asocjacyjnych, `DBMS_SESSION.SLEEP`.
- 12.2: `ACCESSIBLE BY` na poziomie podprogramu, `PRAGMA DEPRECATE`, długie identyfikatory (128), `LISTAGG ON OVERFLOW`,
  `VALIDATE_CONVERSION`, `CAST … DEFAULT … ON CONVERSION ERROR`.
- 12.1: `PRAGMA UDF`, `WITH FUNCTION`, kolumny `IDENTITY`, `FETCH FIRST`, `DEFAULT ON NULL`.

Uwaga wdrożeniowa: 21c to wydanie „innovation” z krótkim wsparciem; funkcji specyficznych dla 21c używaj świadomie,
jeśli planowana jest migracja do 19c (część ich nie ma) lub 23ai.
