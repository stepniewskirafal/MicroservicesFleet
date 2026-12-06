#!/usr/bin/env python3
"""formsmap - mapa Oracle Forms <-> PL/SQL dla pracy z Claude Code.

Podkomendy:
  export     .fmb/.mmb/.olb -> XML (frmf2xml), .pll -> .pld (frmcmp)   [wymaga instalacji Oracle Forms]
  build      XML + PLD + repo PL/SQL -> work/map (czytelne zrodla, index.json, MAP.md, edges.tsv)
  trace      FORM.BLOCK.ITEM | GLOBAL.NAZWA -> raport: skad bierze sie wartosc
  deps       FORM -> co wola, kto ja wola, biblioteki, obiekty bazy
  who-uses   PAKIET[.PROCEDURA] -> ktore formatki / jednostki tego uzywaja

Tylko biblioteka standardowa Pythona 3.8+. Analiza kodu jest heurystyczna (regexy,
nie parser PL/SQL): wynik to lista KANDYDATOW z plik:linia, ktore trzeba przeczytac.
"""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_CFG = {
    "forms_repo": "repos/forms",
    "plsql_repo": "repos/db",
    "xml_dir": "work/xml",
    "out_dir": "work/map",
    "forms_home": "",
    # wlasne procedury-opakowania otwierajace formatki, np. ["APP_NAV.OPEN", "OTWORZ_FORME"]
    "call_wrappers": [],
}

FORM_EXT = {".fmb": "fmb", ".mmb": "mmb", ".olb": "olb"}
PLSQL_EXT = {".sql", ".pks", ".pkb", ".pck", ".pls", ".plb", ".prc", ".fnc", ".trg",
             ".tps", ".tpb", ".vw", ".bdy", ".spc", ".pkg"}
CALL_BUILTINS = ["CALL_FORM", "OPEN_FORM", "NEW_FORM", "RUN_PRODUCT", "RUN_REPORT_OBJECT"]

# atrybuty itemu/bloku, ktore deklaratywnie wplywaja na wartosc
ITEM_VALUE_ATTRS = ["ItemType", "DataType", "DatabaseItem", "ColumnName", "QueryOnly",
                    "InsertAllowed", "UpdateAllowed", "CalculateMode", "Formula",
                    "SummaryFunction", "SummaryBlockName", "SummaryItemName",
                    "CopyValueFromItem", "InitializeValue", "SynchronizeWithItem",
                    "LovName", "ValidateFromList", "FormatMask", "Required"]
BLOCK_ATTRS = ["DatabaseBlock", "QueryDataSourceType", "QueryDataSourceName",
               "WhereClause", "OrderByClause", "DMLDataType", "DMLDataName",
               "InsertProcedureName", "UpdateProcedureName", "DeleteProcedureName",
               "LockProcedureName", "QueryAllowed", "InsertAllowed", "UpdateAllowed",
               "DeleteAllowed", "RecordsDisplayCount"]

NOT_CALLS = set("""
IF ELSIF WHILE FOR IN AND OR NOT EXISTS VALUES INTO SELECT FROM WHERE SET UPDATE INSERT DELETE
RETURN USING CURSOR LOOP THEN WHEN CASE ELSE BEGIN END EXIT RAISE OVER ON AS IS BY TABLE
CAST DECODE NVL NVL2 COALESCE TO_CHAR TO_DATE TO_NUMBER TO_TIMESTAMP TRUNC ROUND SUBSTR INSTR
LENGTH UPPER LOWER INITCAP TRIM LTRIM RTRIM LPAD RPAD REPLACE TRANSLATE ABS MOD CEIL FLOOR
POWER SQRT SIGN GREATEST LEAST ADD_MONTHS MONTHS_BETWEEN LAST_DAY NEXT_DAY SUM COUNT MIN MAX
AVG LISTAGG CHR ASCII VARCHAR2 VARCHAR NUMBER CHAR DATE NUMERIC INTEGER RAW TIMESTAMP
EXTRACT SYS_CONTEXT USERENV ROW_NUMBER RANK DENSE_RANK LAG LEAD REGEXP_LIKE REGEXP_SUBSTR
REGEXP_REPLACE REGEXP_INSTR SQLERRM BULK LIMIT MULTISET
MESSAGE NAME_IN COPY GO_BLOCK GO_ITEM GO_RECORD SET_ITEM_PROPERTY GET_ITEM_PROPERTY
SET_BLOCK_PROPERTY GET_BLOCK_PROPERTY SET_ITEM_INSTANCE_PROPERTY GET_ITEM_INSTANCE_PROPERTY
SET_WINDOW_PROPERTY GET_WINDOW_PROPERTY SET_CANVAS_PROPERTY SET_VIEW_PROPERTY
SET_RECORD_PROPERTY GET_RECORD_PROPERTY SET_APPLICATION_PROPERTY GET_APPLICATION_PROPERTY
SET_FORM_PROPERTY GET_FORM_PROPERTY SET_LOV_PROPERTY SET_ALERT_PROPERTY SHOW_ALERT SHOW_LOV
FIND_ITEM FIND_BLOCK FIND_ALERT FIND_LOV FIND_GROUP FIND_WINDOW FIND_CANVAS FIND_VIEW
FIND_TIMER FIND_FORM ID_NULL EXECUTE_TRIGGER DO_KEY POPULATE_GROUP POPULATE_GROUP_WITH_QUERY
CREATE_GROUP_FROM_QUERY DELETE_GROUP GET_GROUP_CHAR_CELL GET_GROUP_NUMBER_CELL
GET_GROUP_DATE_CELL GET_GROUP_ROW_COUNT CREATE_PARAMETER_LIST DESTROY_PARAMETER_LIST
ADD_PARAMETER GET_PARAMETER_LIST DELETE_PARAMETER SET_PARAMETER_ATTR DEFAULT_VALUE ERASE
SYNCHRONIZE CREATE_TIMER DELETE_TIMER SET_TIMER HIDE_VIEW SHOW_VIEW HIDE_WINDOW SHOW_WINDOW
COMMIT_FORM POST EXIT_FORM CLEAR_FORM CLEAR_BLOCK CLEAR_RECORD CLEAR_ITEM EXECUTE_QUERY
ENTER_QUERY FIRST_RECORD LAST_RECORD NEXT_RECORD PREVIOUS_RECORD NEXT_ITEM PREVIOUS_ITEM
NEXT_BLOCK PREVIOUS_BLOCK CREATE_RECORD DELETE_RECORD DUPLICATE_RECORD DUPLICATE_ITEM
LIST_VALUES FORM_SUCCESS FORM_FAILURE FORM_FATAL SET_MENU_ITEM_PROPERTY RAISE_APPLICATION_ERROR
WEB.SHOW_DOCUMENT HOST PAUSE BELL REDISPLAY VALIDATE
""".split()) | set(CALL_BUILTINS)

