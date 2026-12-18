"""
Safe-side Halftime (H1) & Full-Time (+ OT) Overs prediction engine
for global basketball (excluding USA, China, Brazil, Australia, Korea, and Japan).
Computes INDEX, 1 / X / 2 probabilities, Calculated Form, Team Power,
side-potential FT Over lines (HOME POTENTIAL FT OVER / AWAY POTENTIAL FT OVER),
and last-8 match history for the match-detail view, using league-aware
seeded pre-match calculations when fewer than 4 FT records exist.
Never treats missing/None quarter values as 0 points.
"""
from datetime import datetime, timezone
import hashlib
import math
from db import get_conn, init_db

HOME_ADV_FT = 2.6
HOME_ADV_H1 = 1.4
PREMATCH_BASE_PTS = 80.0
PREMATCH_BASE_STD = 11.5
MIN_HISTORY_MATCHES = 4
SEED_INDEX_CAP = 12.0
SEED_PROB_MIN = 15
SEED_PROB_MAX = 82


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _mean(vals):
    return sum(vals) / len(vals) if vals else 0.0


def _std(vals):
    if len(vals) < 2:
        return 6.0
    m = _mean(vals)
    return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))


def _norm_cdf(x: float, mean: float = 0.0, std: float = 1.0) -> float:
    z = (x - mean) / max(std, 1e-6)
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _over_line(projected_total: float, cushion: float = 2.5) -> float:
    return math.floor((projected_total - cushion) * 2) / 2.0


def _half_step(val: float) -> float:
    return round(val * 2.0) / 2.0 - 0.5 if (round(val * 2.0) % 2 == 0) else round(val * 2.0) / 2.0


def compute_side_potential_ft_over(
    ft_line: float | None,
    matrix_index: float | None,
    prob_own: float | None,
    prob_opp: float | None,
    is_home: bool,
) -> str:
    if ft_line is None:
        return ""
    base_side = float(ft_line) / 2.0
    idx = float(matrix_index or 0.0)
    p_own = float(prob_own or 50.0)
    p_opp = float(prob_opp or 50.0)
    prob_edge = (p_own - p_opp) / 100.0
    signed_idx = idx if is_home else -idx
    adj_proj = base_side + (signed_idx * 0.12) + (prob_edge * 1.5)
    safe_line = math.floor((adj_proj - 1.25) * 2.0) / 2.0
    over_prob = 50.0 + (adj_proj - safe_line) * 6.0 + (prob_edge * 8.0)
    over_prob = round(max(35.0, min(85.0, over_prob)), 1)
    return f"O {safe_line:.1f} ({over_prob:.0f}%)"


def _team_recent(conn, team_id: int, before_date: str, limit: int = 8):
    rows = conn.execute(
        """
        SELECT * FROM games
        WHERE status_short = 'FT'
          AND game_date < ?
          AND (home_team_id = ? OR away_team_id = ?)
        ORDER BY game_date DESC
        LIMIT ?
        """,
        (before_date, team_id, team_id, limit),
    ).fetchall()

    h1_for, h1_ag = [], []
    ft_for, ft_ag = [], []
    margins = []
    recent_list = []

    for r in rows:
        is_home = r["home_team_id"] == team_id
        hq1, hq2, htot = r["home_q1"], r["home_q2"], r["home_total"]
        aq1, aq2, atot = r["away_q1"], r["away_q2"], r["away_total"]

        pts_for = htot if is_home else atot
        pts_ag = atot if is_home else htot

        if pts_for is not None and pts_ag is not None:
            ft_for.append(pts_for)
            ft_ag.append(pts_ag)
            margins.append(pts_for - pts_ag)
            won = pts_for > pts_ag
            recent_list.append({
                "game_id": r["game_id"],
                "date_short": (r["game_date"] or "")[8:10] + "." + (r["game_date"] or "")[5:7] + ".",
                "venue": "H" if is_home else "A",
                "opponent": r["away_team_name"] if is_home else r["home_team_name"],
                "pts_for": pts_for,
                "pts_ag": pts_ag,
                "score_str": f"{pts_for}:{pts_ag}",
                "won": won,
            })

        if None not in (hq1, hq2, aq1, aq2):
            if is_home:
                h1_for.append(hq1 + hq2)
                h1_ag.append(aq1 + aq2)
            else:
                h1_for.append(aq1 + aq2)
                h1_ag.append(hq1 + hq2)

    return {
        "n": len(rows),
        "h1_for": h1_for,
        "h1_ag": h1_ag,
        "ft_for": ft_for,
        "ft_ag": ft_ag,
        "margins": margins,
        "recent_8": recent_list,
    }


