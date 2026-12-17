"""
FastAPI backend + static frontend serving the Global Basketball Predictor
focused strictly on Halftime (H1) & Full-Time (+ OT) Overs
(excluding USA, China, Brazil, Australia, Korea, and Japan),
with matrix strip and match-detail analytics view.
"""
from pathlib import Path
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from db import init_db, get_conn
from fetcher import sync_all
from engine import compute_predictions, get_match_detail

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Global Basketball Predictor (H1 & FT Overs)", version="2.5.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

SORT_COLUMNS = {
    "overall": "overall_conf DESC",
    "h1": "h1_conf DESC, overall_conf DESC",
    "ft": "ft_conf DESC, overall_conf DESC",
}


@app.on_event("startup")
def startup():
    init_db()
    sync_all()
    compute_predictions()


@app.get("/")
def serve_dashboard():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.post("/api/sync")
def trigger_sync():
    sync_info = sync_all()
    preds = compute_predictions()
    return {"sync": sync_info, "predictions_count": len(preds)}


@app.get("/api/predictions")
def get_predictions(
    tier: str = Query("all", pattern="^(top5|top10|all)$"),
    sort: str = Query("overall", pattern="^(overall|h1|ft)$"),
):
    order_clause = SORT_COLUMNS.get(sort, "overall_conf DESC")
    conn = get_conn()
    if tier == "top5":
        rows = conn.execute(
            f"SELECT * FROM predictions ORDER BY {order_clause} LIMIT 5"
        ).fetchall()
    elif tier == "top10":
        rows = conn.execute(
            f"SELECT * FROM predictions ORDER BY {order_clause} LIMIT 10"
        ).fetchall()
    else:
        rows = conn.execute(
            f"SELECT * FROM predictions ORDER BY {order_clause}"
        ).fetchall()
    conn.close()
    return JSONResponse([dict(r) for r in rows])


@app.get("/api/live")
def get_live_games():
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT * FROM games
        WHERE status_short != 'FT'
        ORDER BY game_date ASC
        """
    ).fetchall()
    conn.close()
    return JSONResponse([dict(r) for r in rows])


@app.get("/api/match/{game_id}")
def get_match_detail_endpoint(game_id: int):
    detail = get_match_detail(game_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Match not found")
    return JSONResponse(detail)