_TOKEN_RE = re.compile(r"'(?:[^']|'')*'|--[^\n]*|/\*.*?\*/", re.S)
_MEMBER_RE = re.compile(r"^\s*(PROCEDURE|FUNCTION)\s+\"?([A-Za-z][\w$#]*)\"?", re.I | re.M)
_CALL_RE = re.compile(r"(?<![\w.:$#'])([A-Z_][\w$#]*(?:\.[A-Z_][\w$#]*){0,2})\s*\(")
_BIND_RE = re.compile(r"(?<![\w:]):([A-Z_][\w$#]*)(?:\.([A-Z_][\w$#]*))?")
_CREATE_RE = re.compile(
    r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:(?:NON)?EDITIONABLE\s+)?(?:FORCE\s+)?"
    r"(PACKAGE\s+BODY|PACKAGE|PROCEDURE|FUNCTION|TRIGGER|TYPE\s+BODY|TYPE|MATERIALIZED\s+VIEW|VIEW)\s+"
    r"(\"?[\w$#]+\"?(?:\s*\.\s*\"?[\w$#]+\"?)?)", re.I)


# ----------------------------------------------------------------------------- narzedzia
def load_cfg(path):
    cfg = dict(DEFAULT_CFG)
    p = Path(path)
    if p.exists():
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    base = p.resolve().parent
    for k in ("forms_repo", "plsql_repo", "xml_dir", "out_dir"):
        cfg[k] = str((base / cfg[k]).resolve()) if not os.path.isabs(cfg[k]) else cfg[k]
    return cfg


def read_text(path):
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1250"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def safe(name):
    return re.sub(r"[^\w.\-]+", "_", name)


def strip_comments(text):
    """Usuwa komentarze, zachowuje literaly i numeracje linii."""
    def repl(m):
        t = m.group(0)
        return t if t.startswith("'") else "\n" * t.count("\n")
    return _TOKEN_RE.sub(repl, text)


def statements(text):
    """Zwraca (nr_linii, instrukcja) - podzial po ';' poza literalami."""
    code = strip_comments(text)
    start = 0
    for m in re.finditer(r"'(?:[^']|'')*'|;", code):
        if m.group(0) != ";":
            continue
        chunk = code[start:m.start()]
        lead = len(chunk) - len(chunk.lstrip())
        if chunk.strip():
            yield code.count("\n", 0, start + lead) + 1, chunk.strip()
        start = m.end()
    tail = code[start:]
    if tail.strip():
        lead = len(tail) - len(tail.lstrip())
        yield code.count("\n", 0, start + lead) + 1, tail.strip()


def no_strings(s):
    return re.sub(r"'(?:[^']|'')*'", "''", s)


def members_of(text):
    out = {}
    code = strip_comments(text)
    for m in _MEMBER_RE.finditer(code):
        out.setdefault(m.group(2).upper(), code.count("\n", 0, m.start(2)) + 1)
    return out


def calls_in(stmt_upper):
    seen = []
    for m in _CALL_RE.finditer(no_strings(stmt_upper)):
        n = m.group(1)
        if n not in NOT_CALLS and n.split(".")[-1] not in NOT_CALLS and n not in seen:
            seen.append(n)
    return seen


def oneline(s, width=220):
    s = " ".join(s.split())
    return s if len(s) <= width else s[:width] + " ..."


# ----------------------------------------------------------------------------- export
def find_tool(forms_home, names):
    cands = []
    for n in names:
        if forms_home:
            cands.append(Path(forms_home) / "bin" / n)
            cands.append(Path(forms_home) / n)
        w = shutil.which(n)
        if w:
            cands.append(Path(w))
    for c in cands:
        if c.exists():
            return str(c)
    return None