def _h2h_last5(conn, home_id: int, away_id: int, before_date: str):
    rows = conn.execute(
        """
        SELECT * FROM games
        WHERE status_short = 'FT'
          AND game_date < ?
          AND ((home_team_id = ? AND away_team_id = ?)
            OR (home_team_id = ? AND away_team_id = ?))
        ORDER BY game_date DESC
        LIMIT 5
        """,
        (before_date, home_id, away_id, away_id, home_id),
    ).fetchall()

    h1_h, h1_a, ft_h, ft_a = [], [], [], []
    for r in rows:
        hq1, hq2, htot = r["home_q1"], r["home_q2"], r["home_total"]
        aq1, aq2, atot = r["away_q1"], r["away_q2"], r["away_total"]

        if htot is not None and atot is not None:
            if r["home_team_id"] == home_id:
                ft_h.append(htot)
                ft_a.append(atot)
            else:
                ft_h.append(atot)
                ft_a.append(htot)

        if None not in (hq1, hq2, aq1, aq2):
            if r["home_team_id"] == home_id:
                h1_h.append(hq1 + hq2)
                h1_a.append(aq1 + aq2)
            else:
                h1_h.append(aq1 + aq2)
                h1_a.append(hq1 + hq2)

    return {
        "n": len(rows),
        "h1_h": h1_h,
        "h1_a": h1_a,
        "ft_h": ft_h,
        "ft_a": ft_a,
    }


def _league_avg_totals(conn, league_id, league_name: str, before_date: str):
    rows = conn.execute(
        """
        SELECT home_total, away_total
        FROM games
        WHERE status_short = 'FT'
          AND game_date < ?
          AND (league_id = ? OR league_name = ?)
          AND home_total IS NOT NULL
          AND away_total IS NOT NULL
        ORDER BY game_date DESC
        LIMIT 80
        """,
        (before_date, league_id, league_name),
    ).fetchall()
    if not rows:
        return PREMATCH_BASE_PTS, PREMATCH_BASE_PTS, 0
    return (
        round(_mean([r["home_total"] for r in rows]), 1),
        round(_mean([r["away_total"] for r in rows]), 1),
        len(rows),
    )


def _team_prior_offset(team_name: str, scale: float = 2.5) -> float:
    digest = hashlib.md5((team_name or "").strip().lower().encode("utf-8")).digest()
    norm = (digest[0] / 255.0) * 2.0 - 1.0
    return round(norm * scale, 2)


def _clamp_seeded_probs(p_1: int, p_x: int, p_2: int):
    rem = max(0, 100 - p_x)
    c_1 = max(SEED_PROB_MIN, min(SEED_PROB_MAX, int(p_1)))
    c_2 = max(SEED_PROB_MIN, min(SEED_PROB_MAX, int(p_2)))
    total = c_1 + c_2
    if total != rem and total > 0:
        c_1 = int(round((c_1 / total) * rem))
        c_2 = max(1, rem - c_1)
        diff = rem - (c_1 + c_2)
        if c_1 >= c_2:
            c_1 += diff
        else:
            c_2 += diff
    return c_1, p_x, c_2


def _over_confidence(projected_total: float, line: float, std_val: float, sample_n: int, scale: float) -> float:
    cushion_edge = max(0.0, projected_total - line)
    base = 52.0 + (cushion_edge / max(std_val, 2.0)) * scale
    sample_penalty = max(0.0, (5 - sample_n) * 3.0)
    return round(max(45.0, min(94.0, base - sample_penalty)), 1)


def _project_side_ft(team_ft_for, opp_ft_ag, h2h_pts, is_home: bool, w_h2h: float):
    adv = HOME_ADV_FT if is_home else 0.0
    has_team = len(team_ft_for) > 0
    has_opp = len(opp_ft_ag) > 0
    has_h2h = len(h2h_pts) > 0

    if not has_team and not has_opp and not has_h2h:
        return None

    if has_team and has_opp:
        base_form = (_mean(team_ft_for) + _mean(opp_ft_ag)) / 2.0 + adv
    elif has_team:
        base_form = _mean(team_ft_for) + adv
    elif has_opp:
        base_form = _mean(opp_ft_ag) + adv
    else:
        return round(_mean(h2h_pts), 1)

    if not has_h2h:
        return round(base_form, 1)

    eff_w_h2h = max(w_h2h, 0.5) if not (has_team and has_opp) else w_h2h
    return round((1.0 - eff_w_h2h) * base_form + eff_w_h2h * _mean(h2h_pts), 1)


