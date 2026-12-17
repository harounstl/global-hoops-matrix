import os
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "hoops_matrix.db"
DATABASE_URL = os.getenv("https://gmrepginoqkynnwpqcnb.supabase.co", "").strip()


class _CursorWrapper:
    def __init__(self, cursor, is_postgres: bool):
        self._cursor = cursor
        self._is_postgres = is_postgres

    def _adapt_sql(self, sql: str) -> str:
        if not self._is_postgres:
            return sql
        adapted = sql.replace("?", "%s")
        adapted = adapted.replace("datetime('now')", "NOW()")
        return adapted

    def _adapt_params(self, params):
        if params is None:
            return None
        if isinstance(params, dict):
            return {k: (f"%({k})s" if False else v) for k, v in params.items()}
        return params

    def execute(self, sql: str, params=()):
        q = self._adapt_sql(sql)
        if self._is_postgres and isinstance(params, dict):
            # Convert :name placeholders to %(name)s for psycopg
            import re
            q = re.sub(r":([a-zA-Z0-9_]+)", r"%(\1)s", q)
        self._cursor.execute(q, params if params else ())
        return self

    def executemany(self, sql: str, seq_of_params):
        q = self._adapt_sql(sql)
        if self._is_postgres:
            import re
            q = re.sub(r":([a-zA-Z0-9_]+)", r"%(\1)s", q)
        self._cursor.executemany(q, seq_of_params)
        return self

    def fetchone(self):
        row = self._cursor.fetchone()
        if row is None or not self._is_postgres:
            return row
        cols = [d[0] for d in self._cursor.description]
        return dict(zip(cols, row))

    def fetchall(self):
        rows = self._cursor.fetchall()
        if not rows or not self._is_postgres:
            return rows
        cols = [d[0] for d in self._cursor.description]
        return [dict(zip(cols, r)) for r in rows]


class _ConnWrapper:
    def __init__(self, conn, is_postgres: bool):
        self._conn = conn
        self.is_postgres = is_postgres
        if not is_postgres:
            self._conn.row_factory = sqlite3.Row

    def cursor(self):
        return _CursorWrapper(self._conn.cursor(), self.is_postgres)

    def execute(self, sql: str, params=()):
        return self.cursor().execute(sql, params)

    def executemany(self, sql: str, seq_of_params):
        return self.cursor().executemany(sql, seq_of_params)

    def commit(self):
        self._conn.commit()

    def close(self):
        self._conn.close()


def get_conn():
    if DATABASE_URL:
        try:
            import psycopg
            conn = psycopg.connect(DATABASE_URL)
            return _ConnWrapper(conn, True)
        except ImportError:
            import psycopg2
            conn = psycopg2.connect(DATABASE_URL)
            return _ConnWrapper(conn, True)
    conn = sqlite3.connect(DB_PATH)
    return _ConnWrapper(conn, False)


def init_db():
    conn = get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS games (
            game_id INTEGER PRIMARY KEY,
            league_id INTEGER,
            league_name TEXT,
            country TEXT,
            season TEXT,
            game_date TEXT,
            status_short TEXT,
            status_long TEXT,
            home_team_id INTEGER,
            home_team_name TEXT,
            away_team_id INTEGER,
            away_team_name TEXT,
            home_q1 INTEGER,
            home_q2 INTEGER,
            home_q3 INTEGER,
            home_q4 INTEGER,
            home_ot INTEGER,
            home_total INTEGER,
            away_q1 INTEGER,
            away_q2 INTEGER,
            away_q3 INTEGER,
            away_q4 INTEGER,
            away_ot INTEGER,
            away_total INTEGER,
            updated_at TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            game_id INTEGER PRIMARY KEY,
            league_name TEXT,
            country TEXT,
            home_team TEXT,
            away_team TEXT,
            game_date TEXT,
            status_short TEXT,
            h1_home_proj REAL,
            h1_away_proj REAL,
            h1_total_proj REAL,
            h1_line REAL,
            h1_pick TEXT,
            h1_conf REAL,
            h1_available INTEGER,
            ft_home_proj REAL,
            ft_away_proj REAL,
            ft_total_proj REAL,
            ft_line REAL,
            ft_pick TEXT,
            ft_conf REAL,
            overall_conf REAL,
            matrix_index REAL,
            prob_1 INTEGER,
            prob_x INTEGER,
            prob_2 INTEGER,
            calc_form_home REAL,
            calc_form_away REAL,
            team_power_home REAL,
            team_power_away REAL,
            total_line_default REAL,
            home_line_default REAL,
            away_line_default REAL,
            h2h_sample INTEGER,
            home_last5_sample INTEGER,
            away_last5_sample INTEGER,
            rank_tier TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS prediction_ledger (
            game_id INTEGER PRIMARY KEY,
            game_date TEXT,
            league_name TEXT,
            country TEXT,
            home_team TEXT,
            away_team TEXT,
            h1_line REAL,
            h1_pick TEXT,
            h1_conf REAL,
            ft_line REAL,
            ft_pick TEXT,
            ft_conf REAL,
            matrix_index REAL,
            prob_1 INTEGER,
            prob_x INTEGER,
            prob_2 INTEGER,
            actual_h1_total INTEGER,
            actual_ft_total INTEGER,
            actual_home_total INTEGER,
            actual_away_total INTEGER,
            h1_result TEXT DEFAULT 'PENDING',
            ft_result TEXT DEFAULT 'PENDING',
            status_short TEXT DEFAULT 'NS',
            captured_at TEXT,
            settled_at TEXT
        )
    """)

    conn.commit()
    conn.close()
