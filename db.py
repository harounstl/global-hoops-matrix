"""
SQLite (WAL mode) database helper for the Global Basketball Predictor.
Excludes USA, China, Brazil, Australia, Korea, and Japan.
Focuses predictions strictly on Halftime (H1) and Full-Time + OT Overs.
"""
import os
import sqlite3
from pathlib import Path

DB_PATH = os.getenv("DB_PATH", "basketball_tracker.db")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS games (
            game_id INTEGER PRIMARY KEY,
            league_id INTEGER,
            league_name TEXT NOT NULL,
            country TEXT,
            season TEXT,
            game_date TEXT NOT NULL,
            status_short TEXT,
            status_long TEXT,
            home_team_id INTEGER NOT NULL,
            home_team_name TEXT NOT NULL,
            away_team_id INTEGER NOT NULL,
            away_team_name TEXT NOT NULL,
            home_q1 INTEGER,
            home_q2 INTEGER,
            home_q3 INTEGER,
            home_q4 INTEGER,
            home_ot INTEGER DEFAULT 0,
            home_total INTEGER,
            away_q1 INTEGER,
            away_q2 INTEGER,
            away_q3 INTEGER,
            away_q4 INTEGER,
            away_ot INTEGER DEFAULT 0,
            away_total INTEGER,
            updated_at TEXT DEFAULT (datetime('now'))
        );

        CREATE INDEX IF NOT EXISTS idx_games_date ON games(game_date);
        CREATE INDEX IF NOT EXISTS idx_games_teams ON games(home_team_id, away_team_id);
        CREATE INDEX IF NOT EXISTS idx_games_status ON games(status_short);

        CREATE TABLE IF NOT EXISTS predictions (
            game_id INTEGER PRIMARY KEY,
            league_name TEXT NOT NULL,
            country TEXT,
            home_team TEXT NOT NULL,
            away_team TEXT NOT NULL,
            game_date TEXT NOT NULL,
            status_short TEXT,

            h1_home_proj REAL,
            h1_away_proj REAL,
            h1_total_proj REAL,
            h1_line REAL,
            h1_pick TEXT,
            h1_conf REAL,
            h1_available INTEGER DEFAULT 1,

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
            rank_tier TEXT,
            computed_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (game_id) REFERENCES games(game_id) ON DELETE CASCADE
        );
        """
    )

    # Ensure backward-compatible columns if upgrading an existing DB
    existing_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(predictions)").fetchall()
    }
    extra_cols = {
        "matrix_index": "REAL",
        "prob_1": "INTEGER",
        "prob_x": "INTEGER",
        "prob_2": "INTEGER",
        "calc_form_home": "REAL",
        "calc_form_away": "REAL",
        "team_power_home": "REAL",
        "team_power_away": "REAL",
        "total_line_default": "REAL",
        "home_line_default": "REAL",
        "away_line_default": "REAL",
    }
    for col, col_type in extra_cols.items():
        if col not in existing_cols:
            conn.execute(f"ALTER TABLE predictions ADD COLUMN {col} {col_type}")

    conn.commit()
    conn.close()


def upsert_game(g: dict) -> None:
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO games (
            game_id, league_id, league_name, country, season, game_date,
            status_short, status_long,
            home_team_id, home_team_name, away_team_id, away_team_name,
            home_q1, home_q2, home_q3, home_q4, home_ot, home_total,
            away_q1, away_q2, away_q3, away_q4, away_ot, away_total,
            updated_at
        ) VALUES (
            :game_id, :league_id, :league_name, :country, :season, :game_date,
            :status_short, :status_long,
            :home_team_id, :home_team_name, :away_team_id, :away_team_name,
            :home_q1, :home_q2, :home_q3, :home_q4, :home_ot, :home_total,
            :away_q1, :away_q2, :away_q3, :away_q4, :away_ot, :away_total,
            datetime('now')
        )
        ON CONFLICT(game_id) DO UPDATE SET
            status_short = excluded.status_short,
            status_long  = excluded.status_long,
            home_q1      = COALESCE(excluded.home_q1, games.home_q1),
            home_q2      = COALESCE(excluded.home_q2, games.home_q2),
            home_q3      = COALESCE(excluded.home_q3, games.home_q3),
            home_q4      = COALESCE(excluded.home_q4, games.home_q4),
            home_ot      = COALESCE(excluded.home_ot, games.home_ot),
            home_total   = COALESCE(excluded.home_total, games.home_total),
            away_q1      = COALESCE(excluded.away_q1, games.away_q1),
            away_q2      = COALESCE(excluded.away_q2, games.away_q2),
            away_q3      = COALESCE(excluded.away_q3, games.away_q3),
            away_q4      = COALESCE(excluded.away_q4, games.away_q4),
            away_ot      = COALESCE(excluded.away_ot, games.away_ot),
            away_total   = COALESCE(excluded.away_total, games.away_total),
            updated_at   = datetime('now');
        """,
        g,
    )
    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {Path(DB_PATH).resolve()}")