def _compute_matrix_metrics(h_data: dict, a_data: dict, ft_h_proj: float, ft_a_proj: float, h2h_data: dict | None = None):
    h2h_data = h2h_data or {"n": 0, "ft_h": [], "ft_a": []}
    h_margins = h_data["margins"][:5]
    a_margins = a_data["margins"][:5]

    if h_margins:
        h_form = round(_mean(h_margins) * 0.65, 2)
    elif h2h_data["ft_h"] and h2h_data["ft_a"]:
        h_h2h_margins = [h - a for h, a in zip(h2h_data["ft_h"], h2h_data["ft_a"])]
        h_form = round(_mean(h_h2h_margins) * 0.65, 2)
    else:
        h_form = 0.0

    if a_margins:
        a_form = round(_mean(a_margins) * 0.65, 2)
    elif h2h_data["ft_h"] and h2h_data["ft_a"]:
        a_h2h_margins = [a - h for h, a in zip(h2h_data["ft_h"], h2h_data["ft_a"])]
        a_form = round(_mean(a_h2h_margins) * 0.65, 2)
    else:
        a_form = 0.0

    h_power = round((ft_h_proj - 82.0) * 1.45 + h_form * 0.4, 2)
    a_power = round((ft_a_proj - 82.0) * 1.45 + a_form * 0.4, 2)

    raw_index = ((ft_h_proj - ft_a_proj) * 1.35) + ((h_form - a_form) * 0.6)
    matrix_index = round(max(-45.0, min(45.0, raw_index)), 2)

    margin_diff = ft_h_proj - ft_a_proj
    p_home_raw = _norm_cdf(margin_diff - 1.5, mean=0.0, std=11.0)
    p_away_raw = 1.0 - _norm_cdf(margin_diff + 1.5, mean=0.0, std=11.0)
    p_x = 3
    rem = max(0, 100 - p_x)
    denom = max(1e-6, p_home_raw + p_away_raw)
    p_1 = int(round((p_home_raw / denom) * rem))
    p_2 = max(1, rem - p_1)
    diff_100 = 100 - (p_1 + p_x + p_2)
    if p_1 >= p_2:
        p_1 += diff_100
    else:
        p_2 += diff_100

    return {
        "matrix_index": matrix_index,
        "prob_1": p_1,
        "prob_x": p_x,
        "prob_2": p_2,
        "calc_form_home": h_form,
        "calc_form_away": a_form,
        "team_power_home": h_power,
        "team_power_away": a_power,
        "total_line_default": _half_step(ft_h_proj + ft_a_proj),
        "home_line_default": _half_step(ft_h_proj),
        "away_line_default": _half_step(ft_a_proj),
    }


