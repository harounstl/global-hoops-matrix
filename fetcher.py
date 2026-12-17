"""
Real-time & scheduled data fetcher for API-SPORTS Basketball v1.
Accepts all basketball leagues except:
  - USA (NBA, WNBA, NBA G League, NCAA, etc.)
  - China (CBA, WCBA)
  - Brazil (NBB)
  - Australia (NBL)
  - Korea (KBL, WKBL)
  - Japan (B.League)
Falls back cleanly to offline mock data if API_SPORTS_KEY is missing,
USE_MOCK_DATA=true, or quota/network errors occur.
"""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from dotenv import load_dotenv

from db import init_db, upsert_game
from mock_data import generate_mock_games

load_dotenv()

EAT_TZ = ZoneInfo("Africa/Dar_es_Salaam")
API_BASE = "https://v1.basketball.api-sports.io"
API_KEY = os.getenv("API_SPORTS_KEY", "").strip()
USE_MOCK = os.getenv("USE_MOCK_DATA", "true").lower() in ("1", "true", "yes")

EXCLUDED_COUNTRIES = {
    "usa",
    "united states",
    "united states of america",
    "china",
    "brazil",
    "australia",
    "korea",
    "south korea",
    "north korea",
    "japan",
}

EXCLUDED_LEAGUE_IDS = {12}  # NBA
EXCLUDED_LEAGUE_KEYWORDS = (
    "nba",
    "wnba",
    "g league",
    "ncaa",
    "cba",
    "wcba",
    "nbb",
    "nbl",
    "kbl",
    "wkbl",
    "b.league",
    "b1 league",
    "b2 league",
)


def is_excluded_league(league_id: int, league_name: str, country: str = "") -> bool:
    if league_id in EXCLUDED_LEAGUE_IDS:
        return True
    c_norm = (country or "").strip().lower()
    if c_norm in EXCLUDED_COUNTRIES:
        return True
    name_l = (league_name or "").strip().lower()
    if any(k in name_l for k in EXCLUDED_LEAGUE_KEYWORDS):
        return True
    return False


def _to_eat_iso(raw_date: str) -> str:
    if not raw_date:
        return ""
    try:
        normalized = raw_date.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo("UTC"))
        return dt.astimezone(EAT_TZ).isoformat()
    except ValueError:
        return raw_date


def _parse_api_game(item: dict) -> dict:
    league = item.get("league", {})
    country = (item.get("country") or {}).get("name", "")
    teams = item.get("teams", {})
    scores = item.get("scores", {})
    h_sc = scores.get("home", {})
    a_sc = scores.get("away", {})
    status = item.get("status", {})

    return {
        "game_id": item["id"],
        "league_id": league.get("id"),
        "league_name": league.get("name", "Unknown"),
        "country": country,
        "season": str(league.get("season", "")),
        "game_date": _to_eat_iso(item.get("date", "")),
        "status_short": status.get("short", "NS"),
        "status_long": status.get("long", "Not Started"),
        "home_team_id": teams["home"]["id"],
        "home_team_name": teams["home"]["name"],
        "away_team_id": teams["away"]["id"],
        "away_team_name": teams["away"]["name"],
        "home_q1": h_sc.get("quarter_1"),
        "home_q2": h_sc.get("quarter_2"),
        "home_q3": h_sc.get("quarter_3"),
        "home_q4": h_sc.get("quarter_4"),
        "home_ot": h_sc.get("over_time") or 0,
        "home_total": h_sc.get("total"),
        "away_q1": a_sc.get("quarter_1"),
        "away_q2": a_sc.get("quarter_2"),
        "away_q3": a_sc.get("quarter_3"),
        "away_q4": a_sc.get("quarter_4"),
        "away_ot": a_sc.get("over_time") or 0,
        "away_total": a_sc.get("total"),
    }


def fetch_api_games_by_date(date_str: str) -> list:
    headers = {"x-apisports-key": API_KEY}
    resp = requests.get(
        f"{API_BASE}/games",
        headers=headers,
        params={"date": date_str},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    raw = data.get("response", [])
    parsed = []
    for item in raw:
        lg = item.get("league", {})
        c_name = (item.get("country") or {}).get("name", "")
        if is_excluded_league(lg.get("id"), lg.get("name", ""), c_name):
            continue
        parsed.append(_parse_api_game(item))
    return parsed


def fetch_api_h2h(home_id: int, away_id: int) -> list:
    headers = {"x-apisports-key": API_KEY}
    resp = requests.get(
        f"{API_BASE}/games/h2h",
        headers=headers,
        params={"h2h": f"{home_id}-{away_id}"},
        timeout=15,
    )
    resp.raise_for_status()
    data = resp.json()
    return [_parse_api_game(item) for item in data.get("response", [])]


def _target_dates(start_date: str | None = None, days_span: int = 2) -> list[str]:
    if start_date:
        base_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=EAT_TZ)
    else:
        base_dt = datetime.now(EAT_TZ)
    return [(base_dt + timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(days_span)]


def sync_all(date_str: str | None = None, days_span: int = 2, fetch_h2h_limit: int = 5) -> dict:
    init_db()
    target_dates = _target_dates(date_str, days_span=days_span)

    if USE_MOCK or not API_KEY:
        games = generate_mock_games()
        for g in games:
            upsert_game(g)
        return {"mode": "mock", "dates": target_dates, "games_upserted": len(games)}

    try:
        all_games = []
        seen_ids = set()
        for d_str in target_dates:
            for g in fetch_api_games_by_date(d_str):
                upsert_game(g)
                if g["game_id"] not in seen_ids:
                    seen_ids.add(g["game_id"])
                    all_games.append(g)

        h2h_count = 0
        for g in all_games[:fetch_h2h_limit]:
            try:
                h2h_games = fetch_api_h2h(g["home_team_id"], g["away_team_id"])
                for hg in h2h_games:
                    upsert_game(hg)
                    h2h_count += 1
            except Exception:
                continue

        return {
            "mode": "live_api",
            "dates": target_dates,
            "games_upserted": len(all_games),
            "h2h_upserted": h2h_count,
        }
    except Exception as exc:
        games = generate_mock_games()
        for g in games:
            upsert_game(g)
        return {
            "mode": "mock_fallback",
            "reason": str(exc),
            "dates": target_dates,
            "games_upserted": len(games),
        }


if __name__ == "__main__":
    result = sync_all()
    print("Sync complete:", result)
