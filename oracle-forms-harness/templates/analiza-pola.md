# Analiza pola: <FORMATKA>.<BLOK>.<ITEM>

- Data / commit repo forms / commit repo db:
- Pytanie użytkownika:

## 1. Odpowiedź w skrócie
<2–5 zdań: skąd bierze się wartość i kiedy jest przeliczana>

## 2. Definicja pola
Typ, bazodanowe/kontrolne, kolumna i źródło bloku, formuła/summary/LOV/wartość początkowa – z `plik:linia`.

## 3. Łańcuch wyliczenia (w kolejności wykonania)
| # | Zdarzenie (trigger, poziom) | Co się dzieje | Wejścia | Dowód (`plik:linia`) |
|---|---|---|---|---|

## 4. Logika po stronie bazy
Dla każdego wywołanego podprogramu: sygnatura, algorytm krok po kroku, tabele/kolumny czytane i pisane,
stałe i parametry konfiguracyjne, wyjątki. Triggery tabelowe i widoki po drodze.

## 5. Wzór / pseudokod całości

## 6. Zależności wejściowe
Pola, globale, parametry, tabele – i skąd one same się biorą (albo odnośnik do osobnej analizy).

## 7. Niepotwierdzone / ryzyka
Wywołania dynamiczne, brakujące biblioteki, obiekty spoza repo, dziedziczenie z OLB, różnice środowiskowe.

## 8. Wnioski dla nowego kodu
Reguły biznesowe do odtworzenia (ponumerowane – numery trafią do komentarzy i testów).
