"""
analytics.py — computes all metrics from a ParseResult.

Exported surface:
    compute(result: ParseResult) -> AnalyticsReport
"""

from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from parser import LogEntry, ParseResult


# ---------------------------------------------------------------------------
# Output dataclasses
# ---------------------------------------------------------------------------

@dataclass
class EndpointStats:
    path: str
    method: str
    count: int
    error_count: int
    p50_ms: float
    p95_ms: float
    p99_ms: float
    avg_ms: float
    max_ms: float

    @property
    def error_rate(self) -> float:
        return self.error_count / self.count * 100 if self.count else 0.0

    @property
    def key(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class IPStats:
    ip: str
    count: int
    error_count: int
    methods: Counter


@dataclass
class TimeWindow:
    window_start: datetime
    request_count: int
    error_count: int
    avg_ms: float


@dataclass
class StatusDistribution:
    code: int
    count: int
    pct: float


@dataclass
class FormatBreakdown:
    standard: int
    json_format: int


@dataclass
class AnalyticsReport:
    # High-level
    total_parsed: int
    total_skipped: int
    parse_rate_pct: float
    format_breakdown: FormatBreakdown
    time_range_start: Optional[datetime]
    time_range_end: Optional[datetime]
    duration_seconds: Optional[float]
    requests_per_second: Optional[float]

    # Status
    status_distribution: list[StatusDistribution]
    error_rate_pct: float          # 4xx + 5xx
    server_error_rate_pct: float   # 5xx only

    # Response time (global)
    global_p50_ms: Optional[float]
    global_p95_ms: Optional[float]
    global_p99_ms: Optional[float]
    global_avg_ms: Optional[float]
    global_max_ms: Optional[float]

    # Endpoints
    top_endpoints_by_volume: list[EndpointStats]    # top 10
    slowest_endpoints: list[EndpointStats]          # top 10 by p95
    most_erroring_endpoints: list[EndpointStats]    # top 10 by error_rate

    # IPs
    top_ips_by_volume: list[IPStats]

    # Time-series (per-minute buckets)
    timeline: list[TimeWindow]

    # Alerts
    alerts: list[str]

    # Skipped-line breakdown
    skipped_blank: int
    skipped_unrecognised: int


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _percentile(sorted_values: list[float], p: float) -> float:
    if not sorted_values:
        return 0.0
    idx = p / 100 * (len(sorted_values) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(sorted_values) - 1)
    frac = idx - lo
    return sorted_values[lo] * (1 - frac) + sorted_values[hi] * frac


def _endpoint_stats(path: str, method: str, entries: list[LogEntry]) -> EndpointStats:
    rts = sorted([e.response_ms for e in entries if e.response_ms is not None])
    errors = sum(1 for e in entries if e.status and e.status >= 400)
    return EndpointStats(
        path=path,
        method=method or "?",
        count=len(entries),
        error_count=errors,
        p50_ms=_percentile(rts, 50),
        p95_ms=_percentile(rts, 95),
        p99_ms=_percentile(rts, 99),
        avg_ms=statistics.mean(rts) if rts else 0.0,
        max_ms=max(rts) if rts else 0.0,
    )


# ---------------------------------------------------------------------------
# Main compute function
# ---------------------------------------------------------------------------

def compute(result: ParseResult) -> AnalyticsReport:
    entries = result.entries

    # --- Format breakdown ---
    fmt_json = sum(1 for e in entries if e.source_format == "json")
    fmt_std = len(entries) - fmt_json

    # --- Time range ---
    timestamps = [e.timestamp for e in entries if e.timestamp]
    ts_start = min(timestamps) if timestamps else None
    ts_end   = max(timestamps) if timestamps else None
    duration = (ts_end - ts_start).total_seconds() if ts_start and ts_end else None
    rps = len(entries) / duration if duration and duration > 0 else None

    # --- Status distribution ---
    status_counter: Counter = Counter()
    for e in entries:
        if e.status:
            status_counter[e.status] += 1
        else:
            status_counter[-1] += 1   # missing status

    total = max(len(entries), 1)
    status_dist = [
        StatusDistribution(code=k, count=v, pct=v / total * 100)
        for k, v in sorted(status_counter.items(), key=lambda x: -x[1])
    ]
    errors_4xx5xx = sum(v for k, v in status_counter.items() if 400 <= k < 600)
    errors_5xx    = sum(v for k, v in status_counter.items() if 500 <= k < 600)
    error_rate    = errors_4xx5xx / total * 100
    server_err    = errors_5xx / total * 100

    # --- Global response time ---
    all_rts = sorted([e.response_ms for e in entries if e.response_ms is not None])
    g_p50  = _percentile(all_rts, 50)  if all_rts else None
    g_p95  = _percentile(all_rts, 95)  if all_rts else None
    g_p99  = _percentile(all_rts, 99)  if all_rts else None
    g_avg  = statistics.mean(all_rts)  if all_rts else None
    g_max  = max(all_rts)              if all_rts else None

    # --- Endpoint grouping ---
    ep_map: dict[tuple, list[LogEntry]] = defaultdict(list)
    for e in entries:
        key = (_normalise_path(e.path or "?"), e.method or "?")
        ep_map[key].append(e)

    ep_stats = [_endpoint_stats(k[0], k[1], v) for k, v in ep_map.items()]

    top_by_volume = sorted(ep_stats, key=lambda x: -x.count)[:10]
    slowest        = sorted(ep_stats, key=lambda x: -x.p95_ms)[:10]
    most_erroring  = sorted(
        [s for s in ep_stats if s.count >= 5],
        key=lambda x: -x.error_rate
    )[:10]

    # --- IP stats ---
    ip_map: dict[str, list[LogEntry]] = defaultdict(list)
    for e in entries:
        if e.ip:
            ip_map[e.ip].append(e)

    ip_stats = [
        IPStats(
            ip=ip,
            count=len(elist),
            error_count=sum(1 for e in elist if e.status and e.status >= 400),
            methods=Counter(e.method for e in elist if e.method),
        )
        for ip, elist in ip_map.items()
    ]
    top_ips = sorted(ip_stats, key=lambda x: -x.count)[:10]

    # --- Timeline (per-minute buckets) ---
    buckets: dict[datetime, list[LogEntry]] = defaultdict(list)
    for e in entries:
        if e.timestamp:
            bucket = e.timestamp.replace(second=0, microsecond=0)
            buckets[bucket].append(e)

    timeline = []
    for bstart in sorted(buckets):
        blist = buckets[bstart]
        rts_b = [e.response_ms for e in blist if e.response_ms is not None]
        timeline.append(TimeWindow(
            window_start=bstart,
            request_count=len(blist),
            error_count=sum(1 for e in blist if e.status and e.status >= 400),
            avg_ms=statistics.mean(rts_b) if rts_b else 0.0,
        ))

    # --- Alerts ---
    alerts = _generate_alerts(
        error_rate, server_err, g_p95, g_p99, timeline, ep_stats, top_ips
    )

    # --- Skipped breakdown ---
    sk_blank  = sum(1 for s in result.skipped if s.reason == "blank")
    sk_unrec  = sum(1 for s in result.skipped if s.reason == "unrecognised")

    return AnalyticsReport(
        total_parsed=len(entries),
        total_skipped=len(result.skipped),
        parse_rate_pct=result.parse_rate,
        format_breakdown=FormatBreakdown(standard=fmt_std, json_format=fmt_json),
        time_range_start=ts_start,
        time_range_end=ts_end,
        duration_seconds=duration,
        requests_per_second=rps,
        status_distribution=status_dist,
        error_rate_pct=error_rate,
        server_error_rate_pct=server_err,
        global_p50_ms=g_p50,
        global_p95_ms=g_p95,
        global_p99_ms=g_p99,
        global_avg_ms=g_avg,
        global_max_ms=g_max,
        top_endpoints_by_volume=top_by_volume,
        slowest_endpoints=slowest,
        most_erroring_endpoints=most_erroring,
        top_ips_by_volume=top_ips,
        timeline=timeline,
        alerts=alerts,
        skipped_blank=sk_blank,
        skipped_unrecognised=sk_unrec,
    )


# ---------------------------------------------------------------------------
# Path normaliser (collapse numeric IDs)
# ---------------------------------------------------------------------------

def _normalise_path(path: str) -> str:
    """Replace /123 with /{id} for grouping."""
    return re.sub(r"/\d+", "/{id}", path)


# ---------------------------------------------------------------------------
# Alert generator
# ---------------------------------------------------------------------------

def _generate_alerts(
    error_rate: float,
    server_error_rate: float,
    p95: Optional[float],
    p99: Optional[float],
    timeline: list[TimeWindow],
    ep_stats: list[EndpointStats],
    top_ips: list[IPStats],
) -> list[str]:
    alerts = []

    if server_error_rate >= 5:
        alerts.append(f"🔴 HIGH SERVER ERROR RATE: {server_error_rate:.1f}% of requests returned 5xx")
    elif server_error_rate >= 1:
        alerts.append(f"🟡 ELEVATED SERVER ERRORS: {server_error_rate:.1f}% of requests returned 5xx")

    if error_rate >= 20:
        alerts.append(f"🔴 HIGH CLIENT+SERVER ERROR RATE: {error_rate:.1f}%")

    if p95 and p95 >= 2000:
        alerts.append(f"🔴 SLOW RESPONSES: p95 latency is {p95:.0f}ms (≥ 2s)")
    elif p95 and p95 >= 1000:
        alerts.append(f"🟡 ELEVATED LATENCY: p95 = {p95:.0f}ms")

    if p99 and p99 >= 5000:
        alerts.append(f"🔴 VERY SLOW TAIL: p99 latency is {p99:.0f}ms (≥ 5s)")

    # Spiky traffic
    if len(timeline) >= 3:
        counts = [w.request_count for w in timeline]
        avg_count = sum(counts) / len(counts)
        max_count = max(counts)
        if avg_count > 0 and max_count / avg_count >= 5:
            alerts.append(f"🟡 TRAFFIC SPIKE DETECTED: peak {max_count} req/min vs avg {avg_count:.0f}")

    # Individual endpoint alerts
    for ep in ep_stats:
        if ep.count >= 10 and ep.error_rate >= 50:
            alerts.append(f"🔴 ENDPOINT ERROR SPIKE: {ep.key} → {ep.error_rate:.0f}% error rate ({ep.count} reqs)")
        elif ep.count >= 10 and ep.p95_ms >= 5000:
            alerts.append(f"🟡 SLOW ENDPOINT: {ep.key} → p95 = {ep.p95_ms:.0f}ms")

    # Potential abusive IPs (>30% of traffic and high error)
    if top_ips:
        total_reqs = sum(ip.count for ip in top_ips)
        for ip in top_ips[:3]:
            if total_reqs > 0 and ip.count / total_reqs >= 0.3:
                alerts.append(f"🟡 HIGH-VOLUME IP: {ip.ip} sent {ip.count} requests ({ip.count/total_reqs*100:.0f}% of top-10 traffic)")

    if not alerts:
        alerts.append("✅ All systems nominal — no threshold violations detected")

    return alerts
