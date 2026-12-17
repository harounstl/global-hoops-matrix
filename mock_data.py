"""
Mock data for global basketball leagues excluding:
USA, China, Brazil, Australia, Korea, and Japan.
Includes Poland (PLK), Slovakia (SBL), Slovenia (1. SKL), Greece (EuroLeague),
Bulgaria (NBL), France (LNB Pro A), Croatia (Premijer Liga), Serbia (ABA League),
Lithuania (LKL), Hungary (NB I/A), Spain (Liga ACB), Turkey (BSL), Italy (Lega A),
and Israel (Super League).
"""
from datetime import datetime, timedelta
import random

MATCHUPS = [
    (101, "Real Madrid", 102, "FC Barcelona", 120, "EuroLeague", "Spain", 83, 4),
    (103, "Olympiacos", 104, "Panathinaikos", 120, "EuroLeague", "Greece", 79, 3),
    (105, "Fenerbahce", 106, "Anadolu Efes", 104, "BSL", "Turkey", 85, 5),
    (107, "Baskonia", 108, "Unicaja Malaga", 117, "Liga ACB", "Spain", 84, 6),
    (111, "Partizan", 112, "Crvena Zvezda", 198, "ABA League", "Serbia", 80, 4),
    (113, "Zalgiris Kaunas", 114, "Rytas Vilnius", 88, "LKL", "Lithuania", 82, 3),
    (115, "Virtus Bologna", 116, "Olimpia Milano", 52, "Lega A", "Italy", 78, 4),
    (117, "ASVEL Villeurbanne", 118, "AS Monaco", 2, "LNB Pro A", "France", 82, 5),
    (123, "Maccabi Tel Aviv", 124, "Hapoel Tel Aviv", 51, "Super League", "Israel", 86, 4),
    (125, "Falco Szombathely", 126, "Szolnoki Olajbanyasz", 77, "NB I/A", "Hungary", 81, 4),
    (131, "WKS Slask Wroclaw", 132, "Anwil Wloclawek", 145, "PLK", "Poland", 82, 4),
    (133, "Patrioti Levice", 134, "BC Komarno", 162, "SBL", "Slovakia", 80, 4),
    (135, "Cedevita Olimpija", 136, "Krka Novo Mesto", 164, "1. SKL", "Slovenia", 81, 4),
    (137, "Rilski Sportist", 138, "Balkan Botevgrad", 109, "NBL", "Bulgaria", 83, 5),
    (139, "KK Split", 140, "Cibona Zagreb", 44, "Premijer Liga", "Croatia", 79, 4),
]


def _gen_quarters(base: int, var: int, rng: random.Random, with_ot: bool = False):
    q1 = max(12, int(rng.gauss(base * 0.25, var * 0.45)))
    q2 = max(12, int(rng.gauss(base * 0.25, var * 0.45)))
    q3 = max(12, int(rng.gauss(base * 0.25, var * 0.45)))
    q4 = max(12, int(rng.gauss(base * 0.25, var * 0.45)))
    ot = rng.randint(6, 12) if with_ot else 0
    return q1, q2, q3, q4, ot, q1 + q2 + q3 + q4 + ot


