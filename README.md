# Log Analyzer

A robust web-server log analysis tool that handles messy real-world log files including malformed lines, mixed timestamp formats, JSON logs, missing fields, stack traces, and inconsistent response-time units without crashing.

## Quick Start

```bash
# Generate sample logs
python scripts/generate_logs.py

# Analyze generated logs
python analyze.py logs/sample.log

# Generate HTML dashboard
python analyze.py logs/sample.log --html output/dashboard.html

# Generate JSON export
python analyze.py logs/sample.log --json output/data.json

# Plain terminal report
python analyze.py logs/sample.log --plain
```

## Requirements

- Python 3.9+
- Optional dependency for coloured terminal output:

```bash
pip install rich
```

## Features

- Handles malformed and mixed-format log files
- Supports multiple timestamp formats
- Supports JSON-formatted log entries
- Handles missing status codes safely
- Handles mixed response-time units
- Generates terminal reports
- Generates HTML dashboards
- Supports JSON export
- Tracks parse quality and malformed lines
- Computes latency percentiles (p50, p95, p99)
- Detects slow endpoints and high error rates

## Project Structure

```text
log-analyzer/
├── analyze.py
├── src/
│   ├── parser.py
│   ├── analytics.py
│   ├── report.py
│   └── dashboard.py
├── scripts/
│   └── generate_logs.py
├── logs/
├── output/
├── README.md
└── ANSWERS.md
```

## CLI Usage

```bash
python analyze.py <logfile>
```

### Optional Flags

```bash
--plain
--html <path>
--json <path>
--no-terminal
```

## Supported Log Deviations

- ISO timestamps
- Slash-separated timestamps
- Unix epoch timestamps
- Day-Month-Year timestamps
- Missing status codes
- JSON-formatted logs
- Extra fields and quoted strings
- Blank lines
- Stack traces
- Invalid UTF-8 characters
- Mixed response-time units

## Example Output

- Error rate summary
- Slowest endpoints
- Top endpoints by volume
- Top IP addresses
- Status code distribution
- Parse quality report
- Timeline metrics
- Latency percentiles

## Design Goal

The main goal of this project is robustness. The analyzer is designed to gracefully handle unexpected or malformed input without crashing while still providing useful operational insights.