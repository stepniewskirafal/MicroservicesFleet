# oracle-forms-harness

Zestaw do pracy z Claude Code na dwóch repozytoriach: **Oracle Forms** (binarne `.fmb/.mmb/.olb/.pll`)
i **kod bazy** (pakiety PL/SQL). Pozwala:

1. zamienić formatki na czytelny tekst (XML + osobne pliki z kodem triggerów i program units),
2. zbudować mapę powiązań formatka ↔ formatka ↔ biblioteka ↔ pakiet/tabela,
3. zapytać „jak wyliczana jest wartość pola X” i dostać łańcuch z dowodami `plik:linia`,
4. pisać nowy kod PL/SQL (replikacja/rozszerzenie logiki) według spisanych zasad dla Oracle 21c.

## Jak to działa

```
repos/forms/*.fmb ──frmf2xml──▶ work/xml/*_fmb.xml ─┐
repos/forms/*.pll ──frmcmp────▶ work/xml/*.pld     ─┼─ formsmap.py build ─▶ work/map/
repos/db/**/*.pks,pkb,sql ──────────────────────────┘      ├─ MAP.md, edges.tsv, index.json
                                                           └─ forms/<FORM>/_summary.md, triggers/*.pls,
                                                              program_units/*.pls, record_groups/*.sql
```

- **Konwersja FMB → XML** robi oficjalne narzędzie Oracle `frmf2xml` (Forms2XML, w `bin/` instalacji Forms 10g+;
  konwersja jest odwracalna przez `frmxml2f`). Biblioteki `.pll` zamienia na tekst `frmcmp … script=yes` (→ `.pld`).
  Nie da się tego zrobić bez instalacji Oracle Forms – format `.fmb` jest zamknięty.
- **`tools/formsmap.py`** (czysty Python 3.8+, bez zależności) tnie XML na małe pliki tekstowe, indeksuje repo PL/SQL
  i generuje mapę. Deterministyczne narzędzie znajduje kandydatów; Claude czyta wskazany kod i składa wyjaśnienie.
- **`CLAUDE.md` + `rules/` + `.claude/skills` + `.claude/agents`** – zasady pracy, które Claude Code ładuje automatycznie.

## Instalacja w pracy

1. Skopiuj ten katalog jako korzeń nowego projektu (własne repo git).
2. Sklonuj oba repozytoria do `repos/forms` i `repos/db` (albo wpisz ich ścieżki w `harness.json`).
3. W `harness.json` ustaw `forms_home` (katalog instalacji Forms) albo zmienną `FORMS_HOME`.
4. `python tools/formsmap.py export` – jeśli `.pll` wymaga logowania do bazy, ustaw zmienną `FORMS_USERID=user/haslo@db`
   (nie zapisuj jej w plikach).
5. `python tools/formsmap.py build`
6. Uruchom `claude` w tym katalogu.

`work/` jest w `.gitignore`. Warto jednak rozważyć commitowanie `work/xml` i `work/map` do osobnego repo –
dostajesz wtedy czytelne diffy zmian w formatkach.

## Codzienna praca

| Chcę… | Polecenie w Claude Code |
|---|---|
| odświeżyć mapę po zmianach w repo | `/forms-refresh` |
| wiedzieć, jak liczone jest pole | `/forms-trace ORDERS.ORDERS.GROSS_TOTAL` albo zwykłym zdaniem |
| zobaczyć powiązania formatki | „pokaż zależności formatki ORDERS” (`formsmap.py deps`) |
| sprawdzić, kogo dotknie zmiana pakietu | „kto używa ORDER_CALC” (`formsmap.py who-uses`) |
| napisać nowy pakiet na bazie analizy | `/plsql-new-code` + opis, co replikować/rozszerzyć |

Raporty trafiają do `analyses/`, nowy kod do `src/`.

## Wypróbowanie bez Forms

`examples/` zawiera syntetyczny przykład (dwie formatki, biblioteka, pakiet):

```
cd examples
python ../tools/formsmap.py build
python ../tools/formsmap.py trace ORDERS.ORDERS.GROSS_TOTAL --depth 3
```

## Ograniczenia – przeczytaj przed pierwszym użyciem

- Parser XML był testowany **tylko na syntetycznym przykładzie** napisanym na wzór wyjścia `frmf2xml`, nie na prawdziwych
  formatkach. Nazwy atrybutów (`TriggerText`, `ProgramUnitText`, `QueryDataSourceName`, `Formula`…) mogą się różnić
  między wersjami Forms – po pierwszym eksporcie porównaj jeden `_summary.md` z formatką w Form Builderze i w razie
  potrzeby popraw listy `ITEM_VALUE_ATTRS` / `BLOCK_ATTRS` na górze `formsmap.py`.
- Komenda `export` (wywołania `frmf2xml` i `frmcmp`) nie była uruchamiana – w środowisku, w którym powstał zestaw,
  nie ma Oracle Forms. Parametry mogą wymagać korekty pod Twoją wersję i system.
- Analiza kodu to regexy, nie parser PL/SQL: lista „ślepych plam” jest w `rules/01-metoda-analizy-forms.md`.
- Forms 6i i starsze nie mają `frmf2xml` – trzeba najpierw podnieść kopię formatek do nowszej wersji (`frmcmp upgrade=yes`)
  albo użyć JDAPI.
- Szablon pakietu w `templates/` nie był kompilowany na bazie.
