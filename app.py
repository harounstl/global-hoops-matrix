# ... top imports and setup ...
app = FastAPI(...)

# ... your existing @app.get / @app.post routes ...

import csv
import io
from fastapi.responses import StreamingResponse
from db import get_conn


@app.get("/api/export-ledger")
def export_ledger():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM prediction_ledger ORDER BY game_date DESC").fetchall()
    conn.close()

    output = io.StringIO()
    columns = [
        "game_id", "game_date", "league_name", "country", "home_team", "away_team",
        "h1_line", "h1_pick", "h1_conf", "ft_line", "ft_pick", "ft_conf",
        "matrix_index", "prob_1", "prob_x", "prob_2",
        "actual_h1_total", "actual_ft_total", "actual_home_total", "actual_away_total",
        "h1_result", "ft_result", "status_short", "captured_at", "settled_at",
    ]
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(dict(r))

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=hoops_matrix_ledger.csv"},
    )