def cmd_export(cfg, args):
    src, dst = Path(cfg["forms_repo"]), Path(cfg["xml_dir"])
    home = cfg.get("forms_home") or os.environ.get("FORMS_HOME") or os.environ.get("ORACLE_HOME", "")
    f2x = find_tool(home, ["frmf2xml.bat", "frmf2xml.sh", "frmf2xml"])
    cmp_ = find_tool(home, ["frmcmp.exe", "frmcmp_batch.sh", "frmcmp.sh", "frmcmp_batch", "frmcmp"])
    if not f2x:
        sys.exit("Nie znaleziono frmf2xml. Ustaw forms_home w harness.json albo zmienna FORMS_HOME "
                 "(katalog instalacji Oracle Forms 10g+; narzedzie lezy w bin/).")
    ok = skipped = failed = 0
    for f in sorted(src.rglob("*")):
        ext = f.suffix.lower()
        if not f.is_file() or (ext not in FORM_EXT and ext != ".pll"):
            continue
        rel = f.relative_to(src).parent
        target = dst / rel / (f"{f.stem}_{FORM_EXT[ext]}.xml" if ext in FORM_EXT else f"{f.stem}.pld")
        if target.exists() and target.stat().st_mtime >= f.stat().st_mtime and not args.force:
            skipped += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:  # nie brudzimy repo z formatkami
            work = Path(tmp) / f.name
            shutil.copy2(f, work)
            if ext in FORM_EXT:
                cmd = [f2x, "OVERWRITE=YES"] + (["DUMP=ALL"] if args.dump_all else []) + [work.name]
                produced = Path(tmp) / target.name
            else:
                if not cmp_:
                    print(f"[POMINIETO] {f}: brak frmcmp (potrzebny do .pll -> .pld)")
                    failed += 1
                    continue
                produced = Path(tmp) / f"{f.stem}.pld"
                cmd = [cmp_, f"module={work.name}", "module_type=library", "script=yes",
                       "batch=yes", "logon=no", "window_state=minimize"]
                if os.environ.get("FORMS_USERID"):
                    cmd[5:6] = [f"userid={os.environ['FORMS_USERID']}"]
            r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, shell=(os.name == "nt"))
            if produced.exists():
                shutil.move(str(produced), target)
                ok += 1
                print(f"[OK] {f.relative_to(src)} -> {target}")
            else:
                failed += 1
                print(f"[BLAD] {f.relative_to(src)}: {oneline(r.stdout + r.stderr, 400)}")
    print(f"export: {ok} ok, {skipped} aktualnych (pominieto), {failed} bledow")
    return 1 if failed else 0


# ----------------------------------------------------------------------------- indeks PL/SQL
def index_plsql(repo):
    objects = {}
    repo = Path(repo)
    if not repo.exists():
        return objects
    for f in sorted(repo.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in PLSQL_EXT:
            continue
        text = strip_comments(read_text(f))
        creates = list(_CREATE_RE.finditer(text))
        for i, m in enumerate(creates):
            typ = " ".join(m.group(1).upper().split())
            full = re.sub(r"[\s\"]", "", m.group(2)).upper()
            schema, _, name = full.rpartition(".")
            end = creates[i + 1].start() if i + 1 < len(creates) else len(text)
            line = text.count("\n", 0, m.start()) + 1
            rel = str(f.relative_to(repo)).replace("\\", "/")
            obj = objects.setdefault(name, {"name": name, "schema": schema, "parts": {}, "members": {}})
            obj["parts"][typ] = f"{rel}:{line}"
            body = text[m.end():end]
            if typ in ("PACKAGE", "PACKAGE BODY", "TYPE BODY"):
                for mm in _MEMBER_RE.finditer(body):
                    ml = text.count("\n", 0, m.end() + mm.start(2)) + 1
                    slot = obj["members"].setdefault(mm.group(2).upper(), {})
                    slot.setdefault("body" if "BODY" in typ else "spec", f"{rel}:{ml}")
            elif typ == "TRIGGER":
                on = re.search(r"\bON\s+(\"?[\w$#]+\"?(?:\.\"?[\w$#]+\"?)?)", body[:600], re.I)
                if on:
                    obj["on_table"] = on.group(1).replace('"', "").upper().split(".")[-1]
    return objects


def resolve_db(name, db):
    """PKG.PROC | SCHEMA.PKG.PROC | PROC | SCHEMA.PROC -> opis lokalizacji albo None."""
    parts = name.upper().split(".")
    tries = []
    if len(parts) == 3:
        tries.append((parts[1], parts[2]))
    if len(parts) == 2:
        tries += [(parts[0], parts[1]), (parts[1], None)]
    if len(parts) == 1:
        tries.append((parts[0], None))
    for obj_name, member in tries:
        obj = db.get(obj_name)
        if not obj:
            continue
        if member:
            mem = obj["members"].get(member)
            if mem:
                return {"object": obj_name, "member": member,
                        "where": mem.get("body") or mem.get("spec"), "spec": mem.get("spec")}
        elif any(t in obj["parts"] for t in ("PROCEDURE", "FUNCTION")):
            return {"object": obj_name, "member": None,
                    "where": obj["parts"].get("PROCEDURE") or obj["parts"].get("FUNCTION")}
    return None


# ----------------------------------------------------------------------------- parsowanie XML
def ltag(el):
    return el.tag.rsplit("}", 1)[-1]


def code_attr(el, name):
    v = el.get(name) or ""
    if "&#" in v or "&amp;" in v or "&quot;" in v or "&lt;" in v:
        v = html.unescape(v)
    return v.replace("\r\n", "\n")


def parse_module(xml_path, out_root, wrappers):
    root = ET.parse(xml_path).getroot()
    mod = next((c for c in root if ltag(c) in ("FormModule", "MenuModule", "ObjectLibrary")), None)
    if mod is None:
        return None
    name = (mod.get("Name") or Path(xml_path).stem).upper()
    fdir = out_root / "forms" / safe(name)
    if fdir.exists():
        shutil.rmtree(fdir)
    form = {"name": name, "kind": ltag(mod), "source": str(xml_path), "dir": f"forms/{safe(name)}",
            "blocks": {}, "lovs": {}, "parameters": {}, "libraries": [], "inherits": [],
            "units": [], "form_calls": [], "db_calls": {}}

    def add_unit(kind, scope, uname, text, sub, ext=".pls"):
        fname = safe(uname if scope in (None, "") else f"{scope}__{uname}") + ext
        path = fdir / sub / fname
        n = 1
        while path.exists():  # ta sama nazwa w roznych zakresach (np. ObjectGroup)
            n += 1
            path = fdir / sub / (Path(fname).stem + f"~{n}" + ext)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.rstrip() + "\n", encoding="utf-8")
        form["units"].append({"kind": kind, "scope": scope or "", "name": uname,
                              "file": f"{form['dir']}/{sub}/{path.name}",
                              "members": members_of(text) if kind != "record_group" else {}})

    def walk(el, block=None, item=None):
        tag, nm = ltag(el), (el.get("Name") or "").upper()
        for a in ("ParentFilename", "ParentModule"):
            v = el.get(a)
            if v:
                ref = Path(v.replace("\\", "/")).stem.upper()
                if ref and ref != name and ref not in form["inherits"]:
                    form["inherits"].append(ref)
        if tag == "Block":
            block, item = nm, None
            form["blocks"][nm] = {"attrs": dict(el.attrib), "items": {}}
        elif tag == "Item" and block:
            item = nm
            form["blocks"][block]["items"][nm] = dict(el.attrib)
        elif tag == "Trigger":
            scope = f"{block}.{item}" if item else (block or "FORM")
            add_unit("trigger", scope, nm, code_attr(el, "TriggerText"), "triggers")
        elif tag == "ProgramUnit":
            add_unit("program_unit", "", nm, code_attr(el, "ProgramUnitText"), "program_units")
        elif tag == "MenuItem" and el.get("MenuItemCode"):
            add_unit("menu_item", "", nm, code_attr(el, "MenuItemCode"), "menu_items")
        elif tag == "RecordGroup":
            q = code_attr(el, "RecordGroupQuery")
            if q:
                add_unit("record_group", "", nm, q, "record_groups", ".sql")
        elif tag == "LOV":
            form["lovs"][nm] = {"record_group": (el.get("RecordGroupName") or "").upper(),
                                "returns": [(c.get("Name") or "", (c.get("ReturnItem") or "").upper())
                                            for c in el if ltag(c) == "LOVColumnMapping"]}
        elif tag == "AttachedLibrary":
            lib = Path((el.get("LibraryLocation") or nm).replace("\\", "/")).stem.upper() or nm
            if lib not in form["libraries"]:
                form["libraries"].append(lib)
        elif tag == "ModuleParameter":
            form["parameters"][nm] = dict(el.attrib)
        for c in el:
            walk(c, block, item)

    walk(mod)
    return form


