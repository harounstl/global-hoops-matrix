from datetime import datetime, timedelta, timezone
import json
import os
import urllib.parse
import urllib.request

API_SPORTS_KEY = os.getenv("API_SPORTS_KEY", "").strip()
API_SPORTS_BASE = os.getenv("API_SPORTS_BASE", "https://v1.basketball.api-sports.io").rstrip("/")
CACHE_TTL_HOURS = int(os.getenv("REMARKS_CACHE_TTL_HOURS", "18"))


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_cache_table(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS remarks_cache (
            cache_key TEXT PRIMARY KEY,
            payload_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL
        )
        """
    )


def _read_cache(conn, cache_key: str):
    _ensure_cache_table(conn)
    row = conn.execute(
        "SELECT payload_json, fetched_at FROM remarks_cache WHERE cache_key = ?",
        (cache_key,),
    ).fetchone()
    if not row:
        return None
    try:
        fetched = datetime.fromisoformat(row["fetched_at"])
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        if _now_utc() - fetched <= timedelta(hours=CACHE_TTL_HOURS):
            return json.loads(row["payload_json"])
    except Exception:
        return None
    return None


def _write_cache(conn, cache_key: str, payload: dict):
    _ensure_cache_table(conn)
    conn.execute(
        """
        INSERT INTO remarks_cache (cache_key, payload_json, fetched_at)
        VALUES (?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            payload_json = excluded.payload_json,
            fetched_at = excluded.fetched_at
        """,
        (cache_key, json.dumps(payload), _now_utc().isoformat()),
    )


def _fetch_api_json(path: str, params: dict) -> dict | None:
    if not API_SPORTS_KEY:
        return None
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    url = f"{API_SPORTS_BASE}/{path.lstrip('/')}?{query}"
    req = urllib.request.Request(
        url,
        headers={"x-apisports-key": API_SPORTS_KEY, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _season_for_date(game_date: str | None) -> str:
    year = _now_utc().year
    month = _now_utc().month
    if game_date and len(game_date) >= 7:
        try:
            year = int(game_date[:4])
            month = int(game_date[5:7])
        except ValueError:
            pass
    start_year = year if month >= 8 else year - 1
    return f"{start_year}-{start_year + 1}"


def _fetch_team_record_summary(conn, league_id, team_id, game_date: str | None, allow_api: bool = False):
    if not team_id:
        return None
    season = _season_for_date(game_date)
    cache_key = f"team_rec:{league_id}:{team_id}:{season}"
    cached = _read_cache(conn, cache_key)
    if cached is not None:
        return cached

    # First derive from local FT games already in DB
    rows = conn.execute(
        """
        SELECT home_team_id, away_team_id, home_total, away_total
        FROM games
        WHERE status_short = 'FT'
          AND (home_team_id = ? OR away_team_id = ?)
          AND home_total IS NOT NULL AND away_total IS NOT NULL
        ORDER BY game_date DESC
        LIMIT 8
        """,
        (team_id, team_id),
    ).fetchall()

    if rows:
        pts_for = [r["home_total"] if r["home_team_id"] == team_id else r["away_total"] for r in rows]
        pts_ag = [r["away_total"] if r["home_team_id"] == team_id else r["home_total"] for r in rows]
        summary = {
            "source": "db_ft",
            "n": len(rows),
            "avg_for": round(sum(pts_for) / len(pts_for), 1),
            "avg_ag": round(sum(pts_ag) / len(pts_ag), 1),
        }
        _write_cache(conn, cache_key, summary)
        return summary

    if not allow_api or not API_SPORTS_KEY:
        return None

    data = _fetch_api_json("games", {"league": league_id, "season": season, "team": team_id})
    games = (data or {}).get("response") or []
    ft_games = [
        g for g in games
        if ((g.get("status") or {}).get("short") == "FT")
    ][-8:]
    if not ft_games:
        return None

    pts_for, pts_ag = [], []
    for g in ft_games:
        teams = g.get("teams") or {}
        scores = g.get("scores") or {}
        h_id = (teams.get("home") or {}).get("id")
        h_pts = (scores.get("home") or {}).get("total")
        a_pts = (scores.get("away") or {}).get("total")
        if h_pts is None or a_pts is None:
            continue
        if h_id == team_id:
            pts_for.append(h_pts)
            pts_ag.append(a_pts)
        else:
            pts_for.append(a_pts)
            pts_ag.append(h_pts)

    if not pts_for:
        return None

    summary = {
        "source": "api_ft",
        "n": len(pts_for),
        "avg_for": round(sum(pts_for) / len(pts_for), 1),
        "avg_ag": round(sum(pts_ag) / len(pts_ag), 1),
    }
    _write_cache(conn, cache_key, summary)
    return summary


def build_auto_remark(
    conn,
    row: dict,
    home_pot: str,
    away_pot: str,
    allow_api_lookup: bool = False,
) -> str:
    idx = float(row.get("matrix_index") or 0.0)
    p1 = float(row.get("prob_1") or 50.0)
    p2 = float(row.get("prob_2") or 50.0)
    ft_line = float(row.get("ft_line") or 0.0)
    h_n = int(row.get("home_last5_sample") or 0)
    a_n = int(row.get("away_last5_sample") or 0)
    h2h_n = int(row.get("h2h_sample") or 0)

    if idx >= 6.0 and p1 >= 60:
        tier = "STRONG_HOME"
        side_note = f"Home lean ({home_pot})"
    elif idx <= -6.0 and p2 >= 58:
        tier = "STRONG_AWAY"
        side_note = f"Away lean ({away_pot})"
    elif abs(idx) <= 2.0:
        tier = "BALANCED"
        side_note = f"Tight split (H:{home_pot} / A:{away_pot})"
    elif idx > 2.0:
        tier = "MOD_HOME"
        side_note = f"Mod Home ({home_pot})"
    else:
        tier = "MOD_AWAY"
        side_note = f"Mod Away ({away_pot})"

    sample_tag = "LIVE_4PLUS" if (h_n >= 4 and a_n >= 4) else f"SEED_{min(h_n, a_n)}of4"
    parts = [f"AUTO[{tier}/{sample_tag}]", f"IDX {idx:+.2f}", f"1:{p1:.0f}% 2:{p2:.0f}%", f"FT {ft_line:.1f}", side_note]

    if h2h_n > 0:
        parts.append(f"H2H:{h2h_n}")

    h_rec = _fetch_team_record_summary(
        conn, row.get("league_id"), row.get("home_team_id"), row.get("game_date"), allow_api=allow_api_lookup
    )
    a_rec = _fetch_team_record_summary(
        conn, row.get("league_id"), row.get("away_team_id"), row.get("game_date"), allow_api=allow_api_lookup
    )
    if h_rec and a_rec:
        parts.append(
            f"Form {h_rec['avg_for']}/{h_rec['avg_ag']} vs {a_rec['avg_for']}/{a_rec['avg_ag']} ({h_rec['source']})"
        )

    return " | ".join(parts)
