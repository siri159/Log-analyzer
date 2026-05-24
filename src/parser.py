"""
parser.py — robust log line parser that handles multiple formats gracefully.

Exported surface:
    parse_file(path)  -> ParseResult
    ParseResult       -> dataclass with .entries, .skipped, .anomalies
    LogEntry          -> dataclass for a single parsed line
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class LogEntry:
    line_number: int
    raw: str
    timestamp: Optional[datetime]
    ip: Optional[str]
    method: Optional[str]
    path: Optional[str]
    status: Optional[int]
    response_ms: Optional[float]
    extra_fields: list = field(default_factory=list)
    source_format: str = "standard"   # standard | json | alternate


@dataclass
class SkippedLine:
    line_number: int
    raw: str
    reason: str


@dataclass
class ParseResult:
    entries: list[LogEntry]
    skipped: list[SkippedLine]
    total_lines: int

    @property
    def parse_rate(self) -> float:
        if self.total_lines == 0:
            return 0.0
        return len(self.entries) / self.total_lines * 100


# ---------------------------------------------------------------------------
# Timestamp parsers (ordered most-common first)
# ---------------------------------------------------------------------------

_TS_PATTERNS: list[tuple[str, str]] = [
    # ISO 8601 with Z
    (r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)", "%Y-%m-%dT%H:%M:%SZ"),
    # ISO 8601 with +offset or no suffix
    (r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})", "%Y-%m-%dT%H:%M:%S"),
    # slash-separated
    (r"(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})", "%Y/%m/%d %H:%M:%S"),
    # day-Mon-year
    (r"(\d{2}-[A-Za-z]{3}-\d{4} \d{2}:\d{2}:\d{2})", "%d-%b-%Y %H:%M:%S"),
    # Unix epoch (10 digits)
    (r"\b(1[0-9]{9})\b", "__epoch__"),
]

_TS_COMPILED = [(re.compile(p), fmt) for p, fmt in _TS_PATTERNS]


def _parse_timestamp(token: str) -> Optional[datetime]:
    for pattern, fmt in _TS_COMPILED:
        m = pattern.search(token)
        if m:
            s = m.group(1)
            if fmt == "__epoch__":
                return datetime.fromtimestamp(int(s), tz=timezone.utc)
            try:
                dt = datetime.strptime(s, fmt)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt
            except ValueError:
                continue
    return None


# ---------------------------------------------------------------------------
# Response-time parser
# ---------------------------------------------------------------------------

_RT_MS = re.compile(r"^(\d+(?:\.\d+)?)ms$", re.IGNORECASE)
_RT_S  = re.compile(r"^(\d+(?:\.\d+)?)s$",  re.IGNORECASE)
_RT_N  = re.compile(r"^(\d+(?:\.\d+)?)$")


def _parse_response_time(token: str) -> Optional[float]:
    m = _RT_MS.match(token)
    if m:
        return float(m.group(1))
    m = _RT_S.match(token)
    if m:
        return float(m.group(1)) * 1000
    m = _RT_N.match(token)
    if m:
        return float(m.group(1))
    return None


# ---------------------------------------------------------------------------
# IP validator
# ---------------------------------------------------------------------------

_IP_RE = re.compile(
    r"^(\d{1,3}\.){3}\d{1,3}$|"
    r"^([0-9a-fA-F]{0,4}:){2,7}[0-9a-fA-F]{0,4}$"
)


def _is_ip(token: str) -> bool:
    return bool(_IP_RE.match(token))


# ---------------------------------------------------------------------------
# HTTP methods
# ---------------------------------------------------------------------------

_HTTP_METHODS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS", "TRACE"}


# ---------------------------------------------------------------------------
# Standard-format parser
# ---------------------------------------------------------------------------

def _parse_standard(line: str, lineno: int) -> Optional[LogEntry]:
    """
    Expected shape (flexible column order):
      <timestamp> <ip> <method> <path> <status> <response_time> [extra...]
    We locate tokens by type rather than strict positional order, which makes
    us robust to re-ordering and extra/missing columns.
    """
    # Tokenise respecting quoted strings
    tokens = _tokenise(line)
    if len(tokens) < 3:
        return None

    timestamp: Optional[datetime] = None
    ip: Optional[str] = None
    method: Optional[str] = None
    path: Optional[str] = None
    status: Optional[int] = None
    response_ms: Optional[float] = None
    extra: list = []

    used = [False] * len(tokens)

    # --- Pass 1: find timestamp (may span 2 tokens for "date time" formats) ---
    for i, tok in enumerate(tokens):
        # Try single token
        dt = _parse_timestamp(tok)
        if dt is None and i + 1 < len(tokens):
            # Try joining two tokens (e.g. "2024/03/15" + "14:23:01")
            dt = _parse_timestamp(tok + " " + tokens[i + 1])
            if dt:
                used[i] = True
                used[i + 1] = True
        else:
            if dt:
                used[i] = True
        if dt and timestamp is None:
            timestamp = dt

    # --- Pass 2: remaining tokens ---
    for i, tok in enumerate(tokens):
        if used[i]:
            continue
        if ip is None and _is_ip(tok):
            ip = tok
            used[i] = True
        elif method is None and tok.upper() in _HTTP_METHODS:
            method = tok.upper()
            used[i] = True
        elif path is None and tok.startswith("/"):
            path = tok
            used[i] = True
        elif status is None and re.match(r"^[1-5]\d{2}$", tok):
            status = int(tok)
            used[i] = True
        elif response_ms is None:
            rt = _parse_response_time(tok)
            if rt is not None:
                response_ms = rt
                used[i] = True

    # Remaining unused tokens go to extra
    for i, tok in enumerate(tokens):
        if not used[i]:
            extra.append(tok)

    # We require at least a timestamp OR an IP/method/path combo to count
    has_core = (timestamp is not None) and (method is not None or path is not None)
    if not has_core:
        return None

    return LogEntry(
        line_number=lineno,
        raw=line,
        timestamp=timestamp,
        ip=ip,
        method=method,
        path=path,
        status=status,
        response_ms=response_ms,
        extra_fields=extra,
        source_format="standard",
    )


# ---------------------------------------------------------------------------
# JSON-format parser
# ---------------------------------------------------------------------------

_JSON_FIELD_MAP = {
    "timestamp": "timestamp", "time": "timestamp", "@timestamp": "timestamp",
    "ts": "timestamp",
    "remote_addr": "ip", "client_ip": "ip", "ip": "ip", "host": "ip",
    "method": "method", "http_method": "method",
    "path": "path", "uri": "path", "url": "path", "request_uri": "path",
    "status": "status", "status_code": "status", "http_status": "status",
    "duration_ms": "response_ms", "latency_ms": "response_ms",
    "duration": "response_ms", "latency": "response_ms",
    "response_time": "response_ms",
}


def _parse_json_line(line: str, lineno: int) -> Optional[LogEntry]:
    try:
        obj = json.loads(line)
    except (json.JSONDecodeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None

    mapped: dict = {}
    for k, v in obj.items():
        canonical = _JSON_FIELD_MAP.get(k.lower())
        if canonical and canonical not in mapped:
            mapped[canonical] = v

    timestamp = None
    if "timestamp" in mapped:
        ts_val = mapped["timestamp"]
        if isinstance(ts_val, (int, float)):
            timestamp = datetime.fromtimestamp(ts_val, tz=timezone.utc)
        else:
            timestamp = _parse_timestamp(str(ts_val))

    status = None
    if "status" in mapped:
        try:
            status = int(mapped["status"])
        except (ValueError, TypeError):
            pass

    response_ms = None
    if "response_ms" in mapped:
        val = mapped["response_ms"]
        if isinstance(val, (int, float)):
            response_ms = float(val)
        else:
            response_ms = _parse_response_time(str(val))

    method = str(mapped.get("method", "")).upper() or None
    if method and method not in _HTTP_METHODS:
        method = None

    path = mapped.get("path")
    if path and not str(path).startswith("/"):
        path = None
    elif path:
        path = str(path)

    ip = mapped.get("ip")
    if ip and not _is_ip(str(ip)):
        ip = None
    elif ip:
        ip = str(ip)

    has_core = (timestamp is not None or ip is not None) and \
               (method is not None or path is not None or status is not None)
    if not has_core:
        return None

    return LogEntry(
        line_number=lineno,
        raw=line,
        timestamp=timestamp,
        ip=ip,
        method=method,
        path=path,
        status=status,
        response_ms=response_ms,
        extra_fields=[],
        source_format="json",
    )


# ---------------------------------------------------------------------------
# Tokeniser (handles quoted strings)
# ---------------------------------------------------------------------------

def _tokenise(line: str) -> list[str]:
    """Split on whitespace but keep quoted substrings together."""
    tokens = []
    current = []
    in_quote = False
    quote_char = None
    for ch in line:
        if in_quote:
            current.append(ch)
            if ch == quote_char:
                in_quote = False
        elif ch in ('"', "'"):
            in_quote = True
            quote_char = ch
            current.append(ch)
        elif ch in (" ", "\t"):
            if current:
                tokens.append("".join(current))
                current = []
        else:
            current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


# ---------------------------------------------------------------------------
# Main parse_file
# ---------------------------------------------------------------------------

def parse_file(path: str | Path) -> ParseResult:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Log file not found: {path}")

    entries: list[LogEntry] = []
    skipped: list[SkippedLine] = []
    total = 0

    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for lineno, raw_line in enumerate(fh, start=1):
            total += 1
            line = raw_line.rstrip("\n\r")
            stripped = line.strip()

            # Blank / whitespace-only
            if not stripped:
                skipped.append(SkippedLine(lineno, line, "blank"))
                continue

            # Try JSON first (unambiguous)
            entry = _parse_json_line(stripped, lineno)
            if entry:
                entries.append(entry)
                continue

            # Try standard format
            entry = _parse_standard(stripped, lineno)
            if entry:
                entries.append(entry)
                continue

            # Nothing worked
            skipped.append(SkippedLine(lineno, line, "unrecognised"))

    return ParseResult(entries=entries, skipped=skipped, total_lines=total)
