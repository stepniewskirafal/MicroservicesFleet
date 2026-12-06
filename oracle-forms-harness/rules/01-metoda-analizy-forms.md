# 01. Metoda analizy: skąd bierze się wartość pola w Oracle Forms

Cel: dla `FORMATKA.BLOK.ITEM` opisać kompletny łańcuch – co, kiedy i z czego wylicza wartość –
z dowodem `plik:linia` przy każdym kroku.

## Krok 0 – świeżość mapy
`work/map/index.json` musi istnieć i odpowiadać stanowi repo. W razie wątpliwości: `/forms-refresh`.

## Krok 1 – definicja pola (`work/map/forms/<FORM>/_summary.md`, `form.json`)
- Blok: `QueryDataSourceName` + `QueryDataSourceType` (Table / Procedure / FROM clause query / Transactional triggers),
  `WhereClause`, cele DML (`DMLDataName`, procedury Insert/Update/Delete/Lock).
- Item: `DatabaseItem`, `ColumnName` (puste = nazwa itemu), `CalculateMode` + `Formula` / `SummaryFunction`,
  `CopyValueFromItem`, `InitializeValue`, `SynchronizeWithItem`, `LovName`, `ItemType` (lista, checkbox, radio – mapowanie wartości!).
- UWAGA: eksport domyślny zawiera tylko właściwości nadpisane. Brak atrybutu = wartość domyślna albo
  odziedziczona (property class, object library – atrybuty `Parent*`). `DatabaseItem` domyślnie = Yes.
  Przy wątpliwościach poproś o eksport z `--dump-all`.

## Krok 2 – zapisy w kodzie
`formsmap.py trace` wskaże kandydatów. Sposoby zapisu wartości do itemu:
1. `:BLOK.ITEM := …` (także `:ITEM := …`, gdy nazwa unikalna w formatce)
2. `SELECT … INTO :BLOK.ITEM`, `FETCH … INTO`, `RETURNING … INTO`
3. `COPY(wartość, 'BLOK.ITEM')` – także z nazwą budowaną dynamicznie
4. argument OUT / IN OUT procedury (lokalnej, z PLL lub z bazy)
5. LOV (mapowanie kolumn), `DEFAULT_VALUE`, `DUPLICATE_ITEM/RECORD`, lista (`POPULATE_LIST`)
6. zapytanie bloku (kolumna bazy / kolumna widoku / procedura zwracająca REF CURSOR lub tabelę rekordów)
7. baza po DML: trigger tabelowy, wartość domyślna kolumny, kolumna wirtualna – widoczne w formatce po
   re-query albo gdy blok ma `DML Returning Value = Yes`

## Krok 3 – kiedy to się wykonuje (kolejność zdarzeń)
Opisz łańcuch chronologicznie. Typowe punkty:
- start: `PRE-FORM` → `WHEN-NEW-FORM-INSTANCE` (parametry, globale)
- nowy rekord: `WHEN-CREATE-RECORD`, `InitializeValue`
- zapytanie: `PRE-QUERY` → SELECT bloku → `POST-QUERY` (dla każdego wiersza; tu zwykle liczone są pola niebazodanowe)
- edycja: `WHEN-VALIDATE-ITEM`, `POST-CHANGE` (odpala się też przy pobraniu wiersza!), `WHEN-LIST-CHANGED`,
  `WHEN-CHECKBOX-CHANGED`, `KEY-NEXT-ITEM`, `POST-TEXT-ITEM`, `WHEN-VALIDATE-RECORD`
- formuły i summary: przeliczane automatycznie przy zmianie pól źródłowych
- zapis: `PRE-COMMIT` → `PRE-INSERT/UPDATE/DELETE` → DML (lub `ON-INSERT/UPDATE`) → `POST-INSERT/UPDATE` →
  `POST-FORMS-COMMIT` → COMMIT → `POST-DATABASE-COMMIT`
- poziomy: trigger itemu przesłania blokowy, blokowy – formatki; chyba że `Execution Hierarchy` = Before/After
  (wtedy wykonują się oba – sprawdź atrybut `ExecutionHierarchy`)
- `EXECUTE_TRIGGER('NAZWA')` i `DO_KEY` uruchamiają triggery pośrednio – szukaj po literale.

## Krok 4 – zejście do bazy
Dla każdego wywołania rozpoznanego w `repos/db`: przeczytaj ciało podprogramu, idź w głąb wywołań
(także prywatnych), aż do tabel, kolumn, stałych i tabel parametrów. Odnotuj przeciążenia – wybierz właściwe
po liczbie/nazwach argumentów. Sprawdź triggery na tabeli bloku oraz definicję widoku, jeśli blok czyta z widoku.

## Krok 5 – rekurencja po wejściach
Każde pole, `:GLOBAL`, `:PARAMETER` użyte po prawej stronie to kolejny cel analizy. Globale i parametry
przychodzą z innych formatek (`CALL_FORM/OPEN_FORM/NEW_FORM`, lista parametrów) – `trace GLOBAL.X` szuka we wszystkich.
Zatrzymaj się na: danych wpisywanych przez użytkownika, kolumnach tabel, stałych, konfiguracji.

## Ślepe plamy narzędzia – sprawdź ręcznie (grep w `work/map` i `repos/db`)
- `NAME_IN('…')`, `COPY` i nazwy itemów sklejane z łańcuchów; `:SYSTEM.CURSOR_ITEM/TRIGGER_ITEM` (kod generyczny w PLL)
- wywołania bez nawiasów (`recalc;`), `EXECUTE IMMEDIATE`, `FORMS_DDL`, `DBMS_SQL`
- biblioteki `.pll`, których nie udało się wyeksportować do `.pld`; biblioteki dołączone do bibliotek
- obiekty dziedziczone z `.olb` / formatek referencyjnych (kod jest w module-rodzicu)
- synonimy, db-linki, obiekty innych schematów, których nie ma w repo
- menu (`.mmb`), timery (`WHEN-TIMER-EXPIRED`), `WHEN-CUSTOM-ITEM-EVENT`, Java Beans
- statementy dzielone są po `;` – nietypowe formatowanie może dać fałszywy lub brakujący wynik

## Wynik
Raport według `templates/analiza-pola.md` zapisany w `analyses/`. Twierdzenia bez dowodu oznaczaj „NIEPOTWIERDZONE”.
