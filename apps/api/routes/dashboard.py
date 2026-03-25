"""
/dashboard — Observability dashboard for executions, traces, and failures.
Renders an HTML dashboard showing execution history, success rates, and traces.
"""
from __future__ import annotations
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from typing import Any, Dict

router = APIRouter(prefix="/dashboard", tags=["observability"])

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>NeuroShell Dashboard</title>
<style>
  :root { --bg:#0f1117; --card:#1a1d2e; --border:#2a2d3e; --text:#e2e8f0;
          --green:#22c55e; --red:#ef4444; --yellow:#f59e0b; --blue:#3b82f6;
          --purple:#8b5cf6; --cyan:#06b6d4; }
  * { margin:0; padding:0; box-sizing:border-box; }
  body { background:var(--bg); color:var(--text); font-family:'Segoe UI',system-ui,sans-serif; }
  .header { background:var(--card); border-bottom:1px solid var(--border); padding:16px 24px;
             display:flex; align-items:center; gap:12px; }
  .logo { font-size:22px; font-weight:700; color:var(--cyan); letter-spacing:-0.5px; }
  .badge { background:var(--purple); color:#fff; font-size:11px; padding:2px 8px;
            border-radius:9999px; font-weight:600; }
  .main { padding:24px; max-width:1400px; margin:0 auto; }
  .stats { display:grid; grid-template-columns:repeat(4,1fr); gap:16px; margin-bottom:24px; }
  .stat-card { background:var(--card); border:1px solid var(--border); border-radius:12px;
                padding:20px; }
  .stat-label { font-size:12px; color:#94a3b8; text-transform:uppercase; letter-spacing:1px; }
  .stat-value { font-size:32px; font-weight:700; margin:8px 0 4px; }
  .stat-sub { font-size:12px; color:#64748b; }
  .green { color:var(--green); } .red { color:var(--red); }
  .yellow { color:var(--yellow); } .blue { color:var(--blue); }
  .grid2 { display:grid; grid-template-columns:2fr 1fr; gap:16px; margin-bottom:24px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:20px; }
  .card-title { font-size:14px; font-weight:600; color:#94a3b8; margin-bottom:16px;
                 text-transform:uppercase; letter-spacing:1px; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th { text-align:left; color:#64748b; font-size:11px; text-transform:uppercase;
        letter-spacing:1px; padding:8px 12px; border-bottom:1px solid var(--border); }
  td { padding:10px 12px; border-bottom:1px solid #1e2130; }
  tr:last-child td { border-bottom:none; }
  .pill { display:inline-block; padding:2px 10px; border-radius:9999px; font-size:11px;
           font-weight:600; }
  .pill-green { background:#14532d; color:var(--green); }
  .pill-red   { background:#450a0a; color:var(--red); }
  .pill-yellow{ background:#451a03; color:var(--yellow); }
  .pill-blue  { background:#1e3a5f; color:var(--blue); }
  .pill-purple{ background:#2e1065; color:var(--purple); }
  .bar-wrap { height:8px; background:#1e2130; border-radius:4px; overflow:hidden; }
  .bar { height:100%; border-radius:4px; transition:width 0.5s; }
  .mode-row { display:flex; align-items:center; gap:12px; margin-bottom:12px; }
  .mode-label { font-size:13px; width:80px; }
  .mode-count { font-size:13px; font-weight:600; margin-left:auto; }
  .live-dot { width:8px; height:8px; border-radius:50%; background:var(--green);
               animation:pulse 2s infinite; display:inline-block; margin-right:6px; }
  @keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.4} }
  .refresh-btn { margin-left:auto; background:var(--border); border:none; color:var(--text);
                  padding:6px 16px; border-radius:8px; cursor:pointer; font-size:13px; }
  .refresh-btn:hover { background:#2a2d3e; }
  .empty-state { text-align:center; color:#64748b; padding:40px; font-size:14px; }
  .connector-chip { background:#1e2130; padding:4px 10px; border-radius:6px; font-size:12px;
                     display:inline-block; margin:2px; }
</style>
</head>
<body>
<div class="header">
  <div class="logo">⚡ NeuroShell</div>
  <div class="badge">v15 Platform</div>
  <span style="color:#64748b;font-size:13px;margin-left:8px;">
    <span class="live-dot"></span>Live Dashboard
  </span>
  <button class="refresh-btn" onclick="location.reload()">↻ Refresh</button>
</div>
<div class="main">
  <div class="stats" id="stats">
    <div class="stat-card">
      <div class="stat-label">Total Executions</div>
      <div class="stat-value blue" id="total">—</div>
      <div class="stat-sub">All time</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Success Rate</div>
      <div class="stat-value green" id="rate">—</div>
      <div class="stat-sub">Last 100 executions</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Avg Duration</div>
      <div class="stat-value yellow" id="duration">—</div>
      <div class="stat-sub">Seconds</div>
    </div>
    <div class="stat-card">
      <div class="stat-label">Active Connectors</div>
      <div class="stat-value purple" id="connectors">—</div>
      <div class="stat-sub">Registered</div>
    </div>
  </div>
  <div class="grid2">
    <div class="card">
      <div class="card-title">Recent Executions</div>
      <div id="executions-table">
        <div class="empty-state">Loading execution history…</div>
      </div>
    </div>
    <div class="card">
      <div class="card-title">Execution Modes</div>
      <div id="modes-chart">
        <div class="empty-state">Loading…</div>
      </div>
    </div>
  </div>
  <div class="card">
    <div class="card-title">Platform Capabilities</div>
    <div id="capabilities"><div class="empty-state">Loading…</div></div>
  </div>
</div>
<script>
async function load() {
  // Load audit records
  const audit = await fetch('/dashboard/data').then(r=>r.json()).catch(()=>({}));
  const records = audit.records || [];
  const caps    = audit.capabilities || {};

  // Stats
  const total   = records.length;
  const success = records.filter(r=>r.status==='success').length;
  const rate    = total ? Math.round(success/total*100) : 0;
  const durations = records.map(r=>r.duration_s).filter(Boolean);
  const avg_dur = durations.length ? (durations.reduce((a,b)=>a+b,0)/durations.length).toFixed(2) : '—';

  document.getElementById('total').textContent = total;
  document.getElementById('rate').textContent  = total ? rate+'%' : '—';
  document.getElementById('duration').textContent = avg_dur;
  document.getElementById('connectors').textContent = (caps.connectors||[]).length;

  // Table
  if (records.length) {
    const rows = records.slice(0,20).map(r => {
      const pill = r.status==='success' ? 'pill-green' : r.status==='blocked' ? 'pill-yellow' : 'pill-red';
      const mode_pill = r.mode==='connect' ? 'pill-blue' : r.mode==='direct' ? 'pill-purple' : '';
      return `<tr>
        <td><code style="font-size:11px;color:#64748b">${(r.trace_id||r.record_id||'').slice(0,8)}</code></td>
        <td style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${r.action||'—'}</td>
        <td><span class="pill ${mode_pill}">${r.mode||'—'}</span></td>
        <td>${r.connector||r.capability||'—'}</td>
        <td><span class="pill ${pill}">${r.status}</span></td>
        <td style="color:#64748b">${r.duration_s ? r.duration_s+'s' : '—'}</td>
      </tr>`;
    }).join('');
    document.getElementById('executions-table').innerHTML =
      `<table><thead><tr><th>Trace</th><th>Action</th><th>Mode</th><th>Connector</th><th>Status</th><th>Duration</th></tr></thead><tbody>${rows}</tbody></table>`;
  } else {
    document.getElementById('executions-table').innerHTML =
      `<div class="empty-state">No executions yet. Run <code>neuro run "show files"</code> to start.</div>`;
  }

  // Mode distribution
  const modes = {connect:0, direct:0, blocked:0};
  records.forEach(r => { if(r.mode in modes) modes[r.mode]++; });
  const modeHTML = Object.entries(modes).map(([m, c]) => {
    const pct = total ? Math.round(c/total*100) : 0;
    const color = m==='connect' ? 'var(--blue)' : m==='direct' ? 'var(--purple)' : 'var(--yellow)';
    return `<div class="mode-row">
      <span class="mode-label">${m}</span>
      <div class="bar-wrap" style="flex:1"><div class="bar" style="width:${pct}%;background:${color}"></div></div>
      <span class="mode-count" style="color:${color}">${c}</span>
    </div>`;
  }).join('');
  document.getElementById('modes-chart').innerHTML = modeHTML || `<div class="empty-state">No data</div>`;

  // Capabilities
  const connList = (caps.connectors||[]).map(c=>`<span class="connector-chip">🔌 ${c}</span>`).join('');
  const wfList   = (caps.workflows||[]).map(w=>`<span class="connector-chip">⚡ ${w}</span>`).join('');
  const plugList = (caps.plugins||[]).map(p=>`<span class="connector-chip">🧩 ${p.name||p}</span>`).join('');
  document.getElementById('capabilities').innerHTML =
    `<div style="margin-bottom:12px"><div class="card-title" style="margin-bottom:8px">Connectors</div>${connList||'<span style="color:#64748b;font-size:13px">None configured</span>'}</div>
     <div style="margin-bottom:12px"><div class="card-title" style="margin-bottom:8px">Workflows</div>${wfList}</div>
     <div><div class="card-title" style="margin-bottom:8px">Plugins</div>${plugList||'<span style="color:#64748b;font-size:13px">No custom plugins registered</span>'}</div>`;
}
load();
</script>
</body>
</html>"""


@router.get("", response_class=HTMLResponse)
async def dashboard():
    """Serve the observability dashboard."""
    return HTMLResponse(content=DASHBOARD_HTML)


@router.get("/data")
async def dashboard_data():
    """Return dashboard data as JSON."""
    try:
        from neuroshell.audit.logger import get_audit_logger
        from neuroshell.connectors.registry import list_names
        from neuroshell.workflows.legal import LEGAL_WORKFLOWS
        from neuroshell.workflows.it_ops import IT_WORKFLOWS
        from neuroshell.workflows.email_automation import EMAIL_WORKFLOWS
        from neuroshell.plugins.registry import list_plugins

        records = get_audit_logger().get_recent(n=100)
        return {
            "records": records,
            "capabilities": {
                "connectors": list_names(),
                "workflows": list({**LEGAL_WORKFLOWS, **IT_WORKFLOWS, **EMAIL_WORKFLOWS}.keys()),
                "plugins": list_plugins(),
                "direct_modes": ["browser", "ssh", "local"],
            },
        }
    except Exception as e:
        return {"records": [], "capabilities": {}, "error": str(e)}
