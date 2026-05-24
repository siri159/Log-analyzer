"""
dashboard.py — generates a self-contained HTML dashboard from an AnalyticsReport.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from analytics import AnalyticsReport


def _fmt_ms(ms: Optional[float]) -> str:
    if ms is None:
        return "—"
    if ms >= 1000:
        return f"{ms/1000:.2f}s"
    return f"{ms:.0f}ms"


def _fmt_dt(dt: Optional[datetime]) -> str:
    if dt is None:
        return "—"
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def generate_html(report: AnalyticsReport) -> str:
    # Prepare timeline JSON data
    timeline_labels = [w.window_start.strftime("%H:%M") for w in report.timeline]
    timeline_counts  = [w.request_count for w in report.timeline]
    timeline_errors  = [w.error_count for w in report.timeline]
    timeline_latency = [round(w.avg_ms, 1) for w in report.timeline]

    # Status pie data
    status_labels = [str(s.code) if s.code > 0 else "missing" for s in report.status_distribution[:8]]
    status_counts  = [s.count for s in report.status_distribution[:8]]

    status_colors = []
    for s in report.status_distribution[:8]:
        if s.code >= 500:
            status_colors.append("#ef4444")
        elif s.code >= 400:
            status_colors.append("#f59e0b")
        elif s.code >= 300:
            status_colors.append("#8b5cf6")
        elif s.code >= 200:
            status_colors.append("#10b981")
        else:
            status_colors.append("#6b7280")

    # Endpoint table rows
    ep_rows = ""
    for ep in report.top_endpoints_by_volume:
        err_class = "text-red-400" if ep.error_rate >= 20 else "text-yellow-400" if ep.error_rate >= 5 else "text-emerald-400"
        p95_class = "text-red-400" if ep.p95_ms >= 2000 else "text-yellow-400" if ep.p95_ms >= 500 else "text-slate-300"
        ep_rows += f"""
        <tr class="border-b border-slate-700 hover:bg-slate-700/30 transition-colors">
          <td class="px-4 py-2 font-mono text-sm">{ep.method}</td>
          <td class="px-4 py-2 font-mono text-sm text-blue-300">{ep.path}</td>
          <td class="px-4 py-2 text-right">{ep.count:,}</td>
          <td class="px-4 py-2 text-right {err_class}">{ep.error_rate:.1f}%</td>
          <td class="px-4 py-2 text-right">{_fmt_ms(ep.p50_ms)}</td>
          <td class="px-4 py-2 text-right {p95_class}">{_fmt_ms(ep.p95_ms)}</td>
          <td class="px-4 py-2 text-right">{_fmt_ms(ep.p99_ms)}</td>
        </tr>"""

    # Slowest endpoint rows
    slow_rows = ""
    for ep in report.slowest_endpoints:
        p95_class = "text-red-400" if ep.p95_ms >= 2000 else "text-yellow-400" if ep.p95_ms >= 500 else "text-slate-300"
        slow_rows += f"""
        <tr class="border-b border-slate-700 hover:bg-slate-700/30 transition-colors">
          <td class="px-4 py-2 font-mono text-sm">{ep.method} {ep.path}</td>
          <td class="px-4 py-2 text-right {p95_class}">{_fmt_ms(ep.p95_ms)}</td>
          <td class="px-4 py-2 text-right">{_fmt_ms(ep.p99_ms)}</td>
          <td class="px-4 py-2 text-right">{_fmt_ms(ep.avg_ms)}</td>
          <td class="px-4 py-2 text-right">{ep.count:,}</td>
          <td class="px-4 py-2 text-right">{ep.error_rate:.1f}%</td>
        </tr>"""

    # Alerts HTML
    alert_html = ""
    for a in report.alerts:
        if "🔴" in a:
            cls = "bg-red-900/40 border-red-500 text-red-200"
        elif "🟡" in a:
            cls = "bg-yellow-900/40 border-yellow-500 text-yellow-200"
        else:
            cls = "bg-emerald-900/40 border-emerald-500 text-emerald-200"
        alert_html += f'<div class="border-l-4 {cls} px-4 py-2 rounded text-sm">{a}</div>\n'

    # IP table
    ip_rows = ""
    for ip in report.top_ips_by_volume:
        methods = ", ".join(f"{m}:{c}" for m, c in ip.methods.most_common(3))
        ip_rows += f"""
        <tr class="border-b border-slate-700 hover:bg-slate-700/30 transition-colors">
          <td class="px-4 py-2 font-mono text-sm text-blue-300">{ip.ip}</td>
          <td class="px-4 py-2 text-right">{ip.count:,}</td>
          <td class="px-4 py-2 text-right text-red-400">{ip.error_count:,}</td>
          <td class="px-4 py-2 text-sm text-slate-400">{methods}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Log Analyzer Dashboard</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<script src="https://cdnjs.cloudflare.com/ajax/libs/alpinejs/3.13.3/cdn.min.js" defer></script>