def parse_pld(pld_path, out_root):
    name = Path(pld_path).stem.upper()
    fdir = out_root / "forms" / safe(name)
    if fdir.exists():
        shutil.rmtree(fdir)
    fdir.mkdir(parents=True)
    text = read_text(pld_path)
    (fdir / f"{safe(name)}.pld").write_text(text, encoding="utf-8")
    return {"name": name, "kind": "Library", "source": str(pld_path), "dir": f"forms/{safe(name)}",
            "blocks": {}, "lovs": {}, "parameters": {}, "libraries": [], "inherits": [],
            "units": [{"kind": "library", "scope": "", "name": name,
                       "file": f"forms/{safe(name)}/{safe(name)}.pld", "members": members_of(text)}],
            "form_calls": [], "db_calls": {}}


def scan_calls(form, out_root, db, wrappers):
    """Wypelnia form_calls (formatka->formatka) i db_calls (formatka->obiekt bazy)."""
    openers = CALL_BUILTINS + [w.upper() for w in wrappers]
    open_re = re.compile(r"(?<![\w.$#])(" + "|".join(re.escape(o) for o in openers) +
                         r")\s*\(\s*('(?:[^']|'')*'|[^,)]+)", re.I)
    local = set()
    for u in form["units"]:
        local.add(u["name"].upper())
        local.update(u["members"])
    for u in form["units"]:
        text = read_text(out_root / u["file"])
        for line, stmt in statements(text):
            up = stmt.upper()
            for m in open_re.finditer(stmt):
                arg = m.group(2).strip()
                if arg.startswith("'"):
                    target = Path(arg.strip("'").replace("\\", "/")).stem.upper()
                    form["form_calls"].append({"how": m.group(1).upper(), "target": target,
                                               "at": f"{u['file']}:{line}"})
                else:
                    form["form_calls"].append({"how": m.group(1).upper(), "target": None,
                                               "dynamic": oneline(arg, 80), "at": f"{u['file']}:{line}"})
            for c in calls_in(up):
                if c.split(".")[0] in local:
                    continue
                r = resolve_db(c, db)
                if r:
                    key = r["object"] + ("." + r["member"] if r["member"] else "")
                    form["db_calls"].setdefault(key, []).append(f"{u['file']}:{line}")


# ----------------------------------------------------------------------------- build
def cmd_build(cfg, args):
    xml_dir, out = Path(cfg["xml_dir"]), Path(cfg["out_dir"])
    out.mkdir(parents=True, exist_ok=True)
    db = index_plsql(cfg["plsql_repo"])
    forms, errors = {}, []
    for f in sorted(xml_dir.rglob("*")):
        try:
            if f.suffix.lower() == ".xml":
                fm = parse_module(f, out, cfg["call_wrappers"])
            elif f.suffix.lower() == ".pld":
                fm = parse_pld(f, out)
            else:
                continue
        except ET.ParseError as e:
            errors.append(f"{f}: {e}")
            continue
        if fm:
            if fm["name"] in forms:
                errors.append(f"duplikat nazwy modulu {fm['name']}: {f} (pominieto, pierwszy: {forms[fm['name']]['source']})")
                continue
            forms[fm["name"]] = fm
    for fm in forms.values():
        scan_calls(fm, out, db, cfg["call_wrappers"])
        (out / fm["dir"] / "form.json").write_text(json.dumps(fm, indent=1, ensure_ascii=False), encoding="utf-8")
        (out / fm["dir"] / "_summary.md").write_text(summary_md(fm, forms), encoding="utf-8")

    edges = []
    for fm in forms.values():
        for lib in fm["libraries"]:
            edges.append((fm["name"], "attaches", lib, ""))
        for p in fm["inherits"]:
            edges.append((fm["name"], "inherits", p, ""))
        for c in fm["form_calls"]:
            edges.append((fm["name"], c["how"].lower(), c["target"] or f"?{c.get('dynamic', '')}", c["at"]))
        for k, v in fm["db_calls"].items():
            edges.append((fm["name"], "db_call", k, v[0]))
        for bn, b in fm["blocks"].items():
            src = b["attrs"].get("QueryDataSourceName")
            if src:
                edges.append((fm["name"], "block_source", oneline(src, 60).upper(), bn))
    (out / "edges.tsv").write_text("from\trelation\tto\twhere\n" +
                                   "".join("\t".join(e) + "\n" for e in sorted(set(edges))), encoding="utf-8")
    index = {"forms": {n: {"kind": f["kind"], "dir": f["dir"], "libraries": f["libraries"]}
                       for n, f in forms.items()}, "db": db}
    (out / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False), encoding="utf-8")
    (out / "MAP.md").write_text(map_md(forms, edges), encoding="utf-8")
    print(f"build: {len(forms)} modulow Forms, {len(db)} obiektow PL/SQL, {len(set(edges))} powiazan -> {out}")
    for e in errors:
        print("[UWAGA]", e)
    return 0


