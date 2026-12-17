# Global Basketball Predictor (Halftime & Full-Time Overs + Matrix Layout)

FastAPI + SQLite (WAL) + HTML/CSS/JS project wired to **API-SPORTS Basketball v1** with built-in offline mock/fallback data, featuring:
- **Matrix Match List:** League header bars, stacked home/away teams with outcome badges (`1` / `2`) and scores, and right-aligned `INDEX` + `1: %  X: %  2: %` strips.
- **Interactive Match Detail Drawer/View:** Clicking any match opens the hero header, `INDEX` & `1 / X / 2` probability block, **Calculated Form** and **Team Power** comparison bars, interactive **Points Under/Over** sliders (`Total`, `Home`, `Away`) with live Under/Over percentages, and **Last 8 Matches** for both teams.
- **Strict Region Exclusions:** Filters out **USA**, **China**, **Brazil**, **Australia**, **Korea**, and **Japan**.

## Quick Start
```bash
pip install -r requirements.txt
cp .env.example .env
uvicorn app:app --reload --port 8000
```