def generate_mock_games():
    rng = random.Random(2026)
    now = datetime.utcnow()
    today_str = now.strftime("%Y-%m-%d")
    games = []
    gid = 900001

    for idx, (hid, hname, aid, aname, lid, lname, country, base, var) in enumerate(MATCHUPS):
        for h_idx in range(5):
            dt = (now - timedelta(days=45 + h_idx * 40)).strftime("%Y-%m-%dT19:00:00Z")
            ot_flag = (rng.random() < 0.14)
            if h_idx % 2 == 0:
                hq1, hq2, hq3, hq4, hot, htot = _gen_quarters(base + 2, var, rng, ot_flag)
                aq1, aq2, aq3, aq4, aot, atot = _gen_quarters(base - 2, var, rng, ot_flag)
                t_hid, t_hn, t_aid, t_an = hid, hname, aid, aname
            else:
                hq1, hq2, hq3, hq4, hot, htot = _gen_quarters(base + 1, var, rng, ot_flag)
                aq1, aq2, aq3, aq4, aot, atot = _gen_quarters(base - 1, var, rng, ot_flag)
                t_hid, t_hn, t_aid, t_an = aid, aname, hid, hname

            games.append({
                "game_id": gid,
                "league_id": lid,
                "league_name": lname,
                "country": country,
                "season": "2026-2027",
                "game_date": dt,
                "status_short": "FT",
                "status_long": "Finished",
                "home_team_id": t_hid,
                "home_team_name": t_hn,
                "away_team_id": t_aid,
                "away_team_name": t_an,
                "home_q1": hq1, "home_q2": hq2, "home_q3": hq3, "home_q4": hq4,
                "home_ot": hot, "home_total": htot,
                "away_q1": aq1, "away_q2": aq2, "away_q3": aq3, "away_q4": aq4,
                "away_ot": aot, "away_total": atot,
            })
            gid += 1

        # 8 recent games for Home team so Last 8 Matches is populated
        for r_idx in range(8):
            dt = (now - timedelta(days=3 + r_idx * 4)).strftime("%Y-%m-%dT18:30:00Z")
            hq1, hq2, hq3, hq4, hot, htot = _gen_quarters(base + 3, var, rng, False)
            aq1, aq2, aq3, aq4, aot, atot = _gen_quarters(base - 2, var, rng, False)
            if country in ("Slovakia", "Bulgaria") and r_idx == 4:
                hq1 = hq2 = aq1 = aq2 = None
            games.append({
                "game_id": gid,
                "league_id": lid,
                "league_name": lname,
                "country": country,
                "season": "2026-2027",
                "game_date": dt,
                "status_short": "FT",
                "status_long": "Finished",
                "home_team_id": hid,
                "home_team_name": hname,
                "away_team_id": 5000 + idx * 10 + r_idx,
                "away_team_name": f"{country} Club {r_idx + 1}",
                "home_q1": hq1, "home_q2": hq2, "home_q3": hq3, "home_q4": hq4,
                "home_ot": hot, "home_total": htot,
                "away_q1": aq1, "away_q2": aq2, "away_q3": aq3, "away_q4": aq4,
                "away_ot": aot, "away_total": atot,
            })
            gid += 1

        # 8 recent games for Away team so Last 8 Matches is populated
        for r_idx in range(8):
            dt = (now - timedelta(days=4 + r_idx * 4)).strftime("%Y-%m-%dT18:00:00Z")
            hq1, hq2, hq3, hq4, hot, htot = _gen_quarters(base + 1, var, rng, False)
            aq1, aq2, aq3, aq4, aot, atot = _gen_quarters(base - 1, var, rng, False)
            games.append({
                "game_id": gid,
                "league_id": lid,
                "league_name": lname,
                "country": country,
                "season": "2026-2027",
                "game_date": dt,
                "status_short": "FT",
                "status_long": "Finished",
                "home_team_id": 6000 + idx * 10 + r_idx,
                "home_team_name": f"{country} Rivals {r_idx + 1}",
                "away_team_id": aid,
                "away_team_name": aname,
                "home_q1": hq1, "home_q2": hq2, "home_q3": hq3, "home_q4": hq4,
                "home_ot": hot, "home_total": htot,
                "away_q1": aq1, "away_q2": aq2, "away_q3": aq3, "away_q4": aq4,
                "away_ot": aot, "away_total": atot,
            })
            gid += 1

        if idx < 2:
            hq1, hq2 = 22, 19
            aq1, aq2 = 18, 20
            status_short, status_long = "Q2", "2nd Quarter"
            hq3 = hq4 = hot = aq3 = aq4 = aot = None
            htot, atot = hq1 + hq2, aq1 + aq2
        else:
            status_short, status_long = "NS", "Not Started"
            hq1 = hq2 = hq3 = hq4 = hot = htot = None
            aq1 = aq2 = aq3 = aq4 = aot = atot = None

        games.append({
            "game_id": gid,
            "league_id": lid,
            "league_name": lname,
            "country": country,
            "season": "2026-2027",
            "game_date": f"{today_str}T{14 + (idx % 8):02d}:00:00Z",
            "status_short": status_short,
            "status_long": status_long,
            "home_team_id": hid,
            "home_team_name": hname,
            "away_team_id": aid,
            "away_team_name": aname,
            "home_q1": hq1, "home_q2": hq2, "home_q3": hq3, "home_q4": hq4,
            "home_ot": hot, "home_total": htot,
            "away_q1": aq1, "away_q2": aq2, "away_q3": aq3, "away_q4": aq4,
            "away_ot": aot, "away_total": atot,
        })
        gid += 1

    return games
