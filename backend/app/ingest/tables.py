"""CSV tables -> DuckDB.

Every uploaded CSV becomes one DuckDB table stored on disk (restart-safe).
The LLM never computes numbers itself: it writes SQL, DuckDB runs it, and the
exact SQL is shown to the user as the citation.
"""
import re
import threading
from pathlib import Path

import duckdb
import pandas as pd

from ..config import DUCKDB_PATH

_con = duckdb.connect(str(DUCKDB_PATH))
_lock = threading.Lock()


def _q(name: str) -> str:
    """Quote an identifier for DuckDB."""
    return '"' + name.replace('"', '""') + '"'


def table_name_for(filename: str) -> str:
    name = re.sub(r"\W+", "_", Path(filename).stem).strip("_").lower()
    if not name or name[0].isdigit():
        name = "t_" + name
    return name


def ingest_csv(path: Path, filename: str) -> tuple[str, int]:
    name = table_name_for(filename)
    p = str(path).replace("'", "''")
    with _lock:
        _con.execute(f"CREATE OR REPLACE TABLE {_q(name)} AS "
                     f"SELECT * FROM read_csv_auto('{p}', header = true, sample_size = -1)")
        rows = _con.execute(f"SELECT COUNT(*) FROM {_q(name)}").fetchone()[0]
    return name, rows


def drop_table(name: str) -> None:
    with _lock:
        _con.execute(f"DROP TABLE IF EXISTS {_q(name)}")


def list_tables() -> list[str]:
    with _lock:
        return [r[0] for r in _con.execute("SHOW TABLES").fetchall()]


# ------------------------------------------------------------ schema text
def _columns(table: str) -> list[tuple[str, str]]:
    return [(r[0], r[1]) for r in _con.execute(f"DESCRIBE {_q(table)}").fetchall()]


def columns_of(table: str) -> list[tuple[str, str]]:
    with _lock:
        return _columns(table)


def describe_tables() -> str:
    """Schema description for the LLM, generated from whatever tables exist."""
    with _lock:
        tables = [r[0] for r in _con.execute("SHOW TABLES").fetchall()]
        if not tables:
            return "No tables have been uploaded."
        cols = {t: _columns(t) for t in tables}
        parts = []
        for t in tables:
            n = _con.execute(f"SELECT COUNT(*) FROM {_q(t)}").fetchone()[0]
            lines = [f"### Table `{t}` ({n} rows)",
                     "Columns: " + ", ".join(f"{c} ({ty})" for c, ty in cols[t])]
            for c, ty in cols[t]:
                if ty == "VARCHAR":
                    k = _con.execute(f"SELECT COUNT(DISTINCT {_q(c)}) FROM {_q(t)}").fetchone()[0]
                    if 0 < k <= 15:
                        vals = [r[0] for r in _con.execute(
                            f"SELECT DISTINCT {_q(c)} FROM {_q(t)} WHERE {_q(c)} IS NOT NULL "
                            f"ORDER BY 1").fetchall()]
                        lines.append(f"- `{c}` values: " + ", ".join(repr(v) for v in vals))
                elif ty in ("DATE", "TIMESTAMP"):
                    lo, hi = _con.execute(
                        f"SELECT MIN({_q(c)}), MAX({_q(c)}) FROM {_q(t)}").fetchone()
                    lines.append(f"- `{c}` ranges from {lo} to {hi}")
            sample = _con.execute(f"SELECT * FROM {_q(t)} LIMIT 3").fetchdf()
            lines.append("Sample rows:\n" + sample.to_markdown(index=False))
            parts.append("\n".join(lines))

        # Join hints: a column name shared by two tables, pointing at the table where it is unique.
        hints = []
        for i, a in enumerate(tables):
            for b in tables[i + 1:]:
                shared = {c for c, _ in cols[a]} & {c for c, _ in cols[b]}
                for c in sorted(shared):
                    ua = _is_unique(a, c)
                    ub = _is_unique(b, c)
                    if ua and not ub:
                        hints.append(f"- `{b}.{c}` -> `{a}.{c}`")
                    elif ub and not ua:
                        hints.append(f"- `{a}.{c}` -> `{b}.{c}`")
                    else:
                        hints.append(f"- `{a}.{c}` <-> `{b}.{c}`")
    text = "\n\n".join(parts)
    if hints:
        text += "\n\n### Join keys (detected from shared column names)\n" + "\n".join(hints)
    return text


def _is_unique(table: str, col: str) -> bool:
    n, k = _con.execute(f"SELECT COUNT(*), COUNT(DISTINCT {_q(col)}) FROM {_q(table)}").fetchone()
    return n > 0 and n == k


# ------------------------------------------------------------- safe SQL
_FORBIDDEN = re.compile(
    r"\b(insert|update|delete|drop|create|alter|attach|detach|copy|export|import|install|load|"
    r"pragma|set|reset|call|vacuum|checkpoint|truncate|replace\s+into)\b"
    r"|\b(read_\w+|glob|sniff_csv|query_table)\s*\("
    r"|\b(from|join)\s+'", re.IGNORECASE)


class UnsafeQuery(ValueError):
    pass


def check_select(sql: str) -> str:
    q = sql.strip().rstrip(";").strip()
    no_strings = re.sub(r"'(?:[^']|'')*'", "''", q)
    if not re.match(r"(?is)^\s*(select|with)\b", q):
        raise UnsafeQuery("Only SELECT (or WITH ... SELECT) queries are allowed.")
    if ";" in no_strings:
        raise UnsafeQuery("Only one statement is allowed.")
    if _FORBIDDEN.search(no_strings):
        raise UnsafeQuery("The query uses a statement or function that is not allowed. "
                          "Query only the uploaded tables.")
    return q


def run_select(sql: str) -> tuple[str, pd.DataFrame]:
    q = check_select(sql)
    with _lock:
        df = _con.execute(q).fetchdf()
    return q, df


def tables_used(sql: str) -> list[str]:
    names = list_tables()
    return [t for t in names if re.search(rf'(?i)(?<![\w"]){re.escape(t)}(?![\w"])|"{re.escape(t)}"', sql)]
