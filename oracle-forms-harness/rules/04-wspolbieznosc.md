# 04. Współbieżność i przetwarzanie równoległe w Oracle 21c

## Model – najpierw fakty
- **W PL/SQL nie ma wątków.** Sesja wykonuje kod sekwencyjnie. „Wielowątkowość” w bazie to wiele sesji:
  joby schedulera, `DBMS_PARALLEL_EXECUTE`, równoległe wykonanie SQL, kolejki. Współbieżność to także
  (przede wszystkim) wielu użytkowników i procesów na tych samych wierszach.
- Oracle to MVCC: czytający nie blokują piszących i odwrotnie; SELECT widzi stan z chwili startu zapytania.
  Domyślna izolacja `READ COMMITTED`. `SERIALIZABLE` → gotowość na ORA-08177 i ponowienie całej transakcji.
- Blokady są wierszowe i trwają do końca transakcji. Nie ma eskalacji blokad.

## Transakcje
- **Granice transakcji wyznacza wywołujący.** Pakiety biblioteczne/API nie robią `COMMIT` ani `ROLLBACK`.
  Wyjątek: procesy wsadowe/joby – tam commit jest jawnie opisany w specyfikacji.
- Częściowe wycofanie: `SAVEPOINT` + `ROLLBACK TO`. Instrukcja SQL jest atomowa sama z siebie.
- `PRAGMA AUTONOMOUS_TRANSACTION` tylko do logowania/audytu. Nigdy do obchodzenia ORA-04091 (mutating table)
  ani do „podejrzenia” niezatwierdzonych danych – nie widzi ich i psuje spójność.
- Transakcje krótkie; żadnej interakcji z użytkownikiem ani wywołań zewnętrznych przy trzymanych blokadach.
- Nie rób commit w pętli po otwartym kursorze na modyfikowanej tabeli (ORA-01555) – przetwarzaj porcjami z restartem po kluczu.

## Typowe wyścigi i jak im zapobiegać
| Problem | Zła technika | Dobra technika |
|---|---|---|
| Lost update (odczyt → obliczenie → zapis) | `SELECT`, potem `UPDATE` | `SELECT … FOR UPDATE` przed obliczeniem (pesymistycznie) albo kolumna wersji / `ORA_ROWSCN` + `UPDATE … WHERE version = :old` i sprawdzenie `SQL%ROWCOUNT` (optymistycznie) |
| Unikalność / „czy już istnieje” | `SELECT COUNT(*)` i potem `INSERT` | constraint UNIQUE + obsługa `DUP_VAL_ON_INDEX`; `MERGE` też może dać ORA-00001 przy wyścigu |
| Limit/saldo liczone z wielu wierszy | suma w SELECT i INSERT | zablokuj wiersz-rodzica (`FOR UPDATE` na nagłówku/koncie) jako mutex, potem licz |
| Numeracja bez dziur | `MAX(id)+1` | sekwencja/IDENTITY (dziury są normalne); numeracja ciągła tylko z blokadą wiersza licznika |
| Jeden proces naraz | flaga w tabeli | `DBMS_LOCK.REQUEST` z `release_on_commit` lub blokada wiersza sterującego |
| Deadlock (ORA-00060) | blokowanie w dowolnej kolejności | stała kolejność blokad (np. rosnąco po PK), `ORDER BY` w `FOR UPDATE`; indeksy na FK |

- `FOR UPDATE` zawsze z polityką czekania: `NOWAIT` albo `WAIT n` (obsłuż ORA-00054 / ORA-30006). Bez tego sesja wisi bez końca.
  `FOR UPDATE OF tab.kolumna` przy joinach, żeby blokować tylko właściwą tabelę.
- `DBMS_LOCK.ALLOCATE_UNIQUE` wykonuje COMMIT – wołaj poza transakcją biznesową albo użyj `ALLOCATE_UNIQUE_AUTONOMOUS`.
- Ponawianie: tylko dla błędów przejściowych (ORA-00060, ORA-08177, ORA-00054), ograniczona liczba prób, cała jednostka pracy od nowa.

