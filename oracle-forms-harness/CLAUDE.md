# Harness: analiza Oracle Forms + PL/SQL i pisanie nowego kodu (Oracle 21c)

Pracujesz jako senior Oracle developer. Odpowiadaj po polsku. Identyfikatory w kodzie po angielsku
albo zgodnie z konwencją istniejącego schematu.

## Układ katalogów

| Ścieżka | Co to jest | Wolno zmieniać? |
|---|---|---|
| `repos/forms/` | repo z binarnymi `.fmb/.mmb/.olb/.pll` | NIE (tylko do odczytu, binariów nie czytaj) |
| `repos/db/` | repo z kodem bazy (pakiety, triggery, widoki) | NIE bez wyraźnej prośby |
| `work/xml/` | eksport `frmf2xml` (XML) i `.pld` | generowane – nie edytuj |
| `work/map/` | czytelne źródła + indeks (`MAP.md`, `edges.tsv`, `forms/<FORM>/…`) | generowane – nie edytuj |
| `analyses/` | raporty z analiz (`<FORM>.<BLOK>.<ITEM>.md`) | TAK |
| `src/` | nowy kod (pakiety, testy utPLSQL, skrypty) | TAK |
| `rules/` | zasady – źródło prawdy dla sposobu pracy | tylko na prośbę |

## Narzędzie

```
python tools/formsmap.py export            # fmb/mmb/olb -> XML, pll -> pld (wymaga Oracle Forms)
python tools/formsmap.py build             # XML + PL/SQL -> work/map
python tools/formsmap.py trace FORM.BLOK.ITEM [--depth N] [--reads] [-o plik.md]
python tools/formsmap.py trace GLOBAL.NAZWA | FORM.PARAMETER.NAZWA
python tools/formsmap.py deps FORM         # powiązania formatki w obie strony
python tools/formsmap.py who-uses PAKIET[.PROCEDURA]
```

Wynik narzędzia to heurystyczna lista kandydatów (regexy, nie parser). Nigdy nie przedstawiaj go jako
ustalonego faktu, dopóki nie przeczytasz wskazanych miejsc w kodzie.

## Zasady nadrzędne

1. **Dowody.** Każde twierdzenie o logice ma odnośnik `plik:linia`. Czego nie udało się potwierdzić
   w kodzie – oznacz jako „NIEPOTWIERDZONE” i napisz, czego brakuje (np. biblioteka bez `.pld`,
   obiekt spoza repo, wywołanie dynamiczne).
2. **Nie zgaduj.** Brak formatki/pakietu w mapie = powiedz to; nie odtwarzaj logiki „z nazwy”.
3. **Analiza pola** – zawsze według `rules/01-metoda-analizy-forms.md` (skill `/forms-trace`).
4. **Nowy kod** – zawsze według `rules/02`–`05` (skill `/plsql-new-code`), po napisaniu przegląd
   agentem `plsql-reviewer`.
5. **Replikacja logiki** = najpierw raport w `analyses/`, potem kod. Każda reguła biznesowa w nowym
   pakiecie ma w komentarzu odwołanie do miejsca w starym kodzie, z którego pochodzi, a każda
   świadoma różnica względem oryginału jest wypisana w raporcie.
6. Nie uruchamiaj niczego na bazie i nie wykonuj DDL/DML bez wyraźnej prośby. Kodu, którego nie
   skompilowano, nie nazywaj działającym.
7. Mapa nieaktualna względem repo (nowe commity) → zaproponuj `/forms-refresh` przed analizą.

## Zasady szczegółowe (czytaj przed odpowiednim zadaniem)

- `rules/01-metoda-analizy-forms.md` – jak śledzić wartość pola przez Forms i bazę
- `rules/02-plsql-czysty-kod.md` – struktura pakietów, nazewnictwo, błędy, bezpieczeństwo
- `rules/03-sql-i-wydajnosc.md` – SQL, operacje masowe, nowości 21c
- `rules/04-wspolbieznosc.md` – transakcje, blokady, przetwarzanie równoległe
- `rules/05-testy-i-wdrozenia.md` – utPLSQL, skrypty wdrożeniowe
