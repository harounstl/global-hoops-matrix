from datetime import datetime, timedelta, timezone
import json
import os
import urllib.parse
import urllib.request

API_SPORTS_KEY = os.getenv("API_SPORTS_KEY", "").strip()
API_SPORTS_BASE = os.getenv("API_SPORTS_BASE", "https://v1.basketball.api-sports.io").rstrip("/")
CACHE_TTL_HOURS = int(os.getenv("REMARKS_CACHE_TTL_HOURS", "18"))
MIN_LAST3_GAP_MARGIN = float(os.getenv("MIN_LAST3_GAP_MARGIN", "-8.0"))
MAX_MARKET_DISCOUNT = float(os.getenv("MAX_MARKET_DISCOUNT", "-4.0"))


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


def get_team_last3_record(conn, league_id, team_id, game_date: str | None, allow_api: bool = False) -> dict | None:
    if not team_id:
        return None
    season = _season_for_date(game_date)
    cache_key = f"team_l3:{league_id}:{team_id}:{season}"
    cached = _read_cache(conn, cache_key)
    if cached is not None:
        return cached

    rows = conn.execute(
        """
        SELECT home_team_id, away_team_id, home_total, away_total
        FROM games
        WHERE status_short = 'FT'
          AND game_date < ?
          AND (home_team_id = ? OR away_team_id = ?)
          AND home_total IS NOT NULL AND away_total IS NOT NULL
        ORDER BY game_date DESC
        LIMIT 3
        """,
        (game_date or "9999-12-31", team_id, team_id),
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
    games = [g for g in ((data or {}).get("response") or []) if (g.get("status") or {}).get("short") == "FT"][-3:]
    pts_for, pts_ag = [], []
    for g in games:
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


def _parse_line(pot_str: str | None) -> float | None:
    if not pot_str:
        return None
    parts = pot_str.replace("O", "", 1).strip().split()
    if not parts:
        return None
    try:
        return float(parts[0])
    except ValueError:
        return None


def evaluate_fixture_gate(
    conn,
    row: dict,
    home_pot: str,
    away_pot: str,
    allow_api_lookup: bool = False,
) -> dict:
    idx = float(row.get("matrix_index") or 0.0)
    p1 = float(row.get("prob_1") or 50.0)
    p2 = float(row.get("prob_2") or 50.0)
    ft_line = float(row.get("ft_line") or 0.0)
    market_line = row.get("market_line")
    market_line_val = float(market_line) if market_line is not None else None

    favor_home = idx >= 0
    target_pot = home_pot if favor_home else away_pot
    target_line = _parse_line(target_pot) or (ft_line / 2.0)
    fav_prob = p1 if favor_home else p2

    h_l3 = get_team_last3_record(conn, row.get("league_id"), row.get("home_team_id"), row.get("game_date"), allow_api_lookup)
    a_l3 = get_team_last3_record(conn, row.get("league_id"), row.get("away_team_id"), row.get("game_date"), allow_api_lookup)
    target_l3 = h_l3 if favor_home else a_l3

    reasons = []
    blocked = False

    market_tag = "NO_MKT"
    if market_line_val is not None:
        gap = round(market_line_val - target_line, 1)
        if gap <= MAX_MARKET_DISCOUNT:
            market_tag = f"MKT_DISCOUNT({gap:+.1f})"
            if fav_prob < 62:
                blocked = True
                reasons.append("market_discount_low_prob")
        elif gap >= 2.0:
            market_tag = f"MKT_ABOVE({gap:+.1f})"
        else:
            market_tag = f"MKT_ALIGNED({gap:+.1f})"

    l3_tag = "L3_NONE"
    if target_l3 and target_l3.get("n", 0) > 0:
        l3_avg = float(target_l3["avg_for"])
        l3_gap = round(l3_avg - target_line, 1)
        l3_tag = f"L3({l3_avg:.1f}/{target_l3['avg_ag']:.1f},gap={l3_gap:+.1f})"
        if l3_gap <= MIN_LAST3_GAP_MARGIN:
            blocked = True
            reasons.append("last3_below_target")
    elif market_line_val is None and fav_prob < 55:
        blocked = True
        reasons.append("no_l3_weak_edge")

    decision = "BLOCKED" if blocked else "KEEP"
    side_label = "HOME" if favor_home else "AWAY"
    tier = "STRONG_HOME" if (favor_home and idx >= 6.0 and p1 >= 60) else (
        "STRONG_AWAY" if (not favor_home and idx <= -6.0 and p2 >= 58) else "MATRIX_LEAN"
    )

    reason_str = ",".join(reasons) if reasons else "passed_gate"
    remark = (
        f"{decision}[{tier}/{side_label}] | IDX {idx:+.2f} | 1:{p1:.0f}% 2:{p2:.0f}% | "
        f"Target {target_pot} | {market_tag} | {l3_tag} | {reason_str}"
    )
    return {"blocked": blocked, "decision": decision, "remarks": remark}