def summary_md(fm, forms):
    L = [f"# {fm['name']} ({fm['kind']})", "", f"Zrodlo: `{fm['source']}`", ""]
    if fm["libraries"]:
        L.append("Biblioteki (PLL): " + ", ".join(fm["libraries"]))
    if fm["inherits"]:
        L.append("Dziedziczy z (OLB / formatki referencyjne): " + ", ".join(fm["inherits"]))
    if fm["parameters"]:
        L.append("Parametry: " + ", ".join(fm["parameters"]))
    if fm["form_calls"]:
        L += ["", "## Wywolania innych formatek"]
        L += [f"- {c['how']} -> {c['target'] or 'DYNAMICZNE: ' + c.get('dynamic', '')}  (`{c['at']}`)"
              for c in fm["form_calls"]]
    if fm["db_calls"]:
        L += ["", "## Wywolania obiektow bazy (rozpoznane w repo PL/SQL)"]
        L += [f"- {k}: {len(v)}x, np. `{v[0]}`" for k, v in sorted(fm["db_calls"].items())]
    for bn, b in fm["blocks"].items():
        a = b["attrs"]
        L += ["", f"## Blok {bn}",
              "Zrodlo danych: " + (f"`{a.get('QueryDataSourceName')}` ({a.get('QueryDataSourceType', 'Table')})"
                                   if a.get("QueryDataSourceName") else "brak / blok kontrolny")]
        for k in BLOCK_ATTRS:
            if a.get(k) and k not in ("QueryDataSourceName", "QueryDataSourceType"):
                L.append(f"- {k}: `{oneline(a[k])}`")
        L += ["", "| Item | Wlasciwosci istotne dla wartosci |", "|---|---|"]
        for iname, ia in b["items"].items():
            props = "; ".join(f"{k}={oneline(ia[k], 80)}" for k in ITEM_VALUE_ATTRS if ia.get(k))
            L.append("| " + iname + " | " + props.replace("|", "\\|") + " |")
    L += ["", "## Jednostki kodu"]
    L += [f"- [{u['kind']}] {u['scope'] + ' / ' if u['scope'] else ''}{u['name']} -> `{u['file']}`"
          for u in fm["units"]]
    return "\n".join(L) + "\n"