def _seeded_prematch_metrics(conn, game_row, h8: dict, a8: dict, h2h: dict):
    league_h, league_a, league_n = _league_avg_totals(
        conn,
        game_row["league_id"],
        game_row["league_name"],
        game_row["game_date"],
    )
    h_off = _team_prior_offset(game_row["home_team_name"], scale=2.5)
    a_off = _team_prior_offset(game_row["away_team_name"], scale=2.5)

    h_blend = min(1.0, h8["n"] / float(MIN_HISTORY_MATCHES))
    a_blend = min(1.0, a8["n"] / float(MIN_HISTORY_MATCHES))

    h_seed_base = league_h + h_off + HOME_ADV_FT * 0.35
    a_seed_base = league_a + a_off - HOME_ADV_FT * 0.35

    if h8["n"] > 0 and a8["n"] > 0:
        ft_h_proj = (1.0 - h_blend) * h_seed_base + h_blend * (
            (_mean(h8["ft_for"][:5]) + _mean(a8["ft_ag"][:5])) / 2.0 + HOME_ADV_FT * 0.6
        )
        ft_a_proj = (1.0 - a_blend) * a_seed_base + a_blend * (
            (_mean(a8["ft_for"][:5]) + _mean(h8["ft_ag"][:5])) / 2.0
        )
    else:
        ft_h_proj = h_seed_base
        ft_a_proj = a_seed_base

    if h2h["n"] > 0 and h2h["ft_h"] and h2h["ft_a"]:
        ft_h_proj = 0.75 * ft_h_proj + 0.25 * _mean(h2h["ft_h"])
        ft_a_proj = 0.75 * ft_a_proj + 0.25 * _mean(h2h["ft_a"])

    ft_h_proj = round(max(62.0, min(105.0, ft_h_proj)), 1)
    ft_a_proj = round(max(62.0, min(105.0, ft_a_proj)), 1)

    h_margins = h8["margins"][:5] if h8["margins"] else [h_off * 1.4]
    a_margins = a8["margins"][:5] if a8["margins"] else [a_off * 1.4]

    metrics = _compute_matrix_metrics(
        {"margins": h_margins},
        {"margins": a_margins},
        ft_h_proj,
        ft_a_proj,
        h2h,
    )
    metrics["matrix_index"] = round(
        max(-SEED_INDEX_CAP, min(SEED_INDEX_CAP, metrics["matrix_index"])),
        2,
    )
    p_1, p_x, p_2 = _clamp_seeded_probs(metrics["prob_1"], metrics["prob_x"], metrics["prob_2"])
    metrics["prob_1"] = p_1
    metrics["prob_x"] = p_x
    metrics["prob_2"] = p_2

    ft_total = ft_h_proj + ft_a_proj
    ft_line = _over_line(ft_total, cushion=2.5)
    h1_total = round(ft_total * 0.48, 1)
    h1_line = _over_line(h1_total, cushion=2.0)

    sample_n = min(h8["n"], a8["n"])
    ft_conf = round(min(68.0, 50.0 + sample_n * 3.5), 1)
    h1_conf = round(max(45.0, ft_conf - 3.0), 1)

    home_pot = compute_side_potential_ft_over(
        ft_line, metrics["matrix_index"], p_1, p_2, is_home=True
    )
    away_pot = compute_side_potential_ft_over(
        ft_line, metrics["matrix_index"], p_2, p_1, is_home=False
    )

    return {
        "h1_home_proj": round(ft_h_proj * 0.48, 1),
        "h1_away_proj": round(ft_a_proj * 0.48, 1),
        "h1_total_proj": h1_total,
        "h1_line": h1_line,
        "h1_pick": f"Over {h1_line:.1f} (1H Seed)",
        "h1_conf": h1_conf,
        "h1_available": 0,
        "ft_home_proj": ft_h_proj,
        "ft_away_proj": ft_a_proj,
        "ft_total_proj": ft_total,
        "ft_line": ft_line,
        "ft_pick": f"Over {ft_line:.1f} (FT Seed)",
        "ft_conf": ft_conf,
        "overall_conf": round(0.4 * h1_conf + 0.6 * ft_conf, 1),
        "home_potential_ft_over": home_pot,
        "away_potential_ft_over": away_pot,
        "h2h_sample": h2h["n"],
        "home_last5_sample": min(5, h8["n"]),
        "away_last5_sample": min(5, a8["n"]),
        "league_history_sample": league_n,
        **metrics,
    }


def _ensure_ledger_columns(conn):
    cols = {row[1] for row in conn.execute("PRAGMA table_info(prediction_ledger)").fetchall()}
    if "home_potential_ft_over" not in cols:
        conn.execute("ALTER TABLE prediction_ledger ADD COLUMN home_potential_ft_over TEXT")
    if "away_potential_ft_over" not in cols:
        conn.execute("ALTER TABLE prediction_ledger ADD COLUMN away_potential_ft_over TEXT")


