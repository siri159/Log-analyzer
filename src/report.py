"""
report.py — renders an AnalyticsReport as a rich terminal report or plain text.
"""

from __future__ import annotations

import sys
from datetime import datetime
from typing import Optional

from analytics import AnalyticsReport, EndpointStats, IPStats

# Try rich; fall back to plain text
try:
    from rich.console import Console
    from rich.table import Table
    from rich import box
    from rich.panel import Panel
    from rich.text import Text
    from rich.columns import Columns
    _HAS_RICH = True
except ImportError:
    _HAS_RICH = False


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


def _bar(value: float, max_val: float, width: int = 20) -> str:
    if max_val <= 0:
        return " " * width
    filled = int(round(value / max_val * width))
    return "█" * filled + "░" * (width - filled)


# ---------------------------------------------------------------------------
# Plain-text fallback
# ---------------------------------------------------------------------------

def render_plain(report: AnalyticsReport, file=sys.stdout) -> None:
    w = file.write
    sep = "=" * 72 + "\n"
    thin = "-" * 72 + "\n"

    w(sep)
    w("  LOG ANALYZER REPORT\n")
    w(sep)

    w(f"\nParsed {report.total_parsed:,} entries  |  "
      f"Skipped {report.total_skipped:,} lines  |  "
      f"Parse rate {report.parse_rate_pct:.1f}%\n")
    w(f"  Standard format: {report.format_breakdown.standard:,}  |  "
      f"JSON format: {report.format_breakdown.json_format:,}\n")
    w(f"  Skipped blank: {report.skipped_blank:,}  |  "
      f"Unrecognised: {report.skipped_unrecognised:,}\n")

    if report.time_range_start:
        w(f"\nTime range: {_fmt_dt(report.time_range_start)}  →  {_fmt_dt(report.time_range_end)}\n")
    if report.requests_per_second:
        w(f"Throughput: {report.requests_per_second:.2f} req/s\n")

    w("\n" + thin)
    w("ALERTS\n")
    w(thin)
    for a in report.alerts:
        w(f"  {a}\n")

    w("\n" + thin)
    w("RESPONSE TIME (global)\n")
    w(thin)
    w(f"  p50 : {_fmt_ms(report.global_p50_ms)}\n")
    w(f"  p95 : {_fmt_ms(report.global_p95_ms)}\n")
    w(f"  p99 : {_fmt_ms(report.global_p99_ms)}\n")
    w(f"  avg : {_fmt_ms(report.global_avg_ms)}\n")
    w(f"  max : {_fmt_ms(report.global_max_ms)}\n")

    w("\n" + thin)
    w("STATUS DISTRIBUTION (top 10)\n")
    w(thin)
    max_cnt = max((s.count for s in report.status_distribution), default=1)
    for s in report.status_distribution[:10]:
        bar = _bar(s.count, max_cnt, 24)
        label = f"{s.code}" if s.code > 0 else "missing"
        w(f"  {label:>6}  {bar}  {s.count:>7,} ({s.pct:5.1f}%)\n")

    w("\n" + thin)
    w("TOP 10 ENDPOINTS BY VOLUME\n")
    w(thin)
    w(f"  {'Requests':>8}  {'Err%':>5}  {'p50':>7}  {'p95':>7}  {'p99':>7}  Endpoint\n")
    for ep in report.top_endpoints_by_volume:
        w(f"  {ep.count:>8,}  {ep.error_rate:>4.1f}%  "
          f"{_fmt_ms(ep.p50_ms):>7}  {_fmt_ms(ep.p95_ms):>7}  {_fmt_ms(ep.p99_ms):>7}  "
          f"{ep.method} {ep.path}\n")

    w("\n" + thin)
    w("TOP 10 SLOWEST ENDPOINTS (by p95)\n")
    w(thin)
    w(f"  {'p95':>7}  {'p99':>7}  {'avg':>7}  {'max':>7}  {'Reqs':>7}  Endpoint\n")
    for ep in report.slowest_endpoints:
        w(f"  {_fmt_ms(ep.p95_ms):>7}  {_fmt_ms(ep.p99_ms):>7}  "
          f"{_fmt_ms(ep.avg_ms):>7}  {_fmt_ms(ep.max_ms):>7}  {ep.count:>7,}  "
          f"{ep.method} {ep.path}\n")

    w("\n" + thin)
    w("TOP 10 MOST ERRORING ENDPOINTS\n")
    w(thin)
    w(f"  {'Err%':>5}  {'Errors':>7}  {'Reqs':>7}  Endpoint\n")
    for ep in report.most_erroring_endpoints:
        w(f"  {ep.error_rate:>4.1f}%  {ep.error_count:>7,}  {ep.count:>7,}  "
          f"{ep.method} {ep.path}\n")

    w("\n" + thin)
    w("TOP 10 IPs BY REQUEST VOLUME\n")
    w(thin)
    for ip in report.top_ips_by_volume:
        methods = ", ".join(f"{m}:{c}" for m, c in ip.methods.most_common(3))
        w(f"  {ip.ip:<18}  {ip.count:>7,} reqs  "
          f"err: {ip.error_count:>5,}  [{methods}]\n")

    w("\n" + sep)
    w("  END OF REPORT\n")
    w(sep)


# ---------------------------------------------------------------------------
# Rich renderer
# ---------------------------------------------------------------------------