def map_md(forms, edges):
    called_by = {}
    for a, rel, b, _ in edges:
        if rel not in ("db_call", "block_source"):
            called_by.setdefault(b, set()).add(f"{a} ({rel})")
    L = ["# Mapa powiazan Oracle Forms", "",
         "Plik generowany przez `formsmap.py build` - nie edytowac recznie. Pelna lista krawedzi: `edges.tsv`.", ""]
    for n in sorted(forms):
        fm = forms[n]
        L.append(f"## {n} ({fm['kind']})")
        L.append(f"- szczegoly: `{fm['dir']}/_summary.md`")
        if fm["libraries"]:
            L.append("- biblioteki: " + ", ".join(fm["libraries"]))
        if fm["inherits"]:
            L.append("- dziedziczy z: " + ", ".join(fm["inherits"]))
        t = sorted({c["target"] or "DYNAMICZNE" for c in fm["form_calls"]})
        if t:
            L.append("- wola formatki: " + ", ".join(t))
        if n in called_by:
            L.append("- uzywana przez: " + ", ".join(sorted(called_by[n])))
        pk = sorted({k.split(".")[0] for k in fm["db_calls"]})
        if pk:
            L.append("- obiekty bazy: " + ", ".join(pk))
        src = sorted({b["attrs"]["QueryDataSourceName"].upper() for b in fm["blocks"].values()
                      if b["attrs"].get("QueryDataSourceName") and len(b["attrs"]["QueryDataSourceName"]) < 61})
        if src:
            L.append("- zrodla blokow: " + ", ".join(src))
        L.append("")
    missing = sorted(b for b in called_by if b not in forms and not b.startswith("?"))
    if missing:
        L += ["## Moduly wskazywane, ale nieobecne w eksporcie", ""] + [f"- {m}: {', '.join(sorted(called_by[m]))}" for m in missing]
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------------------- trace
class Tracer:
    def __init__(self, cfg, depth, show_reads):
        self.out = Path(cfg["out_dir"])
        idx = self.out / "index.json"
        if not idx.exists():
            sys.exit(f"Brak {idx} - najpierw uruchom: formsmap.py build")
        self.index = json.loads(idx.read_text(encoding="utf-8"))
        self.db = self.index["db"]
        self.depth, self.show_reads = depth, show_reads
        self.visited, self.L, self._forms, self._stmts = set(), [], {}, {}

    def form(self, name):
        if name not in self._forms:
            meta = self.index["forms"].get(name)
            self._forms[name] = json.loads((self.out / meta["dir"] / "form.json").read_text(encoding="utf-8")) if meta else None
        return self._forms[name]

    def stmts(self, unit):
        if unit["file"] not in self._stmts:
            self._stmts[unit["file"]] = [(ln, s, s.upper()) for ln, s in statements(read_text(self.out / unit["file"]))]
        return self._stmts[unit["file"]]

    def scope_forms(self, fm):
        """Formatka + dolaczone biblioteki (przechodnio przez index)."""
        res, todo = [], [fm["name"]]
        while todo:
            n = todo.pop(0)
            f = self.form(n)
            if f and f not in res:
                res.append(f)
                todo += f["libraries"]
        return res

    def resolve_call(self, name, fm):
        head, last = name.split(".")[0], name.split(".")[-1]
        for f in self.scope_forms(fm):
            for u in f["units"]:
                if u["kind"] in ("program_unit", "library"):
                    if u["name"].upper() == head or (len(name.split(".")) == 1 and head in u["members"]) \
                            or (u["kind"] == "library" and last in u["members"]):
                        line = u["members"].get(last, u["members"].get(head, 1))
                        where = "lokalnie" if f is fm else f"biblioteka {f['name']}"
                        return f"{where}: `{u['file']}:{line}`"
        r = resolve_db(name, self.db)
        if r:
            return f"baza: `{r['where']}`" + (f" (spec `{r['spec']}`)" if r.get("spec") and r["spec"] != r["where"] else "")
        return None

    def emit_writes(self, units_by_form, ref_re, str_re, fm_ctx, h):
        upstream, nwrites, reads = [], 0, []
        for f, u in units_by_form:
            for ln, s, up in self.stmts(u):
                has_ref = bool(ref_re.search(up))
                has_str = bool(str_re and str_re.search(up))
                if not (has_ref or has_str):
                    continue
                kind = None
                into = re.search(r"\bINTO\b(.*?)(?=\bFROM\b|\bUSING\b|\bVALUES\b|$)",
                                 re.sub(r"\b(INSERT|MERGE)\s+INTO\b", " ", up), re.S)
                if has_ref and re.search(ref_re.pattern + r"\s*:=", up):
                    kind = "PRZYPISANIE"
                elif has_ref and into and ref_re.search(into.group(1)):
                    kind = "SELECT/FETCH/RETURNING INTO"
                elif has_str and re.search(r"\bCOPY\s*\(", up):
                    kind = "COPY()"
                elif has_str:
                    kind = "ODWOLANIE PRZEZ NAZWE (NAME_IN/dynamiczne - sprawdz)"
                elif has_ref and ":=" not in up and re.match(r"^(?:.*\bTHEN\s+|.*\bELSE\s+|BEGIN\s+)?[A-Z_][\w$#.]*\s*\(", up, re.S):
                    kind = "ARGUMENT WYWOLANIA (mozliwy OUT - sprawdz sygnature)"
                m0 = ref_re.search(up) or str_re.search(up)
                loc = f"`{u['file']}:{ln + up[:m0.start()].count(chr(10))}`"
                tag = f"[{u['kind']}] {u['scope'] + ' / ' if u['scope'] else ''}{u['name']}"
                if f is not fm_ctx:
                    tag = f"{f['name']} :: {tag}"
                if not kind:
                    reads.append(f"- {loc} {tag}: `{oneline(s, 140)}`")
                    continue
                nwrites += 1
                self.L.append(f"- **{kind}** — {tag} — {loc}")
                self.L.append(f"  ```\n  {oneline(s, 600)}\n  ```")
                for c in calls_in(up):
                    r = self.resolve_call(c, f)
                    self.L.append(f"  - wywolanie `{c}` -> {r or 'NIEROZPOZNANE (built-in / biblioteka bez .pld / synonim / obiekt spoza repo)'}")
                if u["kind"] == "program_unit":
                    cre = re.compile(rf"(?<![\w.:$#']){re.escape(u['name'].upper())}(?![\w$#])")
                    callers = [f"`{o['file']}:{l2 + u2[:cre.search(u2).start()].count(chr(10))}`"
                               for o in f["units"] if o is not u and o["kind"] != "record_group"
                               for l2, _, u2 in self.stmts(o) if cre.search(no_strings(u2)) and cre.search(u2)]
                    self.L.append("  - ta jednostka jest wolana z (KIEDY liczy sie wartosc): " +
                                  (", ".join(callers[:15]) or "brak wywolan po nazwie w tej formatce"))
                for m in _BIND_RE.finditer(no_strings(up)):
                    a, b = m.group(1), m.group(2)
                    if ref_re.fullmatch(m.group(0)) or a == "SYSTEM":
                        continue
                    key = (f["name"], a, b)
                    if key not in upstream:
                        upstream.append(key)
        if not nwrites:
            self.L.append("- (brak zapisow w kodzie w tym zakresie)")
        if reads:
            self.L.append(f"\n{h} Odczyty / inne uzycia: {len(reads)}" + ("" if self.show_reads else " (pokaz: --reads)"))
            if self.show_reads:
                self.L += reads
        return upstream

    def trace_item(self, form_name, block, item, level):
        key = (form_name, block, item)
        h = "#" * min(level + 2, 6)
        if key in self.visited:
            return
        self.visited.add(key)
        fm = self.form(form_name)
        if not fm:
            self.L.append(f"\n{h} {form_name}.{block}.{item}\n- formatki {form_name} nie ma w indeksie")
            return
        if block is None:  # :ITEM bez bloku - rozwiaz po unikalnej nazwie
            owners = [b for b, bd in fm["blocks"].items() if item in bd["items"]]
            if len(owners) != 1:
                self.L.append(f"\n{h} :{item} w {form_name}\n- zmienna wiazana bez bloku; kandydaci: {owners or 'brak (zmienna lokalna SQL?)'}")
                return
            block = owners[0]
            if (form_name, block, item) in self.visited:
                return
            self.visited.add((form_name, block, item))
        self.L.append(f"\n{h} {form_name}.{block}.{item}")
        bd = fm["blocks"].get(block)
        ia = bd["items"].get(item) if bd else None
        if ia is None:
            self.L.append(f"- NIE ZNALEZIONO itemu w definicji formatki (sprawdz nazwe; bloki: {', '.join(fm['blocks'])})")
            return
        ba = bd["attrs"]
        self.L.append(f"\n{h}# 1. Definicja (z XML)")
        self.L.append("- item: " + "; ".join(f"{k}=`{oneline(v, 200)}`" for k, v in ia.items()
                                             if k in ITEM_VALUE_ATTRS or k in ("Name", "ParentName", "ParentFilename", "ParentModule")))
        src = ba.get("QueryDataSourceName")
        nondb = (ia.get("DatabaseItem", "true").lower() == "false" or ba.get("DatabaseBlock", "true").lower() == "false"
                 or not src or ia.get("ItemType", "").lower() in ("push button", "button"))
        if nondb:
            self.L.append("- item NIEBAZODANOWY (kontrolny): wartosc pochodzi wylacznie z wlasciwosci ponizej, kodu albo uzytkownika")
        else:
            col = (ia.get("ColumnName") or item).upper()
            self.L.append(f"- prawdopodobnie kolumna bazy: `{oneline(src, 120)}`.`{col}` "
                          f"(typ zrodla: {ba.get('QueryDataSourceType', 'Table - domyslny')}); WHERE bloku: `{oneline(ba.get('WhereClause', '-'))}`")
            tab = src.upper().split(".")[-1].strip()
            trg = [f"{o['name']} `{o['parts'].get('TRIGGER')}`" for o in self.db.values() if o.get("on_table") == tab]
            if trg:
                self.L.append("- triggery bazodanowe na tym obiekcie (moga zmieniac wartosc przy DML): " + ", ".join(trg))
            obj = self.db.get(tab)
            if obj:
                self.L.append("- definicja zrodla w repo PL/SQL: " + ", ".join(f"{t} `{w}`" for t, w in obj["parts"].items()))
            for k in ("InsertProcedureName", "UpdateProcedureName", "DMLDataName"):
                if ba.get(k):
                    self.L.append(f"- {k}: `{ba[k]}` -> {self.resolve_call(ba[k].upper(), fm) or 'nierozpoznane'}")
        decl = [k for k in ("Formula", "SummaryFunction", "CopyValueFromItem", "InitializeValue", "SynchronizeWithItem") if ia.get(k)]
        upstream = []
        if decl or ia.get("LovName"):
            self.L.append(f"\n{h}# 2. Zrodla deklaratywne")
        for k in decl:
            v = ia[k]
            self.L.append(f"- {k}: `{oneline(v, 300)}`")
            if k == "SummaryFunction":
                self.L.append(f"  - agregat po `{ia.get('SummaryBlockName', '?')}.{ia.get('SummaryItemName', '?')}`")
                if ia.get("SummaryItemName"):
                    upstream.append((form_name, (ia.get("SummaryBlockName") or block).upper(), ia["SummaryItemName"].upper()))
            for m in _BIND_RE.finditer(v.upper()):
                upstream.append((form_name, m.group(1), m.group(2)))
            if k in ("CopyValueFromItem", "SynchronizeWithItem") and ":" not in v:
                p = v.upper().split(".")
                upstream.append((form_name, p[0], p[1]) if len(p) == 2 else (form_name, p[0], None))
            if k == "Formula":
                for c in calls_in(v.upper()):
                    self.L.append(f"  - wywolanie `{c}` -> {self.resolve_call(c, fm) or 'NIEROZPOZNANE'}")
        for ln, lov in fm["lovs"].items():
            for colname, ret in lov["returns"]:
                if ret in (f"{block}.{item}", item):
                    rg = next((u["file"] for u in fm["units"] if u["kind"] == "record_group" and u["name"] == lov["record_group"]), None)
                    self.L.append(f"- LOV `{ln}` zwraca kolumne `{colname}` do tego itemu; record group `{lov['record_group']}`" +
                                  (f" -> `{rg}`" if rg else ""))
        unique = sum(item in b["items"] for b in fm["blocks"].values()) == 1
        alt = rf"(?<![\w:]):{re.escape(block)}\.{re.escape(item)}(?![\w.$#])"
        if unique:
            alt += rf"|(?<![\w:]):{re.escape(item)}(?![\w.$#])"
        ref_re = re.compile(f"(?:{alt})")
        str_re = re.compile(rf"'\s*{re.escape(block)}\.{re.escape(item)}\s*'")
        self.L.append(f"\n{h}# 3. Zapisy w kodzie (formatka + dolaczone biblioteki)")
        units = [(f, u) for f in self.scope_forms(fm) for u in f["units"] if u["kind"] != "record_group"]
        upstream += self.emit_writes(units, ref_re, str_re, fm, h + "#")
        self.follow(upstream, level, h)

    def trace_global(self, kind, name, level):
        key = ("*", kind, name)
        if key in self.visited:
            return
        self.visited.add(key)
        h = "#" * min(level + 2, 6)
        self.L.append(f"\n{h} :{kind}.{name} (szukane we WSZYSTKICH modulach)")
        ref_re = re.compile(rf"(?:(?<![\w:]):{kind}\.{re.escape(name)}(?![\w.$#]))")
        str_re = re.compile(rf"'\s*{kind}\.{re.escape(name)}\s*'")
        units = []
        for n in sorted(self.index["forms"]):
            f = self.form(n)
            units += [(f, u) for u in f["units"] if u["kind"] != "record_group"]
        upstream = self.emit_writes(units, ref_re, str_re, None, h + "#")
        self.follow(upstream, level, h)

    def trace_parameter(self, form_name, name, level):
        key = (form_name, "PARAMETER", name)
        if key in self.visited:
            return
        self.visited.add(key)
        h = "#" * min(level + 2, 6)
        fm = self.form(form_name)
        self.L.append(f"\n{h} :PARAMETER.{name} formatki {form_name}")
        p = (fm or {}).get("parameters", {}).get(name)
        if p:
            self.L.append("- definicja: " + "; ".join(f"{k}=`{v}`" for k, v in p.items()))
        self.L.append("- miejsca przekazania (ADD_PARAMETER z ta nazwa, wszystkie moduly):")
        pat, found = re.compile(rf"ADD_PARAMETER\s*\(.*'\s*{re.escape(name)}\s*'", re.S), 0
        for n in sorted(self.index["forms"]):
            f = self.form(n)
            for u in f["units"]:
                if u["kind"] == "record_group":
                    continue
                for ln, s, up in self.stmts(u):
                    if pat.search(up):
                        found += 1
                        self.L.append(f"  - {n} `{u['file']}:{ln}`: `{oneline(s, 200)}`")
        if not found:
            self.L.append("  - (brak - wartosc domyslna parametru albo przekazanie dynamiczne)")
        ref_re = re.compile(rf"(?:(?<![\w:]):PARAMETER\.{re.escape(name)}(?![\w.$#]))")
        if fm:
            self.L.append("- zapisy w samej formatce:")
            self.follow(self.emit_writes([(fm, u) for u in fm["units"] if u["kind"] != "record_group"],
                                         ref_re, None, fm, h + "#"), level, h)

    def follow(self, upstream, level, h):
        if not upstream:
            return
        names = [f":{a}.{b}" if b else f":{a}" for _, a, b in upstream]
        if level >= self.depth:
            self.L.append(f"\n{h}# Zalezy od (nie rozwijano - limit --depth {self.depth}): " + ", ".join(dict.fromkeys(names)))
            return
        self.L.append(f"\n{h}# Zalezy od: " + ", ".join(dict.fromkeys(names)))
        for fname, a, b in upstream:
            if a == "GLOBAL" and b:
                self.trace_global("GLOBAL", b, level + 1)
            elif a == "PARAMETER" and b:
                self.trace_parameter(fname, b, level + 1)
            elif b:
                self.trace_item(fname, a, b, level + 1)
            else:
                self.trace_item(fname, None, a, level + 1)


