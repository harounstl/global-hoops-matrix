let currentTier = "top5";
let currentSort = "overall";
let cachedPredictions = [];
let activeDetail = null;
const followedMatches = new Set();

function initials(name = "") {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map(w => w[0].toUpperCase())
    .join("") || "BB";
}

function formatIndex(val) {
  if (val == null || Number.isNaN(Number(val))) return "—";
  const num = Number(val);
  return (num > 0 ? "+" : "") + num.toFixed(2);
}

function formatEatTime(isoStr = "") {
  const hhmm = (isoStr || "").slice(11, 16);
  return hhmm ? `${hhmm} EAT` : "18:00 EAT";
}

function formatEatDateTime(isoStr = "") {
  if (!isoStr) return "";
  const datePart = isoStr.slice(0, 10);
  const timePart = isoStr.slice(11, 16);
  return timePart ? `${datePart} | ${timePart} EAT` : datePart;
}

function normCdf(x, mean, std) {
  const z = (x - mean) / Math.max(std, 1e-6);
  const sign = z < 0 ? -1 : 1;
  const az = Math.abs(z) / Math.SQRT2;
  const t = 1 / (1 + 0.3275911 * az);
  const erf = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * Math.exp(-az * az);
  return 0.5 * (1 + sign * erf);
}

async function fetchLive() {
  try {
    const res = await fetch("/api/live");
    const games = await res.json();
    const grid = document.getElementById("live-grid");
    if (!games.length) {
      grid.innerHTML = `<div class="live-card"><p class="q-line">No live or upcoming fixtures right now.</p></div>`;
      return;
    }
    grid.innerHTML = games.slice(0, 6).map(g => {
      const isLive = g.status_short !== "NS";
      const hTotal = g.home_total ?? "-";
      const aTotal = g.away_total ?? "-";
      const qStr = isLive
        ? `Q1: ${g.home_q1 ?? "-"}-${g.away_q1 ?? "-"} | Q2: ${g.home_q2 ?? "-"}-${g.away_q2 ?? "-"}`
        : `Tip-off: ${formatEatTime(g.game_date)}`;
      return `
        <div class="live-card" onclick="openMatchDetail(${g.game_id})">
          <div class="live-meta">
            <span>${g.country || ""} &bull; ${g.league_name}</span>
            <span class="${isLive ? "status-live" : ""}">${g.status_short}</span>
          </div>
          <div class="score-row"><span>${g.home_team_name}</span><span>${hTotal}</span></div>
          <div class="score-row"><span>${g.away_team_name}</span><span>${aTotal}</span></div>
          <div class="q-line">${qStr}</div>
        </div>
      `;
    }).join("");
  } catch (err) {
    console.error("Live fetch error:", err);
  }
}

async function fetchPredictions(tier = currentTier, sort = currentSort) {
  try {
    const res = await fetch(`/api/predictions?tier=${tier}&sort=${sort}`);
    cachedPredictions = await res.json();
    renderPredictions();
  } catch (err) {
    console.error("Predictions fetch error:", err);
  }
}