def render_rich(report: AnalyticsReport) -> None:
    console = Console()

    # Header
    console.rule("[bold cyan]LOG ANALYZER REPORT[/]")
    console.print()

    # Parse summary
    parse_color = "green" if report.parse_rate_pct >= 90 else "yellow" if report.parse_rate_pct >= 70 else "red"
    console.print(
        f"[bold]Parsed:[/] {report.total_parsed:,}  "
        f"[bold]Skipped:[/] {report.total_skipped:,}  "
        f"[{parse_color}][bold]Parse rate:[/] {report.parse_rate_pct:.1f}%[/]"
    )
    console.print(
        f"  Standard: {report.format_breakdown.standard:,}  "
        f"JSON: {report.format_breakdown.json_format:,}  "
        f"(blank: {report.skipped_blank:,}  unrecognised: {report.skipped_unrecognised:,})"
    )
    if report.time_range_start:
        console.print(f"  Time range: {_fmt_dt(report.time_range_start)}  →  {_fmt_dt(report.time_range_end)}")
    if report.requests_per_second:
        console.print(f"  Throughput: [bold]{report.requests_per_second:.2f}[/] req/s")

    # Alerts
    console.print()
    console.rule("[bold yellow]ALERTS[/]")
    for a in report.alerts:
        console.print(f"  {a}")

    # Response time summary
    console.print()
    console.rule("[bold green]RESPONSE TIME (global)[/]")
    rt_table = Table(box=box.SIMPLE, show_header=False)
    rt_table.add_column("", style="dim")
    rt_table.add_column("", style="bold")
    for label, val in [("p50", report.global_p50_ms), ("p95", report.global_p95_ms),
                        ("p99", report.global_p99_ms), ("avg", report.global_avg_ms),
                        ("max", report.global_max_ms)]:
        color = "green"
        if val and val >= 2000:
            color = "red"
        elif val and val >= 500:
            color = "yellow"
        rt_table.add_row(label, f"[{color}]{_fmt_ms(val)}[/]")
    console.print(rt_table)

    # Status distribution
    console.rule("[bold]STATUS DISTRIBUTION[/]")
    st_table = Table(box=box.ROUNDED)
    st_table.add_column("Code", style="bold", justify="right")
    st_table.add_column("Count", justify="right")
    st_table.add_column("Pct", justify="right")
    st_table.add_column("Bar")
    max_cnt = max((s.count for s in report.status_distribution), default=1)
    for s in report.status_distribution[:12]:
        label = str(s.code) if s.code > 0 else "[dim]missing[/]"
        bar = _bar(s.count, max_cnt, 28)
        if s.code >= 500:
            color = "red"
        elif s.code >= 400:
            color = "yellow"
        elif s.code >= 200:
            color = "green"
        else:
            color = "dim"
        st_table.add_row(f"[{color}]{label}[/]", f"{s.count:,}", f"{s.pct:.1f}%", f"[{color}]{bar}[/]")
    console.print(st_table)

    # Top endpoints by volume
    _print_endpoint_table(console, "TOP 10 ENDPOINTS BY VOLUME", report.top_endpoints_by_volume,
                          sort_label="Reqs")

    # Slowest endpoints
    _print_endpoint_table(console, "TOP 10 SLOWEST ENDPOINTS (p95)", report.slowest_endpoints,
                          sort_label="p95")

    # Most erroring
    if report.most_erroring_endpoints:
        _print_endpoint_table(console, "TOP 10 MOST ERRORING ENDPOINTS",
                              report.most_erroring_endpoints, sort_label="Err%")

    # IPs
    console.rule("[bold]TOP 10 IPs BY VOLUME[/]")
    ip_table = Table(box=box.ROUNDED)
    ip_table.add_column("IP")
    ip_table.add_column("Requests", justify="right")
    ip_table.add_column("Errors", justify="right")
    ip_table.add_column("Top Methods")
    for ip in report.top_ips_by_volume:
        methods = "  ".join(f"{m}:{c}" for m, c in ip.methods.most_common(3))
        err_color = "red" if ip.error_count / max(ip.count, 1) > 0.1 else "default"
        ip_table.add_row(ip.ip, f"{ip.count:,}", f"[{err_color}]{ip.error_count:,}[/]", methods)
    console.print(ip_table)

    console.rule("[bold cyan]END OF REPORT[/]")


def _print_endpoint_table(console, title: str, endpoints: list[EndpointStats], sort_label: str) -> None:
    console.rule(f"[bold]{title}[/]")
    t = Table(box=box.ROUNDED)
    t.add_column(sort_label, justify="right")
    t.add_column("Err%", justify="right")
    t.add_column("p50", justify="right")
    t.add_column("p95", justify="right")
    t.add_column("p99", justify="right")
    t.add_column("avg", justify="right")
    t.add_column("Endpoint")
    for ep in endpoints:
        err_color = "red" if ep.error_rate >= 20 else "yellow" if ep.error_rate >= 5 else "green"
        p95_color = "red" if ep.p95_ms >= 2000 else "yellow" if ep.p95_ms >= 500 else "green"
        t.add_row(
            f"{ep.count:,}" if sort_label == "Reqs" else _fmt_ms(ep.p95_ms),
            f"[{err_color}]{ep.error_rate:.1f}%[/]",
            _fmt_ms(ep.p50_ms), f"[{p95_color}]{_fmt_ms(ep.p95_ms)}[/]",
            _fmt_ms(ep.p99_ms), _fmt_ms(ep.avg_ms),
            f"{ep.method} {ep.path}",
        )
    console.print(t)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

def render(report: AnalyticsReport, plain: bool = False, file=sys.stdout) -> None:
    if plain or not _HAS_RICH:
        render_plain(report, file=file)
    else:
        render_rich(report)