def cmd_trace(cfg, args):
    t = Tracer(cfg, args.depth, args.reads)
    parts = args.target.upper().lstrip(":").split(".")
    t.L.append(f"# Slad wartosci: {args.target.upper()}")
    t.L.append("\n> Raport heurystyczny (regexy). Kazde miejsce `plik:linia` trzeba przeczytac i potwierdzic; "
               "sciezki `forms/...` sa wzgledem katalogu mapy, sciezki `baza:` wzgledem repo PL/SQL.")
    if parts[0] == "GLOBAL" and len(parts) == 2:
        t.trace_global("GLOBAL", parts[1], 0)
    elif len(parts) == 3 and parts[1] == "PARAMETER":
        t.trace_parameter(parts[0], parts[2], 0)
    elif len(parts) == 3:
        t.trace_item(parts[0], parts[1], parts[2], 0)
    else:
        sys.exit("Cel: FORMATKA.BLOK.ITEM | FORMATKA.PARAMETER.NAZWA | GLOBAL.NAZWA")
    text = "\n".join(t.L) + "\n"
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"zapisano {args.output}")
    else:
        sys.stdout.write(text)
    return 0


# ----------------------------------------------------------------------------- deps / who-uses
def read_edges(cfg):
    p = Path(cfg["out_dir"]) / "edges.tsv"
    if not p.exists():
        sys.exit(f"Brak {p} - najpierw uruchom: formsmap.py build")
    return [l.split("\t") for l in p.read_text(encoding="utf-8").splitlines()[1:]]