def _sync_ledger(conn, results: list):
    _ensure_ledger_columns(conn)
    now_str = _now_iso()
    for r in results:
        home_pot = r.get("home_potential_ft_over") or compute_side_potential_ft_over(
            r.get("ft_line"), r.get("matrix_index"), r.get("prob_1"), r.get("prob_2"), is_home=True
        )
        away_pot = r.get("away_potential_ft_over") or compute_side_potential_ft_over(
            r.get("ft_line"), r.get("matrix_index"), r.get("prob_2"), r.get("prob_1"), is_home=False
        )
        existing = conn.execute(
            "SELECT game_id, ft_result FROM prediction_ledger WHERE game_id = ?",
            (r["game_id"],),
        ).fetchone()
        if not existing:
            conn.execute(
                """
                INSERT INTO prediction_ledger (
                    game_id, game_date, league_name, country, home_team, away_team,
                    h1_line, h1_pick, h1_conf, ft_line, ft_pick,
                    home_potential_ft_over, away_potential_ft_over, ft_conf,
                    matrix_index, prob_1, prob_x, prob_2,
                    h1_result, ft_result, status_short, captured_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', 'PENDING', ?, ?)
                """,
                (
                    r["game_id"], r["game_date"], r["league_name"], r["country"],
                    r["home_team"], r["away_team"], r["h1_line"], r["h1_pick"], r["h1_conf"],
                    r["ft_line"], r["ft_pick"], home_pot, away_pot, r["ft_conf"],
                    r["matrix_index"], r["prob_1"], r["prob_x"], r["prob_2"],
                    r["status_short"], now_str,
                ),
            )
        elif existing["ft_result"] == "PENDING":
            conn.execute(
                """
                UPDATE prediction_ledger
                SET h1_line = ?, h1_pick = ?, h1_conf = ?,
                    ft_line = ?, ft_pick = ?,
                    home_potential_ft_over = ?, away_potential_ft_over = ?,
                    ft_conf = ?, matrix_index = ?, prob_1 = ?, prob_x = ?, prob_2 = ?,
                    status_short = ?
                WHERE game_id = ?
                """,
                (
                    r["h1_line"], r["h1_pick"], r["h1_conf"],
                    r["ft_line"], r["ft_pick"], home_pot, away_pot,
                    r["ft_conf"], r["matrix_index"], r["prob_1"], r["prob_x"], r["prob_2"],
                    r["status_short"], r["game_id"],
                ),
            )

    pending = conn.execute(
        """
        SELECT l.game_id, l.h1_line, l.ft_line,
               g.home_q1, g.home_q2, g.away_q1, g.away_q2,
               g.home_total, g.away_total
        FROM prediction_ledger l
        JOIN games g ON g.game_id = l.game_id
        WHERE g.status_short = 'FT'
          AND l.ft_result = 'PENDING'
        """
    ).fetchall()

    for p in pending:
        ft_tot = (
            p["home_total"] + p["away_total"]
            if None not in (p["home_total"], p["away_total"])
            else None
        )
        h1_tot = (
            p["home_q1"] + p["home_q2"] + p["away_q1"] + p["away_q2"]
            if None not in (p["home_q1"], p["home_q2"], p["away_q1"], p["away_q2"])
            else None
        )
        ft_res = "PENDING"
        if ft_tot is not None and p["ft_line"] is not None:
            ft_res = "WIN" if ft_tot > p["ft_line"] else ("PUSH" if ft_tot == p["ft_line"] else "LOSS")

        h1_res = "PENDING"
        if h1_tot is not None and p["h1_line"] is not None:
            h1_res = "WIN" if h1_tot > p["h1_line"] else ("PUSH" if h1_tot == p["h1_line"] else "LOSS")

        conn.execute(
            """
            UPDATE prediction_ledger
            SET actual_h1_total = ?,
                actual_ft_total = ?,
                actual_home_total = ?,
                actual_away_total = ?,
                h1_result = ?,
                ft_result = ?,
                status_short = 'FT',
                settled_at = ?
            WHERE game_id = ?
            """,
            (h1_tot, ft_tot, p["home_total"], p["away_total"], h1_res, ft_res, now_str, p["game_id"]),
        )


