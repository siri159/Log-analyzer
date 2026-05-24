#!/usr/bin/env python3
"""
generate_logs.py — generates a representative synthetic log file for testing.

Usage:
    python scripts/generate_logs.py                   # ~5000 lines -> logs/sample.log
    python scripts/generate_logs.py -n 50000 -o big.log
    python scripts/generate_logs.py --seed 42 -n 1000
"""

import argparse
import json
import random
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH"]
PATHS = [
    "/api/users", "/api/users/12", "/api/users/99", "/api/login", "/api/logout",
    "/api/products", "/api/products/5", "/api/orders", "/api/orders/101",
    "/api/search", "/api/health", "/api/metrics", "/static/app.js",
    "/static/style.css", "/favicon.ico", "/api/auth/refresh", "/api/admin/users",
]
STATUS_CODES = [200]*60 + [201]*10 + [204]*5 + [301]*2 + [302]*2 + \
               [400]*5 + [401]*5 + [403]*3 + [404]*5 + [429]*2 + \
               [500]*5 + [502]*2 + [503]*3 + [504]*1

IPS = [
    "192.168.1.42", "10.0.0.7", "172.16.0.3", "203.0.113.15", "198.51.100.22",
    "192.0.2.100", "10.10.10.1", "172.20.0.5", "192.168.2.10", "10.0.1.55",
]

USER_AGENTS = [
    '"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"',
    '"curl/7.68.0"',
    '"python-requests/2.28.0"',
    '"Go-http-client/2.0"',
    '"Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"',
]

REFERRERS = ['"-"', '"https://example.com/"', '"https://app.internal/dashboard"']

STACK_TRACE_LINES = [
    "Traceback (most recent call last):",
    '  File "/app/handler.py", line 42, in handle_request',
    "    result = db.query(sql)",
    "sqlalchemy.exc.OperationalError: (psycopg2.OperationalError) SSL connection lost",
]


def iso_timestamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def slash_timestamp(dt: datetime) -> str:
    return dt.strftime("%Y/%m/%d %H:%M:%S")


def dmy_timestamp(dt: datetime) -> str:
    return dt.strftime("%d-%b-%Y %H:%M:%S")


def epoch_timestamp(dt: datetime) -> str:
    return str(int(dt.timestamp()))


TIMESTAMP_FMTS = [iso_timestamp]*70 + [slash_timestamp]*10 + \
                 [dmy_timestamp]*10 + [epoch_timestamp]*10


def response_time(ms: float) -> str:
    fmt = random.randint(0, 2)
    if fmt == 0:
        return f"{int(ms)}ms"
    elif fmt == 1:
        return f"{ms/1000:.3f}s"
    else:
        return str(int(ms))


def make_normal_line(dt: datetime) -> str:
    ts_fn = random.choice(TIMESTAMP_FMTS)
    ts = ts_fn(dt)
    ip = random.choice(IPS)
    method = random.choice(METHODS)
    path = random.choice(PATHS)
    # Skew response times: fast paths mostly < 200ms, some slow outliers
    if path in ("/api/search", "/api/admin/users", "/api/orders"):
        ms = random.lognormvariate(5.5, 1.2)  # heavier tail
    else:
        ms = random.lognormvariate(4.5, 0.8)
    ms = max(1, min(ms, 30000))

    status = random.choice(STATUS_CODES)

    # Occasionally missing status
    status_str = str(status) if random.random() > 0.01 else "-"

    line = f"{ts} {ip} {method} {path} {status_str} {response_time(ms)}"

    # Extra fields on ~15% of lines
    if random.random() < 0.15:
        line += f" {random.choice(USER_AGENTS)}"
    if random.random() < 0.08:
        line += f" {random.choice(REFERRERS)}"

    # Leading whitespace on ~2%
    if random.random() < 0.02:
        line = "  " + line

    return line


def make_json_line(dt: datetime) -> str:
    """Alternate format: JSON-structured log line."""
    ms = max(1, random.lognormvariate(4.8, 0.9))
    record = {
        "time": dt.isoformat(),
        "level": random.choice(["INFO", "INFO", "INFO", "WARN", "ERROR"]),
        "method": random.choice(METHODS),
        "path": random.choice(PATHS),
        "status": random.choice(STATUS_CODES),
        "duration_ms": round(ms, 2),
        "remote_addr": random.choice(IPS),
    }
    return json.dumps(record)


MALFORMED_POOL = [
    "",
    "   ",
    "GET /api/users 200",
    "2024-03-15T14:23:01Z INCOMPLETE",
    "null null null null null null",
    "---",
    "\x00\x01\x02binary garbage",
    "2024-03-15 192.168.1.1",  # missing several fields
    "192.168.1.1 GET 200",     # missing timestamp
    "[ERROR] uncaught exception in worker thread",
    "at Object.<anonymous> (/app/index.js:10:5)",
]


def generate(n: int, seed: int, out_path: Path) -> None:
    random.seed(seed)
    start = datetime(2024, 3, 15, 0, 0, 0, tzinfo=timezone.utc)

    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("w", encoding="utf-8", errors="replace") as fh:
        dt = start
        i = 0
        stack_remaining = 0

        while i < n:
            dt += timedelta(seconds=random.expovariate(10))  # ~10 req/s average

            r = random.random()

            if stack_remaining > 0:
                # Continue writing stack trace
                fh.write(STACK_TRACE_LINES[len(STACK_TRACE_LINES) - stack_remaining] + "\n")
                stack_remaining -= 1
                i += 1
                continue

            if r < 0.05:
                # Malformed line
                fh.write(random.choice(MALFORMED_POOL) + "\n")
            elif r < 0.12:
                # JSON format line
                fh.write(make_json_line(dt) + "\n")
            elif r < 0.14:
                # Start a stack trace (will inject next N lines)
                fh.write(make_normal_line(dt) + "\n")
                i += 1
                stack_remaining = random.randint(2, 4)
                continue
            else:
                fh.write(make_normal_line(dt) + "\n")

            i += 1

    print(f"Generated {n} lines -> {out_path}")


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic web server log file")
    parser.add_argument("-n", "--lines", type=int, default=5000, help="Number of lines (default: 5000)")
    parser.add_argument("-o", "--output", type=str, default="logs/sample.log", help="Output path")
    parser.add_argument("--seed", type=int, default=2024, help="Random seed for reproducibility")
    args = parser.parse_args()

    generate(args.lines, args.seed, Path(args.output))


if __name__ == "__main__":
    main()