def cmd_deps(cfg, args):
    n = args.form.upper()
    edges = read_edges(cfg)
    print(f"# {n}\n\n## Wychodzace")
    for a, rel, b, w in edges:
        if a == n:
            print(f"- {rel}: {b}  {w}")
    print("\n## Przychodzace (kto uzywa / wola)")
    for a, rel, b, w in edges:
        if b == n and rel not in ("db_call", "block_source"):
            print(f"- {a} ({rel})  {w}")
    return 0


def cmd_who_uses(cfg, args):
    n = args.name.upper()
    out = Path(cfg["out_dir"])
    idx = json.loads((out / "index.json").read_text(encoding="utf-8"))
    hits = 0
    for fn, meta in sorted(idx["forms"].items()):
        fm = json.loads((out / meta["dir"] / "form.json").read_text(encoding="utf-8"))
        for k, places in sorted(fm["db_calls"].items()):
            if k == n or k.split(".")[0] == n:
                for p in places:
                    hits += 1
                    print(f"{fn}\t{k}\t{p}")
        for bn, b in fm["blocks"].items():
            if (b["attrs"].get("QueryDataSourceName") or "").upper().split(".")[-1] == n:
                hits += 1
                print(f"{fn}\tzrodlo bloku {bn}\t{fm['dir']}/_summary.md")
    print(f"# {hits} trafien w Forms. Uzycia po stronie bazy sprawdz grepem w repo PL/SQL.", file=sys.stderr)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.environ.get("FORMSMAP_CONFIG", "harness.json"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("export")
    p.add_argument("--force", action="store_true", help="konwertuj takze pliki aktualne")
    p.add_argument("--dump-all", action="store_true", help="frmf2xml DUMP=ALL (takze wlasciwosci odziedziczone/domyslne)")
    sub.add_parser("build")
    p = sub.add_parser("trace")
    p.add_argument("target")
    p.add_argument("--depth", type=int, default=2)
    p.add_argument("--reads", action="store_true", help="pokaz takze odczyty")
    p.add_argument("-o", "--output")
    p = sub.add_parser("deps")
    p.add_argument("form")
    p = sub.add_parser("who-uses")
    p.add_argument("name")
    args = ap.parse_args()
    cfg = load_cfg(args.config)
    sys.exit({"export": cmd_export, "build": cmd_build, "trace": cmd_trace,
              "deps": cmd_deps, "who-uses": cmd_who_uses}[args.cmd](cfg, args))


if __name__ == "__main__":
    main()