def compute_predictions() -> list:
    init_db()
    conn = get_conn()

    fixtures = conn.execute(
        """
        SELECT * FROM games
        WHERE status_short != 'FT'
        ORDER BY game_date ASC
        """
    ).fetchall()

    history_backed = []
    seeded_rows = []

    for f in fixtures:
        hid, aid = f["home_team_id"], f["away_team_id"]
        h8 = _team_recent(conn, hid, f["game_date"], limit=8)
        a8 = _team_recent(conn, aid, f["game_date"], limit=8)
        h5 = {
            "n": min(5, len(h8["ft_for"])),
            "h1_for": h8["h1_for"][:5],
            "h1_ag": h8["h1_ag"][:5],
            "ft_for": h8["ft_for"][:5],
            "ft_ag": h8["ft_ag"][:5],
        }
        a5 = {
            "n": min(5, len(a8["ft_for"])),
            "h1_for": a8["h1_for"][:5],
            "h1_ag": a8["h1_ag"][:5],
            "ft_for": a8["ft_for"][:5],
            "ft_ag": a8["ft_ag"][:5],
        }
        h2h = _h2h_last5(conn, hid, aid, f["game_date"])

        has_full_history = h8["n"] >= MIN_HISTORY_MATCHES and a8["n"] >= MIN_HISTORY_MATCHES
        w_h2h = 0.40 if h2h["n"] >= 3 else (0.25 if h2h["n"] >= 1 else 0.0)
        ft_h_proj = _project_side_ft(h5["ft_for"], a5["ft_ag"], h2h["ft_h"], True, w_h2h)
        ft_a_proj = _project_side_ft(a5["ft_for"], h5["ft_ag"], h2h["ft_a"], False, w_h2h)

        if not has_full_history or ft_h_proj is None or ft_a_proj is None:
            seeded_metrics = _seeded_prematch_metrics(conn, f, h8, a8, h2h)
            seeded_rows.append({
                "game_id": f["game_id"],
                "league_name": f["league_name"],
                "country": f["country"],
                "home_team": f["home_team_name"],
                "away_team": f["away_team_name"],
                "game_date": f["game_date"],
                "status_short": f["status_short"],
                "rank_tier": "PREMATCH",
                **seeded_metrics,
            })
            continue

        ft_total = ft_h_proj + ft_a_proj
        ft_line = _over_line(ft_total, cushion=2.5)
        ft_pick = f"Over {ft_line:.1f} (incl. OT)"
        sample_n = max(1, min(h5["n"] or h2h["n"], a5["n"] or h2h["n"]))
        ft_std = (_std(h5["ft_for"] or h2h["ft_h"]) + _std(a5["ft_for"] or h2h["ft_a"])) / 2.0
        ft_conf = _over_confidence(ft_total, ft_line, ft_std, sample_n, 14.0)

        h1_available = int(len(h5["h1_for"]) >= 3 and len(a5["h1_for"]) >= 3)
        if h1_available:
            w_form = 1.0 - w_h2h
            h1_h_form = (_mean(h5["h1_for"]) + _mean(a5["h1_ag"])) / 2.0 + HOME_ADV_H1
            h1_a_form = (_mean(a5["h1_for"]) + _mean(h5["h1_ag"])) / 2.0
            h1_h_proj = w_form * h1_h_form + w_h2h * _mean(h2h["h1_h"]) if (w_h2h and h2h["h1_h"]) else h1_h_form
            h1_a_proj = w_form * h1_a_form + w_h2h * _mean(h2h["h1_a"]) if (w_h2h and h2h["h1_a"]) else h1_a_form
            h1_total = h1_h_proj + h1_a_proj
            h1_line = _over_line(h1_total, cushion=1.5)
            h1_pick = f"Over {h1_line:.1f} (1H)"
            h1_std = (_std(h5["h1_for"]) + _std(a5["h1_for"])) / 2.0
            h1_conf = _over_confidence(h1_total, h1_line, h1_std, min(len(h5["h1_for"]), len(a5["h1_for"])), 14.0)
        else:
            h1_h_proj = ft_h_proj * 0.48
            h1_a_proj = ft_a_proj * 0.48
            h1_total = h1_h_proj + h1_a_proj
            h1_line = _over_line(h1_total, cushion=2.0)
            h1_pick = f"Over {h1_line:.1f} (1H Est.)"
            h1_conf = round(max(45.0, ft_conf - 6.0), 1)

        if h1_available:
            overall_conf = round(0.45 * h1_conf + 0.55 * ft_conf, 1)
        else:
            overall_conf = round(0.25 * h1_conf + 0.75 * ft_conf, 1)

        matrix_metrics = _compute_matrix_metrics(h8, a8, ft_h_proj, ft_a_proj, h2h)
        home_pot = compute_side_potential_ft_over(
            ft_line, matrix_metrics["matrix_index"], matrix_metrics["prob_1"], matrix_metrics["prob_2"], is_home=True
        )
        away_pot = compute_side_potential_ft_over(
            ft_line, matrix_metrics["matrix_index"], matrix_metrics["prob_2"], matrix_metrics["prob_1"], is_home=False
        )

        history_backed.append({
            "game_id": f["game_id"],
            "league_name": f["league_name"],
            "country": f["country"],
            "home_team": f["home_team_name"],
            "away_team": f["away_team_name"],
            "game_date": f["game_date"],
            "status_short": f["status_short"],
            "h1_home_proj": round(h1_h_proj, 1),
            "h1_away_proj": round(h1_a_proj, 1),
            "h1_total_proj": round(h1_total, 1),
            "h1_line": h1_line,
            "h1_pick": h1_pick,
            "h1_conf": h1_conf,
            "h1_available": h1_available,
            "ft_home_proj": round(ft_h_proj, 1),
            "ft_away_proj": round(ft_a_proj, 1),
            "ft_total_proj": round(ft_total, 1),
            "ft_line": ft_line,
            "ft_pick": ft_pick,
            "ft_conf": ft_conf,
            "overall_conf": overall_conf,
            "home_potential_ft_over": home_pot,
            "away_potential_ft_over": away_pot,
            "h2h_sample": h2h["n"],
            "home_last5_sample": h5["n"],
            "away_last5_sample": a5["n"],
            **matrix_metrics,
        })

    history_backed.sort(key=lambda x: x["overall_conf"], reverse=True)
    for idx, r in enumerate(history_backed):
        if idx < 5:
            r["rank_tier"] = "TOP_5"
        elif idx < 10:
            r["rank_tier"] = "TOP_10"
        else:
            r["rank_tier"] = "OVERALL"

    results = history_backed + seeded_rows

    conn.execute("DELETE FROM predictions")
    conn.executemany(
        """
        INSERT INTO predictions (
            game_id, league_name, country, home_team, away_team, game_date, status_short,
            h1_home_proj, h1_away_proj, h1_total_proj, h1_line, h1_pick, h1_conf, h1_available,
            ft_home_proj, ft_away_proj, ft_total_proj, ft_line, ft_pick, ft_conf,
            overall_conf, matrix_index, prob_1, prob_x, prob_2,
            calc_form_home, calc_form_away, team_power_home, team_power_away,
            total_line_default, home_line_default, away_line_default,
            h2h_sample, home_last5_sample, away_last5_sample, rank_tier
        ) VALUES (
            :game_id, :league_name, :country, :home_team, :away_team, :game_date, :status_short,
            :h1_home_proj, :h1_away_proj, :h1_total_proj, :h1_line, :h1_pick, :h1_conf, :h1_available,
            :ft_home_proj, :ft_away_proj, :ft_total_proj, :ft_line, :ft_pick, :ft_conf,
            :overall_conf, :matrix_index, :prob_1, :prob_x, :prob_2,
            :calc_form_home, :calc_form_away, :team_power_home, :team_power_away,
            :total_line_default, :home_line_default, :away_line_default,
            :h2h_sample, :home_last5_sample, :away_last5_sample, :rank_tier
        )
        """,
        results,
    )

    _sync_ledger(conn, results)
    conn.commit()
    conn.close()
    return results