## Stan pakietu
- Zmienne pakietowe są per sesja, giną przy rekompilacji (ORA-04068) i mylą przy poolach połączeń. Unikaj.
  Dopuszczalne: stałe i cache tylko-do-odczytu. Dane współdzielone między sesjami → tabela, kontekst aplikacyjny, result cache.

## Zgodność z Forms (gdy nowy kod pracuje obok formatki na tych samych danych)
- Forms blokuje wiersz przy pierwszej zmianie pola (`SELECT … FOR UPDATE NOWAIT`, tryb Immediate) i porównuje wartości
  z pobranymi – stąd FRM-40654 „record has been updated by another user”. Nowy kod, który zmienia te wiersze w tle,
  będzie powodował te błędy u użytkowników albo czekał na ich blokady.
- Sprawdź w analizie: `LockingMode`, triggery `ON-LOCK`, procedury Lock bloku, oraz czy formatka robi `POST`/commit w nietypowych miejscach.
- Nowy kod: krótkie transakcje, `FOR UPDATE WAIT n` z czytelnym błędem, ta sama kolejność blokad co formatka (nagłówek → pozycje).

## Przetwarzanie równoległe – dobór mechanizmu
1. **Jeden duży SQL** → równoległość SQL: hint `PARALLEL`, dla DML `/*+ ENABLE_PARALLEL_DML */`. Uwaga: po równoległym DML
   tabela jest niedostępna w tej transakcji do commit (ORA-12838), a direct-path blokuje tabelę.
2. **Logika proceduralna na wielu wierszach** → `DBMS_PARALLEL_EXECUTE`: `CREATE_TASK`, podział
   (`CREATE_CHUNKS_BY_ROWID` / `_BY_NUMBER_COL` / `_BY_SQL`), `RUN_TASK(…, parallel_level => n)`, potem `TASK_STATUS`
   i `RESUME_TASK` dla nieudanych porcji. Każda porcja to osobna sesja i osobny commit → operacja porcji musi być
   idempotentna, a porcje rozłączne.
3. **Zadania w tle / harmonogram** → `DBMS_SCHEDULER` (nie `DBMS_JOB`). `CREATE_JOB` jest transakcyjny dopiero z commit;
   limituj równoległość przez job class / resource manager; nazwy jobów unikalne (`GENERATE_JOB_NAME`).
4. **Kolejka zadań, wielu konsumentów** → Advanced Queuing (`DBMS_AQ`; w 21c Transactional Event Queues) albo tabela-kolejka:
   ```sql
   CURSOR cur_work IS
     SELECT q.id FROM work_queue q WHERE q.status = 'NEW' ORDER BY q.id
     FOR UPDATE SKIP LOCKED;
   -- OPEN; FETCH cur_work BULK COLLECT INTO l_ids LIMIT 100; przetworzenie; zmiana statusu; CLOSE; COMMIT
   ```
   Wiersze są blokowane w chwili pobrania (FETCH), więc każdy worker dostaje inną porcję. Nie łącz `FOR UPDATE`
   z `FETCH FIRST`. `SKIP LOCKED` tylko do kolejek – nigdy do logiki biznesowej wymagającej kompletu wierszy.
5. **Transformacje strumieniowe** → funkcje potokowe `PIPELINED PARALLEL_ENABLE (PARTITION … BY HASH/RANGE/ANY)`.

Zasady wspólne dla wariantów 2–4:
- Koordynacja i wyniki przez tabele (status, liczniki, błędy per porcja), nie przez zmienne.
- Idempotencja i wznawialność: ponowne uruchomienie porcji nie dubluje skutków.
- Workery nie mogą konkurować o te same wiersze (rozłączny podział albo `SKIP LOCKED`).
- Stopień równoległości jest parametrem, nie stałą; więcej sesji ≠ szybciej (I/O, redo, blokady, `JOB_QUEUE_PROCESSES`).
- Błąd jednej porcji nie zatrzymuje pozostałych, ale jest zapisany z backtrace i widoczny w podsumowaniu.
- Testuj współbieżność realnie: dwie sesje, wymuszone przeploty (blokada w sesji A, akcja w B).
