# codewise

AI-powered code analysis and editing tool. Combines Linux tooling (`grep`, `find`, `sed`) with Claude AI for static + intelligent code review.

## Setup

```bash
# Make executable
chmod +x codewise.py

# Optional: add to PATH
sudo ln -s $(pwd)/codewise.py /usr/local/bin/codewise

# Set your Anthropic API key (for AI features)
export ANTHROPIC_API_KEY=your_key_here
```

## Usage

### CLI — Quick file scan (static only, no AI)
```bash
python3 codewise.py myfile.html --no-ai
```

### CLI — Full AI analysis
```bash
python3 codewise.py myfile.html
```

### CLI — Explain + suggest fixes
```bash
python3 codewise.py myfile.js --explain --fix
```

### CLI — Scan whole project recursively
```bash
python3 codewise.py ./my-project --recursive
```

### CLI — Save report to file
```bash
python3 codewise.py ./src --recursive --no-color --output report.txt
```

### CLI — JSON output (for piping)
```bash
python3 codewise.py myfile.py --json | jq '.[] | .scan.issues'
```

### TUI — Interactive mode
```bash
python3 codewise.py --tui
```

## TUI Keys

| Key       | Action                        |
|-----------|-------------------------------|
| `Tab`     | Switch between panels         |
| `↑ / k`   | Move up                       |
| `↓ / j`   | Move down                     |
| `Enter`   | Analyze selected file (AI)    |
| `e`       | Analyze + explain             |
| `f`       | Analyze + suggest fixes       |
| `n`       | Static scan only (no AI)      |
| `r`       | Scan a different directory    |
| `q`       | Quit                          |

## Supported Languages

| Language   | Extension(s)          |
|------------|-----------------------|
| HTML       | `.html`, `.htm`       |
| CSS        | `.css`                |
| JavaScript | `.js`                 |
| TypeScript | `.ts`                 |
| Python     | `.py`                 |
| C          | `.c`, `.h`            |
| Bash       | `.sh`, `.bash`        |

## Architecture

```
codewise/
├── codewise.py          Entry point — CLI + TUI dispatch
├── core/
│   ├── scanner.py       find + grep + file-type detection
│   ├── analyzer.py      Anthropic API — explain, flaws, fixes
│   ├── patcher.py       Diff generation + safe fix application
│   └── reporter.py      Colored output, JSON mode, file output
└── tui/
    └── dashboard.py     curses-based interactive TUI
```

## Notes

- Fixes are applied interactively — you confirm each one before it's written
- A `.bak` backup is created automatically before any file is modified
- Run with `--no-ai` for fast static-only analysis (no API key needed)
- Large files are chunked automatically before sending to AI
