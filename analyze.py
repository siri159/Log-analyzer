#!/usr/bin/env python3
"""
analyze.py — Log Analyzer CLI

Usage:
    python analyze.py <logfile>                         # rich terminal report
    python analyze.py <logfile> --plain                 # plain text (no ANSI)
    python analyze.py <logfile> --html output/dash.html # HTML dashboard
    python analyze.py <logfile> --json output/data.json # JSON export
    python analyze.py <logfile> --html out.html --plain # both

Examples:
    python analyze.py logs/sample.log
    python analyze.py /var/log/nginx/access.log --html report.html
    python analyze.py big.log --plain > report.txt
"""

import argparse
import json
import sys
from pathlib import Path

# Add src/ to path so submodules find each other
sys.path.insert(0, str(Path(__file__).parent / "src"))

from parser import parse_file
from analytics import compute
from report import render
from dashboard import write_dashboard


def export_json(report, out_path: Path) -> None:
    """Serialise key report fields to JSON for downstream processing."""
    from datetime import datetime

    def dt_str(dt):
        return dt.isoformat() if dt else None

    data = {
        "summary": {
            "total_parsed": report.total_parsed,
            "total_skipped": report.total_skipped,
            "parse_rate_pct": round(report.parse_rate_pct, 2),
            "format_breakdown": {
                "standard": report.format_breakdown.standard,
                "json": report.format_breakdown.json_format,
            },
            "time_range_start": dt_str(report.time_range_start),
            "time_range_end": dt_str(report.time_range_end),
            "requests_per_second": round(report.requests_per_second, 3) if report.requests_per_second else None,
        },
        "latency": {
            "p50_ms": report.global_p50_ms,
            "p95_ms": report.global_p95_ms,
            "p99_ms": report.global_p99_ms,
            "avg_ms": report.global_avg_ms,
            "max_ms": report.global_max_ms,
        },
        "error_rates": {
            "all_errors_pct": round(report.error_rate_pct, 2),
            "server_errors_pct": round(report.server_error_rate_pct, 2),
        },
        "alerts": report.alerts,
        "status_distribution": [
            {"code": s.code, "count": s.count, "pct": round(s.pct, 2)}
            for s in report.status_distribution
        ],
        "top_endpoints_by_volume": [
            {
                "method": ep.method, "path": ep.path,
                "count": ep.count, "error_rate_pct": round(ep.error_rate, 2),
                "p50_ms": ep.p50_ms, "p95_ms": ep.p95_ms,
                "p99_ms": ep.p99_ms, "avg_ms": ep.avg_ms,
            }
            for ep in report.top_endpoints_by_volume
        ],
        "slowest_endpoints": [
            {
                "method": ep.method, "path": ep.path,
                "count": ep.count, "p95_ms": ep.p95_ms, "p99_ms": ep.p99_ms,
            }
            for ep in report.slowest_endpoints
        ],
        "top_ips": [
            {
                "ip": ip.ip, "count": ip.count, "error_count": ip.error_count,
                "top_methods": dict(ip.methods.most_common(5)),
            }
            for ip in report.top_ips_by_volume
        ],
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    print(f"JSON exported → {out_path}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze web server log files — terminal report, HTML dashboard, or JSON export.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("logfile", help="Path to the log file to analyze")
    parser.add_argument("--plain",  action="store_true", help="Plain text output (no color/rich)")
    parser.add_argument("--html",   metavar="PATH", help="Write HTML dashboard to PATH")
    parser.add_argument("--json",   metavar="PATH", help="Export JSON summary to PATH")
    parser.add_argument("--no-terminal", action="store_true",
                        help="Skip terminal output (useful when only --html or --json is wanted)")
    args = parser.parse_args()

    log_path = Path(args.logfile)
    if not log_path.exists():
        print(f"Error: file not found: {log_path}", file=sys.stderr)
        return 1

    print(f"Parsing {log_path} …", file=sys.stderr)
    try:
        result = parse_file(log_path)
    except Exception as exc:
        print(f"Fatal parse error: {exc}", file=sys.stderr)
        return 1

    print(f"  {result.total_lines:,} lines read  |  "
          f"{len(result.entries):,} parsed  |  "
          f"{len(result.skipped):,} skipped", file=sys.stderr)

    if not result.entries:
        print("No entries could be parsed. Check that the file matches the expected log format.", file=sys.stderr)
        return 2

    print("Computing analytics …", file=sys.stderr)
    try:
        report = compute(result)
    except Exception as exc:
        print(f"Fatal analytics error: {exc}", file=sys.stderr)
        return 1

    if not args.no_terminal:
        render(report, plain=args.plain)

    if args.html:
        html_path = Path(args.html)
        write_dashboard(report, html_path)
        print(f"HTML dashboard → {html_path}", file=sys.stderr)

    if args.json:
        export_json(report, Path(args.json))

    return 0


if __name__ == "__main__":
    sys.exit(main())