def get_match_detail(game_id: int) -> dict | None:
    init_db()
    conn = get_conn()
    game = conn.execute("SELECT * FROM games WHERE game_id = ?", (game_id,)).fetchone()
    if not game:
        conn.close()
        return None

    pred = conn.execute("SELECT * FROM predictions WHERE game_id = ?", (game_id,)).fetchone()
    h8 = _team_recent(conn, game["home_team_id"], game["game_date"], limit=8)
    a8 = _team_recent(conn, game["away_team_id"], game["game_date"], limit=8)
    h2h = _h2h_last5(conn, game["home_team_id"], game["away_team_id"], game["game_date"])

    has_full_history = h8["n"] >= MIN_HISTORY_MATCHES and a8["n"] >= MIN_HISTORY_MATCHES
    history_sample_min = min(h8["n"], a8["n"])
    w_h2h = 0.40 if h2h["n"] >= 3 else (0.25 if h2h["n"] >= 1 else 0.0)

    if has_full_history:
        ft_h_proj = pred["ft_home_proj"] if pred and pred["rank_tier"] != "PREMATCH" else _project_side_ft(
            h8["ft_for"][:5], a8["ft_ag"][:5], h2h["ft_h"], True, w_h2h
        )
        ft_a_proj = pred["ft_away_proj"] if pred and pred["rank_tier"] != "PREMATCH" else _project_side_ft(
            a8["ft_for"][:5], h8["ft_ag"][:5], h2h["ft_a"], False, w_h2h
        )
        fallback_metrics = _compute_matrix_metrics(h8, a8, ft_h_proj, ft_a_proj, h2h)
        h_std = max(7.5, _std(h8["ft_for"] or h2h["ft_h"]))
        a_std = max(7.5, _std(a8["ft_for"] or h2h["ft_a"]))
        tot_std = math.sqrt(h_std ** 2 + a_std ** 2)
        under_over = {
            "total": {
                "line": pred["total_line_default"] if pred and pred["total_line_default"] is not None else fallback_metrics["total_line_default"],
                "mean": round(ft_h_proj + ft_a_proj, 1),
                "std": round(tot_std, 2),
            },
            "home": {
                "label": game["home_team_name"],
                "line": pred["home_line_default"] if pred and pred["home_line_default"] is not None else fallback_metrics["home_line_default"],
                "mean": round(ft_h_proj, 1),
                "std": round(h_std, 2),
            },
            "away": {
                "label": game["away_team_name"],
                "line": pred["away_line_default"] if pred and pred["away_line_default"] is not None else fallback_metrics["away_line_default"],
                "mean": round(ft_a_proj, 1),
                "std": round(a_std, 2),
            },
        }
        out_index = pred["matrix_index"] if pred and pred["matrix_index"] is not None else fallback_metrics["matrix_index"]
        out_p1 = pred["prob_1"] if pred and pred["prob_1"] is not None else fallback_metrics["prob_1"]
        out_px = pred["prob_x"] if pred and pred["prob_x"] is not None else fallback_metrics["prob_x"]
        out_p2 = pred["prob_2"] if pred and pred["prob_2"] is not None else fallback_metrics["prob_2"]
        out_fh = pred["calc_form_home"] if pred and pred["calc_form_home"] is not None else fallback_metrics["calc_form_home"]
        out_fa = pred["calc_form_away"] if pred and pred["calc_form_away"] is not None else fallback_metrics["calc_form_away"]
        out_ph = pred["team_power_home"] if pred and pred["team_power_home"] is not None else fallback_metrics["team_power_home"]
        out_pa = pred["team_power_away"] if pred and pred["team_power_away"] is not None else fallback_metrics["team_power_away"]
        out_h1_pick = pred["h1_pick"] if pred else None
        out_h1_conf = pred["h1_conf"] if pred else None
        out_ft_line = pred["ft_line"] if pred else fallback_metrics["total_line_default"]
        out_ft_pick = pred["ft_pick"] if pred else None
        out_ft_conf = pred["ft_conf"] if pred else None
        out_ov_conf = pred["overall_conf"] if pred else None
        league_n = 0
    else:
        seeded = _seeded_prematch_metrics(conn, game, h8, a8, h2h)
        out_index = seeded["matrix_index"]
        out_p1 = seeded["prob_1"]
        out_px = seeded["prob_x"]
        out_p2 = seeded["prob_2"]
        out_fh = seeded["calc_form_home"]
        out_fa = seeded["calc_form_away"]
        out_ph = seeded["team_power_home"]
        out_pa = seeded["team_power_away"]
        out_h1_pick = seeded["h1_pick"]
        out_h1_conf = seeded["h1_conf"]
        out_ft_line = seeded["ft_line"]
        out_ft_pick = seeded["ft_pick"]
        out_ft_conf = seeded["ft_conf"]
        out_ov_conf = seeded["overall_conf"]
        league_n = seeded["league_history_sample"]
        under_over = {
            "total": {"line": seeded["total_line_default"], "mean": seeded["ft_total_proj"], "std": PREMATCH_BASE_STD},
            "home": {"label": game["home_team_name"], "line": seeded["home_line_default"], "mean": seeded["ft_home_proj"], "std": PREMATCH_BASE_STD},
            "away": {"label": game["away_team_name"], "line": seeded["away_line_default"], "mean": seeded["ft_away_proj"], "std": PREMATCH_BASE_STD},
        }

    conn.close()

    home_pot = compute_side_potential_ft_over(out_ft_line, out_index, out_p1, out_p2, is_home=True)
    away_pot = compute_side_potential_ft_over(out_ft_line, out_index, out_p2, out_p1, is_home=False)

    return {
        "game_id": game["game_id"],
        "league_name": game["league_name"],
        "country": game["country"],
        "game_date": game["game_date"],
        "status_short": game["status_short"],
        "status_long": game["status_long"],
        "home_team_id": game["home_team_id"],
        "home_team": game["home_team_name"],
        "away_team_id": game["away_team_id"],
        "away_team": game["away_team_name"],
        "home_total": game["home_total"],
        "away_total": game["away_total"],
        "has_history": has_full_history,
        "history_sample_min": history_sample_min,
        "league_history_sample": league_n,
        "matrix_index": out_index,
        "prob_1": out_p1,
        "prob_x": out_px,
        "prob_2": out_p2,
        "calc_form_home": out_fh,
        "calc_form_away": out_fa,
        "team_power_home": out_ph,
        "team_power_away": out_pa,
        "h1_pick": out_h1_pick,
        "h1_conf": out_h1_conf,
        "ft_line": out_ft_line,
        "ft_pick": out_ft_pick,
        "ft_conf": out_ft_conf,
        "overall_conf": out_ov_conf,
        "home_potential_ft_over": home_pot,
        "away_potential_ft_over": away_pot,
        "under_over": under_over,
        "home_form_dots": [r["won"] for r in h8["recent_8"][:5]],
        "away_form_dots": [r["won"] for r in a8["recent_8"][:5]],
        "home_last8": h8["recent_8"],
        "away_last8": a8["recent_8"],
    }


if __name__ == "__main__":
    preds = compute_predictions()
    print(f"Computed {len(preds)} Halftime & Full-Time Over predictions.")
