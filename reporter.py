"""
core/reporter.py

Handles:
  - Colored terminal output
  - Plain text / no-color mode for redirection
  - JSON output mode
  - Writing to output file
"""

import sys
import json
from datetime import datetime


SEVERITY_ICONS = {
    "error":   "✖",
    "warning": "⚠",
    "info":    "ℹ",
}

SEVERITY_COLORS = {
    "error":   "\033[31m",   # red
    "warning": "\033[33m",   # yellow
    "info":    "\033[36m",   # cyan
}

QUALITY_COLORS = {
    "good":    "\033[32m",   # green
    "fair":    "\033[33m",   # yellow
    "poor":    "\033[31m",   # red
    "unknown": "\033[90m",   # grey
}

RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
GREEN  = "\033[32m"
CYAN   = "\033[36m"
YELLOW = "\033[33m"
RED    = "\033[31m"


class Reporter:

    def __init__(self, use_color: bool = True,
                 output_file: str = None,
                 json_mode: bool = False):
        self.use_color = use_color
        self.json_mode = json_mode
        self._collected = []   # For JSON mode — collect all results

        if output_file:
            self.stream = open(output_file, "w")
            self.use_color = False   # No ANSI codes in files
        else:
            self.stream = sys.stdout

    def close(self):
        if self.json_mode:
            json.dump(self._collected, self.stream, indent=2)
            self.stream.write("\n")
        if self.stream is not sys.stdout:
            self.stream.close()

    # ── Internal helpers ───────────────────────────────────────────────────────

    def _c(self, text: str, color_code: str) -> str:
        if self.use_color:
            return f"{color_code}{text}{RESET}"
        return text

    def _write(self, text: str = ""):
        if not self.json_mode:
            self.stream.write(text + "\n")
            self.stream.flush()

    # ── Public output methods ──────────────────────────────────────────────────

    def print_header(self, message: str):
        ts = datetime.now().strftime("%H:%M:%S")
        line = "═" * 60
        self._write(self._c(line, BOLD))
        self._write(self._c(f"  codewise  │  {message}  │  {ts}", BOLD))
        self._write(self._c(line, BOLD))

    def print_file_header(self, filepath: str):
        self._write()
        self._write(self._c(f"▶ {filepath}", BOLD + CYAN))
        self._write(self._c("─" * 60, DIM))

    def print_scan_results(self, scan_result: dict):
        language = scan_result["language"]
        line_count = scan_result["line_count"]
        issues = scan_result["issues"]
        ec = scan_result["error_count"]
        wc = scan_result["warning_count"]
        ic = scan_result["info_count"]

        # File stats
        self._write(
            f"  Language: {self._c(language, CYAN)}  │  "
            f"Lines: {line_count}  │  "
            f"Issues: {self._c(str(ec), RED)} errors  "
            f"{self._c(str(wc), YELLOW)} warnings  "
            f"{self._c(str(ic), CYAN)} info"
        )

        if not issues:
            self._write(self._c("  ✓ No static issues found", GREEN))
            return

        self._write()
        for issue in issues:
            sev = issue["severity"]
            icon = SEVERITY_ICONS.get(sev, "?")
            color = SEVERITY_COLORS.get(sev, "")
            line_ref = f"L{issue['line']:>4}" if issue.get("line") else "     "
            self._write(
                f"  {self._c(icon + ' ' + sev.upper(), color)}  "
                f"{self._c(line_ref, DIM)}  {issue['description']}"
            )
            if issue.get("content"):
                self._write(self._c(f"           → {issue['content'][:80]}", DIM))

    def print_ai_results(self, ai_result: dict):
        if "error" in ai_result:
            self._write(self._c(f"\n  [AI Error] {ai_result['error']}", RED))
            return

        self._write()
        self._write(self._c("  ── AI Analysis ──", BOLD))

        # Explanation
        if ai_result.get("explanation"):
            self._write()
            self._write(self._c("  What it does:", BOLD))
            for line in ai_result["explanation"].splitlines():
                self._write(f"    {line}")

        # Quality
        quality = ai_result.get("overall_quality", "unknown")
        q_color = QUALITY_COLORS.get(quality, "")
        self._write()
        self._write(f"  Quality: {self._c(quality.upper(), q_color)}")

        # Summary
        if ai_result.get("summary"):
            self._write(f"  {ai_result['summary']}")

        # AI flaws
        flaws = ai_result.get("flaws", [])
        if flaws:
            self._write()
            self._write(self._c("  AI-detected issues:", BOLD))
            for flaw in flaws:
                sev = flaw.get("severity", "info")
                icon = SEVERITY_ICONS.get(sev, "?")
                color = SEVERITY_COLORS.get(sev, "")
                line_ref = f"L{flaw['line']:>4}" if flaw.get("line") else "     "
                self._write(
                    f"  {self._c(icon + ' ' + sev.upper(), color)}  "
                    f"{self._c(line_ref, DIM)}  {flaw.get('title', '')}"
                )
                if flaw.get("description"):
                    self._write(self._c(f"           {flaw['description']}", DIM))

        # Suggestions count
        suggestions = ai_result.get("suggestions", [])
        if suggestions:
            self._write()
            self._write(
                self._c(
                    f"  {len(suggestions)} fix suggestion(s) available — run with --fix to apply",
                    YELLOW
                )
            )

    def print_summary(self, all_results: list):
        self._write()
        self._write(self._c("═" * 60, BOLD))
        self._write(self._c("  Summary", BOLD))
        self._write(self._c("─" * 60, DIM))

        total_errors   = sum(r["scan"]["error_count"]   for r in all_results)
        total_warnings = sum(r["scan"]["warning_count"] for r in all_results)
        total_info     = sum(r["scan"]["info_count"]    for r in all_results)
        total_files    = len(all_results)

        self._write(f"  Files analyzed : {total_files}")
        self._write(
            f"  Total issues   : "
            f"{self._c(str(total_errors), RED)} errors  "
            f"{self._c(str(total_warnings), YELLOW)} warnings  "
            f"{self._c(str(total_info), CYAN)} info"
        )

        if total_errors == 0 and total_warnings == 0:
            self._write(self._c("\n  ✓ All clean!", GREEN))
        elif total_errors > 0:
            self._write(self._c(f"\n  ✖ {total_errors} error(s) need attention", RED))
        else:
            self._write(self._c(f"\n  ⚠ {total_warnings} warning(s) to review", YELLOW))

        self._write(self._c("═" * 60, BOLD))

        # Collect for JSON mode
        self._collected = all_results
