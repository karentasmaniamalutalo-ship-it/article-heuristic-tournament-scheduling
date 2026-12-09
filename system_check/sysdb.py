"""Run the deployed system's own backend code on a temporary SQLite database.

The deployed system stores its data in MySQL. Its queries are written in a SQLite-flavoured
dialect that db.MySQLConnection translates for MySQL, so they run on SQLite unchanged. This
module supplies a SQLite connection with the same interface as db.MySQLConnection, the
system's schema translated to SQLite, and a stub for the pymysql import (no MySQL server is
used). Nothing in the system's code is modified; only synthetic data is loaded.
"""
from __future__ import annotations
import re, sqlite3, sys, types

def load_backend(project_root: str):
    """Import the system's backend package from a copy of its repository."""
    if "pymysql" not in sys.modules:                      # imported by db.py; never called here
        stub = types.ModuleType("pymysql"); stub.cursors = types.ModuleType("pymysql.cursors")
        stub.connect = lambda **kw: (_ for _ in ()).throw(RuntimeError("MySQL is not used"))
        stub.err = types.SimpleNamespace(IntegrityError=sqlite3.IntegrityError)  # SQLite's own error
        sys.modules["pymysql"] = stub; sys.modules["pymysql.cursors"] = stub.cursors
    if project_root not in sys.path:
        sys.path.insert(0, project_root)
    from backend import db, scheduling, maintenance
    return db, scheduling, maintenance


def sqlite_ddl(mysql_ddl: str, split) -> list[str]:
    out = []
    for st in split(mysql_ddl):
        st = re.sub(r"\)\s*ENGINE=\w+[^;]*$", ")", st.strip())
        st = re.sub(r"(?i)\bINT\s+AUTO_INCREMENT\s+PRIMARY\s+KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", st)
        st = re.sub(r"(?i)\bBIGINT\s+AUTO_INCREMENT\s+PRIMARY\s+KEY", "INTEGER PRIMARY KEY AUTOINCREMENT", st)
        # MySQL inline index clauses: UNIQUE KEY name (cols) -> UNIQUE (cols); KEY/INDEX name (cols) -> dropped
        st = re.sub(r"(?i),\s*UNIQUE\s+(?:(?:KEY|INDEX)\s+)?`?\w+`?\s*\(", ", UNIQUE (", st)
        st = re.sub(r"(?i),\s*(?:KEY|INDEX)\s+(?:`?\w+`?\s*)?\([^)]*\)", "", st)
        st = re.sub(r"(?i)\bCONSTRAINT\s+`?\w+`?\s+UNIQUE\s*\(", "UNIQUE (", st)
        st = st.replace("`", '"')
        out.append(st)
    return out


class SQLiteCursor:
    def __init__(self, cursor, Row):
        self._c, self._Row = cursor, Row
        self.lastrowid = cursor.lastrowid
    def _cols(self):
        return [d[0] for d in (self._c.description or ())]
    def fetchone(self):
        v = self._c.fetchone()
        return None if v is None else self._Row(self._cols(), tuple(v))
    def fetchall(self):
        cols = self._cols()
        return [self._Row(cols, tuple(v)) for v in self._c.fetchall()]
    def __iter__(self):
        return iter(self.fetchall())
    def __getattr__(self, name):
        return getattr(self._c, name)


class SQLiteConnection:
    """Same interface as db.MySQLConnection, on sqlite3 (in memory)."""
    def __init__(self, db):
        self._db = db
        self._raw = sqlite3.connect(":memory:")
        self._raw.execute("PRAGMA foreign_keys=ON")
        self.blocks_written = False
    def execute(self, query, params=()):
        self.blocks_written = self.blocks_written or bool(self._db._BLOCK_WRITE.match(query))
        return SQLiteCursor(self._raw.execute(query, tuple(params)), self._db.Row)
    def executemany(self, query, seq):
        return SQLiteCursor(self._raw.executemany(query, list(seq)), self._db.Row)
    def executescript(self, script):
        for st in sqlite_ddl(script, self._db._split_statements):
            self._raw.execute(st)
        self._raw.commit()
    def commit(self):
        if self.blocks_written:
            self.blocks_written = False
            self._db.refuse_line_clashes(self)          # the system's own one-job-per-line check
        self._raw.commit()
    def rollback(self):
        self.blocks_written = False
        self._raw.rollback()
    def close(self):
        self._raw.close()


# Start-up steps of bootstrap.initialize_database() that only manage MySQL column types,
# collations, indexes and constraints through information_schema. They do not touch any table
# or column the scheduler reads, and have no SQLite equivalent, so they are skipped.
MYSQL_ONLY_STEPS = {"migrate_line_people", "migrate_big_quantities", "migrate_exact_usernames",
                    "migrate_line_shifts", "migrate_integrity_constraints"}


def _sqlite_catalogue():
    """information_schema is MySQL's: answer the two helpers that read it from SQLite's catalogue."""
    def table_columns(connection, table):
        return {r[1] for r in connection._raw.execute(f"PRAGMA table_info({table})")}

    def index_exists(connection, name):
        return bool(connection._raw.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name=?", (name,)).fetchone())
    for name, mod in list(sys.modules.items()):
        if name == "backend" or name.startswith("backend."):
            if hasattr(mod, "table_columns"):
                mod.table_columns = table_columns
            if hasattr(mod, "index_exists"):
                mod.index_exists = index_exists


def connect(db):
    """A fresh in-memory database, set up the way the system sets up its own at start-up:
    the schema, then every step of bootstrap.initialize_database() in its order, except the
    MySQL-only ones above. Run before any data is loaded, so the steps that seed reference
    data from products or lines (e.g. standard changeover times) find none and add nothing."""
    import inspect
    from backend import bootstrap
    _sqlite_catalogue()
    c = SQLiteConnection(db)
    c.executescript(db.SCHEMA_DDL)
    steps = re.findall(r"^\s{4}(\w+)\(connection\)", inspect.getsource(bootstrap.initialize_database), re.M)
    for step in steps:
        if step not in MYSQL_ONLY_STEPS:
            getattr(bootstrap, step)(c)
    c.commit()
    return c