<style>
  @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Inter:wght@300;400;500;600&display=swap');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Inter', sans-serif; background: #0f172a; color: #e2e8f0; min-height: 100vh; }}
  .mono {{ font-family: 'JetBrains Mono', monospace; }}
  ::-webkit-scrollbar {{ width: 6px; height: 6px; }}
  ::-webkit-scrollbar-track {{ background: #1e293b; }}
  ::-webkit-scrollbar-thumb {{ background: #475569; border-radius: 3px; }}
  .stat-card {{ background: #1e293b; border: 1px solid #334155; border-radius: 12px; padding: 20px; }}
  .stat-card:hover {{ border-color: #475569; transition: border-color 0.2s; }}
  table {{ width: 100%; border-collapse: collapse; }}
  th {{ text-align: left; padding: 10px 16px; font-size: 0.75rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.05em; color: #94a3b8; background: #0f172a; border-bottom: 1px solid #334155; }}
  th:not(:first-child) {{ text-align: right; }}
  .section-title {{ font-size: 0.875rem; font-weight: 600; text-transform: uppercase; letter-spacing: 0.1em; color: #64748b; margin-bottom: 12px; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75rem; font-weight: 600; }}
</style>
</head>
<body>

<!-- Header -->
<div style="background: #1e293b; border-bottom: 1px solid #334155; padding: 16px 32px; display: flex; align-items: center; gap: 16px;">
  <div>
    <div style="font-size: 1.25rem; font-weight: 700; color: #f8fafc; letter-spacing: -0.02em;">
      Log Analyzer
    </div>
    <div style="font-size: 0.8rem; color: #64748b; font-family: 'JetBrains Mono', monospace;">
      {_fmt_dt(report.time_range_start)} → {_fmt_dt(report.time_range_end)}
    </div>
  </div>
  <div style="margin-left: auto; display: flex; gap: 24px; text-align: right;">
    <div>
      <div style="font-size: 1.5rem; font-weight: 700; color: #38bdf8;">{report.total_parsed:,}</div>
      <div style="font-size: 0.75rem; color: #64748b;">Parsed</div>
    </div>
    <div>
      <div style="font-size: 1.5rem; font-weight: 700; color: {'#ef4444' if report.server_error_rate_pct >= 5 else '#f59e0b' if report.server_error_rate_pct >= 1 else '#10b981'};">{report.error_rate_pct:.1f}%</div>
      <div style="font-size: 0.75rem; color: #64748b;">Error Rate</div>
    </div>
    <div>
      <div style="font-size: 1.5rem; font-weight: 700; color: {'#ef4444' if (report.global_p95_ms or 0) >= 2000 else '#f59e0b' if (report.global_p95_ms or 0) >= 500 else '#10b981'};">{_fmt_ms(report.global_p95_ms)}</div>
      <div style="font-size: 0.75rem; color: #64748b;">p95 Latency</div>
    </div>
    <div>
      <div style="font-size: 1.5rem; font-weight: 700; color: {'#10b981' if report.parse_rate_pct >= 90 else '#f59e0b'};">{report.parse_rate_pct:.1f}%</div>
      <div style="font-size: 0.75rem; color: #64748b;">Parse Rate</div>
    </div>
  </div>
</div>

<div style="padding: 24px 32px; max-width: 1600px; margin: 0 auto;">

  <!-- Alerts -->
  <div style="margin-bottom: 24px;">
    <div class="section-title">Alerts</div>
    <div style="display: flex; flex-direction: column; gap: 8px;">
      {alert_html}
    </div>
  </div>

  <!-- Stat Cards Row -->
  <div style="display: grid; grid-template-columns: repeat(5, 1fr); gap: 16px; margin-bottom: 24px;">
    <div class="stat-card">
      <div style="font-size: 0.75rem; color: #64748b; margin-bottom: 4px;">p50 Latency</div>
      <div style="font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: #10b981;">{_fmt_ms(report.global_p50_ms)}</div>
    </div>
    <div class="stat-card">
      <div style="font-size: 0.75rem; color: #64748b; margin-bottom: 4px;">p95 Latency</div>
      <div style="font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: {'#ef4444' if (report.global_p95_ms or 0) >= 2000 else '#f59e0b' if (report.global_p95_ms or 0) >= 500 else '#10b981'};">{_fmt_ms(report.global_p95_ms)}</div>
    </div>
    <div class="stat-card">
      <div style="font-size: 0.75rem; color: #64748b; margin-bottom: 4px;">p99 Latency</div>
      <div style="font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: {'#ef4444' if (report.global_p99_ms or 0) >= 5000 else '#f59e0b' if (report.global_p99_ms or 0) >= 1000 else '#10b981'};">{_fmt_ms(report.global_p99_ms)}</div>
    </div>
    <div class="stat-card">
      <div style="font-size: 0.75rem; color: #64748b; margin-bottom: 4px;">5xx Error Rate</div>
      <div style="font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: {'#ef4444' if report.server_error_rate_pct >= 5 else '#f59e0b' if report.server_error_rate_pct >= 1 else '#10b981'};">{report.server_error_rate_pct:.1f}%</div>
    </div>
    <div class="stat-card">
      <div style="font-size: 0.75rem; color: #64748b; margin-bottom: 4px;">Throughput</div>
      <div style="font-size: 1.75rem; font-weight: 700; font-family: 'JetBrains Mono', monospace; color: #38bdf8;">{f"{report.requests_per_second:.2f}/s" if report.requests_per_second else "—"}</div>
    </div>
  </div>

  <!-- Charts Row -->
  <div style="display: grid; grid-template-columns: 2fr 1fr; gap: 16px; margin-bottom: 24px;">
    <div class="stat-card">
      <div class="section-title">Traffic Timeline</div>
      <canvas id="timelineChart" height="120"></canvas>
    </div>
    <div class="stat-card">
      <div class="section-title">Status Distribution</div>
      <canvas id="statusChart" height="120"></canvas>
    </div>
  </div>

  <!-- Endpoints by Volume -->
  <div class="stat-card" style="margin-bottom: 24px; overflow-x: auto;">
    <div class="section-title">Top Endpoints by Volume</div>
    <table>
      <thead><tr>
        <th>Method</th><th>Path</th><th>Requests</th><th>Error %</th><th>p50</th><th>p95</th><th>p99</th>
      </tr></thead>
      <tbody>{ep_rows}</tbody>
    </table>
  </div>

  <!-- 2-col bottom -->
  <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px;">
    <!-- Slowest endpoints -->
    <div class="stat-card" style="overflow-x: auto;">
      <div class="section-title">Slowest Endpoints (p95)</div>
      <table>
        <thead><tr><th>Endpoint</th><th>p95</th><th>p99</th><th>avg</th><th>Reqs</th><th>Err%</th></tr></thead>
        <tbody>{slow_rows}</tbody>
      </table>
    </div>
    <!-- Top IPs -->
    <div class="stat-card" style="overflow-x: auto;">
      <div class="section-title">Top IPs by Volume</div>
      <table>
        <thead><tr><th>IP Address</th><th>Requests</th><th>Errors</th><th>Methods</th></tr></thead>
        <tbody>{ip_rows}</tbody>
      </table>
    </div>
  </div>

  <!-- Parse quality -->
  <div class="stat-card">
    <div class="section-title">Parse Quality</div>
    <div style="display: flex; gap: 32px; flex-wrap: wrap;">
      <div><span style="color: #64748b;">Total lines:</span> <span class="mono" style="color: #f8fafc;">{report.total_parsed + report.total_skipped:,}</span></div>
      <div><span style="color: #64748b;">Parsed:</span> <span class="mono" style="color: #10b981;">{report.total_parsed:,}</span></div>
      <div><span style="color: #64748b;">Skipped blank:</span> <span class="mono" style="color: #64748b;">{report.skipped_blank:,}</span></div>
      <div><span style="color: #64748b;">Skipped unrecognised:</span> <span class="mono" style="color: #f59e0b;">{report.skipped_unrecognised:,}</span></div>
      <div><span style="color: #64748b;">Standard format:</span> <span class="mono" style="color: #38bdf8;">{report.format_breakdown.standard:,}</span></div>
      <div><span style="color: #64748b;">JSON format:</span> <span class="mono" style="color: #a78bfa;">{report.format_breakdown.json_format:,}</span></div>
    </div>
  </div>

</div><!-- /main -->

<script>
const tlLabels = {json.dumps(timeline_labels)};
const tlCounts = {json.dumps(timeline_counts)};
const tlErrors = {json.dumps(timeline_errors)};
const tlLatency = {json.dumps(timeline_latency)};

// Downsample for readability if too many points
function downsample(arr, maxPts) {{
  if (arr.length <= maxPts) return arr;
  const step = Math.ceil(arr.length / maxPts);
  return arr.filter((_, i) => i % step === 0);
}}
const maxPts = 120;
const dsLabels  = downsample(tlLabels, maxPts);
const dsCounts  = downsample(tlCounts, maxPts);
const dsErrors  = downsample(tlErrors, maxPts);
const dsLatency = downsample(tlLatency, maxPts);

const chartDefaults = {{
  responsive: true,
  plugins: {{ legend: {{ labels: {{ color: '#94a3b8', font: {{ size: 11 }} }} }} }},
  scales: {{
    x: {{ ticks: {{ color: '#64748b', maxTicksLimit: 10, font: {{ size: 10 }} }}, grid: {{ color: '#1e293b' }} }},
    y: {{ ticks: {{ color: '#64748b', font: {{ size: 10 }} }}, grid: {{ color: '#334155' }} }}
  }}
}};

// Timeline chart
new Chart(document.getElementById('timelineChart'), {{
  type: 'line',
  data: {{
    labels: dsLabels,
    datasets: [
      {{ label: 'Requests', data: dsCounts, borderColor: '#38bdf8', backgroundColor: 'rgba(56,189,248,0.1)', fill: true, tension: 0.3, pointRadius: 0, borderWidth: 2 }},
      {{ label: 'Errors',   data: dsErrors, borderColor: '#ef4444', backgroundColor: 'rgba(239,68,68,0.1)',  fill: true, tension: 0.3, pointRadius: 0, borderWidth: 2 }},
    ]
  }},
  options: {{ ...chartDefaults, interaction: {{ mode: 'index', intersect: false }} }}
}});

// Status pie
new Chart(document.getElementById('statusChart'), {{
  type: 'doughnut',
  data: {{
    labels: {json.dumps(status_labels)},
    datasets: [{{ data: {json.dumps(status_counts)}, backgroundColor: {json.dumps(status_colors)}, borderWidth: 0 }}]
  }},
  options: {{
    responsive: true,
    plugins: {{
      legend: {{ position: 'right', labels: {{ color: '#94a3b8', font: {{ size: 11 }}, padding: 8 }} }}
    }}
  }}
}});
</script>
</body>
</html>"""

    return html


def write_dashboard(report: AnalyticsReport, out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(generate_html(report), encoding="utf-8")