function renderPredictions() {
  const q = document.getElementById("search-input").value.trim().toLowerCase();
  const container = document.getElementById("predictions-container");
  const filtered = cachedPredictions.filter(p => {
    if (!q) return true;
    return (
      (p.home_team || "").toLowerCase().includes(q) ||
      (p.away_team || "").toLowerCase().includes(q) ||
      (p.league_name || "").toLowerCase().includes(q) ||
      (p.country || "").toLowerCase().includes(q)
    );
  });

  if (!filtered.length) {
    container.innerHTML = `<div class="league-group"><div class="matrix-match-row"><div class="matrix-upper"><p class="q-line">No matching predictions found.</p></div></div></div>`;
    return;
  }

  const groups = new Map();
  for (const p of filtered) {
    const key = `${(p.country || "GLOBAL").toUpperCase()}: ${(p.league_name || "LEAGUE").toUpperCase()}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(p);
  }

  let html = "";
  for (const [leagueTitle, items] of groups.entries()) {
    const rowsHtml = items.map(p => {
      const idxNum = Number(p.matrix_index ?? 0);
      const idxClass = idxNum >= 0 ? "index-pos" : "index-neg";
      const winnerCode = idxNum >= 0 ? "1" : "2";
      const circleClass = idxNum >= 0 ? "outcome-1" : "outcome-2";
      const p1 = Number(p.prob_1 ?? 50);
      const px = Number(p.prob_x ?? 3);
      const p2 = Number(p.prob_2 ?? 47);
      const kickoff = formatEatTime(p.game_date);
      const h1Tag = p.h1_available ? "1H" : "1H Est.";

      return `
        <div class="matrix-match-row" onclick="openMatchDetail(${p.game_id})">
          <div class="matrix-upper">
            <div class="time-col">
              <span>${kickoff}</span>
              <span class="star-muted">&#9734;</span>
            </div>
            <div class="teams-stack">
              <div class="team-line">
                <span class="team-crest">${initials(p.home_team)}</span>
                <span>${p.home_team}</span>
              </div>
              <div class="team-line">
                <span class="team-crest">${initials(p.away_team)}</span>
                <span>${p.away_team}</span>
              </div>
            </div>
            <div class="outcome-circle ${circleClass}">${winnerCode}</div>
            <div class="scores-stack">
              <span class="score-proj">${Number(p.ft_home_proj).toFixed(0)}</span>
              <span class="score-proj">${Number(p.ft_away_proj).toFixed(0)}</span>
            </div>
          </div>

          <div class="matrix-strip">
            <div class="matrix-picks-hint">
              <span class="pick-chip">${h1Tag}: O ${Number(p.h1_line).toFixed(1)} (${p.h1_conf}%)</span>
              <span class="pick-chip">FT: O ${Number(p.ft_line).toFixed(1)} (${p.ft_conf}%)</span>
            </div>

            <div class="matrix-index-group">
              <span class="matrix-label">INDEX:</span>
              <span class="matrix-index-val ${idxClass}">${formatIndex(idxNum)}</span>
            </div>

            <div class="matrix-probs-group">
              <span class="prob-item"><span class="prob-key">1:</span><span class="prob-pct ${p1 >= p2 ? "lead-prob" : ""}">${p1}%</span></span>
              <span class="prob-item"><span class="prob-key">X:</span><span class="prob-pct">${px}%</span></span>
              <span class="prob-item"><span class="prob-key">2:</span><span class="prob-pct ${p2 > p1 ? "lead-prob" : ""}">${p2}%</span></span>
            </div>
          </div>
        </div>
      `;
    }).join("");

    html += `
      <div class="league-group">
        <div class="league-bar">
          <div class="league-bar-left">
            <span class="league-badge-icon">&#9917;</span>
            <span>${leagueTitle}</span>
          </div>
          <span class="star-muted">&#9734;</span>
        </div>
        ${rowsHtml}
      </div>
    `;
  }

  container.innerHTML = html;
}

function updateSliderRow(key, newLine) {
  if (!activeDetail || !activeDetail.under_over || !activeDetail.under_over[key]) return;
  const spec = activeDetail.under_over[key];
  const minVal = Math.max(20, Math.floor(spec.mean - 35));
  const maxVal = Math.ceil(spec.mean + 35);
  const clamped = Math.min(maxVal, Math.max(minVal, Number((Math.round(newLine * 2) / 2).toFixed(1))));
  spec.line = clamped;

  const underPct = Math.round(normCdf(clamped, spec.mean, spec.std) * 100);
  const overPct = Math.max(0, 100 - underPct);

  const slider = document.getElementById(`uo-slider-${key}`);
  const lineEl = document.getElementById(`uo-line-${key}`);
  const underEl = document.getElementById(`uo-under-${key}`);
  const overEl = document.getElementById(`uo-over-${key}`);

  if (slider) slider.value = clamped;
  if (lineEl) lineEl.textContent = clamped.toFixed(1);
  if (underEl) underEl.textContent = `U ${underPct}%`;
  if (overEl) overEl.textContent = `O ${overPct}%`;
}

function stepSlider(key, delta) {
  if (!activeDetail || !activeDetail.under_over || !activeDetail.under_over[key]) return;
  updateSliderRow(key, activeDetail.under_over[key].line + delta);
}

function renderLast8List(items = []) {
  if (!items.length) {
    return `<p class="q-line">No recent finished matches in history.</p>`;
  }
  return items.map(m => `
    <div class="last8-row">
      <span class="venue-tag">${m.venue}</span>
      <span class="last8-date">${m.date_short}</span>
      <span class="last8-opp">${m.opponent}</span>
      <span class="last8-score ${m.won ? "score-win" : "score-loss"}">${m.score_str}</span>
    </div>
  `).join("");
}

function renderFormDots(dots = []) {
  if (!dots.length) return "";
  return `<div class="form-dots">${dots.map(w => `<span class="dot ${w ? "dot-w" : "dot-l"}"></span>`).join("")}</div>`;
}

async function openMatchDetail(gameId) {
  const backdrop = document.getElementById("match-detail-backdrop");
  const body = document.getElementById("detail-body");
  const leagueTag = document.getElementById("detail-league-label");
  const followBtn = document.getElementById("follow-match-btn");

  backdrop.classList.remove("hidden");
  backdrop.setAttribute("aria-hidden", "false");
  body.innerHTML = `<div class="analytics-card"><p class="q-line">Loading match analytics...</p></div>`;

  try {
    const res = await fetch(`/api/match/${gameId}`);
    if (!res.ok) throw new Error("Match not found");
    const d = await res.json();
    activeDetail = d;

    leagueTag.textContent = `${d.country ? d.country + " - " : ""}${d.league_name}`;
    const isFollowed = followedMatches.has(d.game_id);
    followBtn.classList.toggle("active", isFollowed);
    followBtn.innerHTML = `${isFollowed ? "&#9733;" : "&#9734;"} ${isFollowed ? "Following" : "Follow match"}`;

    const dtFormatted = formatEatDateTime(d.game_date);
    const hasHistory = d.has_history !== false && d.under_over != null;
    const scoreDisplay = (d.home_total != null && d.away_total != null)
      ? `${d.home_total} : ${d.away_total}`
      : hasHistory
        ? `${Number(d.under_over.home.line).toFixed(0)} : ${Number(d.under_over.away.line).toFixed(0)}`
        : "— : —";

    const formHomeVal = d.calc_form_home != null ? Number(d.calc_form_home) : 0;
    const formAwayVal = d.calc_form_away != null ? Number(d.calc_form_away) : 0;
    const formMin = Math.min(-15, formHomeVal, formAwayVal);
    const formMax = Math.max(15, formHomeVal, formAwayVal);
    const formSpan = Math.max(1, formMax - formMin);
    const formHomePct = Math.min(100, Math.max(5, ((formHomeVal - formMin) / formSpan) * 100));

    const pwrHomeVal = d.team_power_home != null ? Number(d.team_power_home) : 0;
    const pwrAwayVal = d.team_power_away != null ? Number(d.team_power_away) : 0;
    const pwrMin = Math.min(-25, pwrHomeVal, pwrAwayVal);
    const pwrMax = Math.max(25, pwrHomeVal, pwrAwayVal);
    const pwrSpan = Math.max(1, pwrMax - pwrMin);
    const pwrHomePct = Math.min(100, Math.max(5, ((pwrHomeVal - pwrMin) / pwrSpan) * 100));

    const uoKeys = [
      { key: "total", title: "Total", min: 90, max: 230 },
      { key: "home", title: d.home_team, min: 45, max: 130 },
      { key: "away", title: d.away_team, min: 45, max: 130 },
    ];

    const slidersHtml = hasHistory
      ? uoKeys.map(cfg => {
          const spec = d.under_over[cfg.key];
          const uPct = Math.round(normCdf(spec.line, spec.mean, spec.std) * 100);
          const oPct = Math.max(0, 100 - uPct);
          return `
            <div class="uo-row">
              <div class="uo-row-top">
                <span>${cfg.title}</span>
                <span class="q-line">Proj: ${spec.mean}</span>
              </div>
              <div class="uo-controls">
                <button type="button" class="step-btn" onclick="stepSlider('${cfg.key}', -0.5)">-</button>
                <input id="uo-slider-${cfg.key}" class="uo-slider" type="range" min="${cfg.min}" max="${cfg.max}" step="0.5" value="${spec.line}" oninput="updateSliderRow('${cfg.key}', this.value)" />
                <button type="button" class="step-btn" onclick="stepSlider('${cfg.key}', 0.5)">+</button>
                <span id="uo-line-${cfg.key}" class="uo-line-val">${Number(spec.line).toFixed(1)}</span>
                <span id="uo-under-${cfg.key}" class="uo-badge uo-under">U ${uPct}%</span>
                <span id="uo-over-${cfg.key}" class="uo-badge uo-over">O ${oPct}%</span>
              </div>
            </div>
          `;
        }).join("")
      : `<p class="q-line">No prior match or H2H history available yet.</p>`;

    body.innerHTML = `
      <div class="hero-card">
        <div class="hero-dt">${dtFormatted}</div>
        <div class="hero-teams-grid">
          <div class="hero-team-box">
            <div class="hero-logo">${initials(d.home_team)}</div>
            <div class="hero-team-name">${d.home_team}</div>
            ${renderFormDots(d.home_form_dots)}
          </div>
          <div>
            <div class="hero-score">${scoreDisplay}</div>
            <div class="hero-tip-pill">${d.ft_pick || (hasHistory ? "TIP" : "No history")}</div>
          </div>
          <div class="hero-team-box">
            <div class="hero-logo">${initials(d.away_team)}</div>
            <div class="hero-team-name">${d.away_team}</div>
            ${renderFormDots(d.away_form_dots)}
          </div>
        </div>
      </div>

      <div class="analytics-card">
        <div class="analytics-title">&#129504; Matrix Analytics (1H &amp; FT Overs)</div>
        <div class="matrix-split-row">
          <div class="index-tile">
            <div class="index-tile-val">${hasHistory ? formatIndex(d.matrix_index) : "—"}</div>
            <div class="index-tile-lbl">INDEX</div>
          </div>
          <div class="prob-tile">
            <div class="prob-tile-key">1</div>
            <div class="prob-tile-val">${hasHistory && d.prob_1 != null ? `${d.prob_1}%` : "—"}</div>
          </div>
          <div class="prob-tile">
            <div class="prob-tile-key">X</div>
            <div class="prob-tile-val">${hasHistory && d.prob_x != null ? `${d.prob_x}%` : "—"}</div>
          </div>
          <div class="prob-tile">
            <div class="prob-tile-key">2</div>
            <div class="prob-tile-val">${hasHistory && d.prob_2 != null ? `${d.prob_2}%` : "—"}</div>
          </div>
        </div>

        <div class="metric-bar-block">
          <div class="metric-bar-header">
            <span>${hasHistory && d.calc_form_home != null ? Number(d.calc_form_home).toFixed(2) : "—"}</span>
            <span>Calculated Form</span>
            <span>${hasHistory && d.calc_form_away != null ? Number(d.calc_form_away).toFixed(2) : "—"}</span>
          </div>
          <div class="metric-bar-track">
            <div class="metric-bar-fill" style="width:${hasHistory ? formHomePct : 0}%"></div>
          </div>
        </div>

        <div class="metric-bar-block">
          <div class="metric-bar-header">
            <span>${hasHistory && d.team_power_home != null ? Number(d.team_power_home).toFixed(2) : "—"}</span>
            <span>Team Power</span>
            <span>${hasHistory && d.team_power_away != null ? Number(d.team_power_away).toFixed(2) : "—"}</span>
          </div>
          <div class="metric-bar-track">
            <div class="metric-bar-fill" style="width:${hasHistory ? pwrHomePct : 0}%"></div>
          </div>
        </div>
      </div>

      <div class="analytics-card">
        <div class="analytics-title">&#127936; Points Under/Over</div>
        ${slidersHtml}
      </div>

      <div class="analytics-card">
        <div class="analytics-title">&#128197; Last 8 Matches</div>
        <div class="last8-team-title">${d.home_team}</div>
        ${renderLast8List(d.home_last8)}
        <div class="last8-team-title">${d.away_team}</div>
        ${renderLast8List(d.away_last8)}
      </div>
    `;
  } catch (err) {
    body.innerHTML = `<div class="analytics-card"><p class="q-line">Could not load match detail: ${err.message}</p></div>`;
  }
}

function closeMatchDetail() {
  const backdrop = document.getElementById("match-detail-backdrop");
  backdrop.classList.add("hidden");
  backdrop.setAttribute("aria-hidden", "true");
  activeDetail = null;
}

document.getElementById("close-detail-btn").addEventListener("click", closeMatchDetail);
document.getElementById("match-detail-backdrop").addEventListener("click", e => {
  if (e.target.id === "match-detail-backdrop") closeMatchDetail();
});
document.getElementById("follow-match-btn").addEventListener("click", () => {
  if (!activeDetail) return;
  const id = activeDetail.game_id;
  if (followedMatches.has(id)) {
    followedMatches.delete(id);
  } else {
    followedMatches.add(id);
  }
  const btn = document.getElementById("follow-match-btn");
  const isFollowed = followedMatches.has(id);
  btn.classList.toggle("active", isFollowed);
  btn.innerHTML = `${isFollowed ? "&#9733;" : "&#9734;"} ${isFollowed ? "Following" : "Follow match"}`;
});

document.querySelectorAll(".tab").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentTier = btn.dataset.tier;
    fetchPredictions(currentTier, currentSort);
  });
});

document.querySelectorAll(".sort-btn").forEach(btn => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".sort-btn").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    currentSort = btn.dataset.sort;
    fetchPredictions(currentTier, currentSort);
  });
});

document.getElementById("search-input").addEventListener("input", renderPredictions);

document.getElementById("sync-btn").addEventListener("click", async () => {
  const btn = document.getElementById("sync-btn");
  const badge = document.getElementById("last-sync");
  btn.disabled = true;
  btn.textContent = "Syncing...";
  try {
    const res = await fetch("/api/sync", { method: "POST" });
    const data = await res.json();
    badge.textContent = `Mode: ${data.sync.mode} (${data.predictions_count} games)`;
    await fetchLive();
    await fetchPredictions(currentTier, currentSort);
  } catch (err) {
    badge.textContent = "Sync failed";
  } finally {
    btn.disabled = false;
    btn.textContent = "Sync Live Data";
  }
});

fetchLive();
fetchPredictions(currentTier, currentSort);
setInterval(fetchLive, 60000);
