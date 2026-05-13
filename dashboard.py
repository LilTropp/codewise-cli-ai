"""
tui/dashboard.py

Interactive TUI for codewise.
Layout:
  ┌─────────────────┬──────────────────────────────┐
  │  FILE BROWSER   │  ANALYSIS PANEL              │
  │                 │                              │
  │  > index.html   │  [Issues]  [AI]  [Fixes]     │
  │    style.css    │                              │
  │    app.js       │  ...results here...          │
  └─────────────────┴──────────────────────────────┘
  [q] Quit  [r] Scan  [f] Fix  [e] Explain  [Tab] Switch panel
"""

import curses
import os
import threading
import textwrap
from pathlib import Path

import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from core.scanner import Scanner
from core.analyzer import Analyzer


SUPPORTED_EXTS = {".html", ".htm", ".css", ".js", ".ts", ".py", ".c", ".h", ".sh"}


class Dashboard:

    def __init__(self):
        self.scanner  = Scanner()
        self.analyzer = Analyzer()
        self.files: list[str] = []
        self.selected_idx = 0
        self.active_panel = 0       # 0 = file list, 1 = analysis
        self.analysis_lines: list[str] = []
        self.analysis_scroll = 0
        self.status_msg = "Welcome to codewise TUI  │  [q] Quit  [r] Scan dir  [Enter] Analyze"
        self.loading = False
        self.cwd = os.getcwd()

    def run(self):
        curses.wrapper(self._main)

    def _main(self, stdscr):
        curses.curs_set(0)
        curses.start_color()
        curses.use_default_colors()

        # Color pairs
        curses.init_pair(1, curses.COLOR_CYAN,   -1)   # headers
        curses.init_pair(2, curses.COLOR_GREEN,  -1)   # good / selected
        curses.init_pair(3, curses.COLOR_YELLOW, -1)   # warnings
        curses.init_pair(4, curses.COLOR_RED,    -1)   # errors
        curses.init_pair(5, curses.COLOR_BLACK,  curses.COLOR_CYAN)  # highlight
        curses.init_pair(6, curses.COLOR_WHITE,  -1)

        self.stdscr = stdscr
        self._load_files_in_cwd()

        while True:
            self._draw(stdscr)
            key = stdscr.getch()

            if key == ord("q"):
                break

            elif key == ord("\t"):              # Tab — switch panel
                self.active_panel = 1 - self.active_panel

            elif key in (curses.KEY_UP, ord("k")):
                if self.active_panel == 0:
                    self.selected_idx = max(0, self.selected_idx - 1)
                else:
                    self.analysis_scroll = max(0, self.analysis_scroll - 1)

            elif key in (curses.KEY_DOWN, ord("j")):
                if self.active_panel == 0:
                    self.selected_idx = min(len(self.files) - 1, self.selected_idx + 1)
                else:
                    max_scroll = max(0, len(self.analysis_lines) - 10)
                    self.analysis_scroll = min(max_scroll, self.analysis_scroll + 1)

            elif key in (curses.KEY_ENTER, ord("\n"), ord("\r")):
                if self.files:
                    self._run_analysis(explain=False, suggest_fixes=False)

            elif key == ord("e"):
                if self.files:
                    self._run_analysis(explain=True, suggest_fixes=False)

            elif key == ord("f"):
                if self.files:
                    self._run_analysis(explain=True, suggest_fixes=True)

            elif key == ord("r"):
                self._prompt_and_load_dir(stdscr)

            elif key == ord("n"):
                # --no-ai mode
                if self.files:
                    self._run_static_only()

    def _load_files_in_cwd(self):
        """Load supported files from current directory (non-recursive)."""
        found = []
        try:
            for entry in sorted(os.scandir(self.cwd), key=lambda e: e.name):
                if entry.is_file() and Path(entry.name).suffix.lower() in SUPPORTED_EXTS:
                    found.append(entry.path)
        except PermissionError:
            pass
        self.files = found
        self.selected_idx = 0
        self.status_msg = f"Loaded {len(self.files)} file(s) from {self.cwd}"

    def _prompt_and_load_dir(self, stdscr):
        """Ask user for a directory path and scan it."""
        h, w = stdscr.getmaxyx()
        curses.echo()
        curses.curs_set(1)
        stdscr.addstr(h - 1, 0, "Scan dir: " + " " * (w - 11))
        stdscr.refresh()
        path_bytes = stdscr.getstr(h - 1, 10, w - 12)
        curses.noecho()
        curses.curs_set(0)

        path = path_bytes.decode("utf-8", errors="replace").strip()
        if not path:
            path = self.cwd

        if os.path.isdir(path):
            self.cwd = path
            self.files = self.scanner.find_files(path)
            self.selected_idx = 0
            self.status_msg = f"Found {len(self.files)} file(s) in {path}"
        else:
            self.status_msg = f"Not a directory: {path}"

    def _run_static_only(self):
        filepath = self.files[self.selected_idx]
        self.status_msg = f"Scanning {os.path.basename(filepath)}..."
        self.analysis_lines = []
        self.analysis_scroll = 0

        result = self.scanner.scan_file(filepath)
        lines = self._format_scan_result(result)
        self.analysis_lines = lines
        self.status_msg = (
            f"{os.path.basename(filepath)} — "
            f"{result['error_count']} errors  "
            f"{result['warning_count']} warnings  "
            f"{result['info_count']} info"
        )

    def _run_analysis(self, explain: bool, suggest_fixes: bool):
        """Run full analysis in a background thread to keep TUI responsive."""
        if self.loading:
            return
        filepath = self.files[self.selected_idx]
        self.loading = True
        self.analysis_lines = ["  Loading..."]
        self.analysis_scroll = 0
        self.status_msg = f"Analyzing {os.path.basename(filepath)}..."

        def worker():
            scan_result = self.scanner.scan_file(filepath)
            ai_result = self.analyzer.analyze(
                filepath=filepath,
                scan_result=scan_result,
                explain=explain,
                suggest_fixes=suggest_fixes
            )
            lines = self._format_scan_result(scan_result)
            lines += self._format_ai_result(ai_result)
            self.analysis_lines = lines
            self.status_msg = (
                f"{os.path.basename(filepath)} — "
                f"Quality: {ai_result.get('overall_quality','?').upper()}"
            )
            self.loading = False

        t = threading.Thread(target=worker, daemon=True)
        t.start()

    def _format_scan_result(self, r: dict) -> list[str]:
        lines = []
        lines.append(f"  ── Static Analysis: {r['filepath']} ──")
        lines.append(f"  Language: {r['language']}   Lines: {r['line_count']}")
        lines.append("")
        if not r["issues"]:
            lines.append("  ✓ No static issues found")
        else:
            for issue in r["issues"]:
                sev = issue["severity"].upper()
                lines.append(f"  [{sev:7}] L{issue['line']:>4}  {issue['description']}")
                if issue.get("content"):
                    lines.append(f"            → {issue['content'][:70]}")
        lines.append("")
        return lines

    def _format_ai_result(self, r: dict) -> list[str]:
        lines = []
        if "error" in r:
            lines.append(f"  [AI ERROR] {r['error']}")
            return lines

        lines.append("  ── AI Analysis ──")
        lines.append("")

        if r.get("explanation"):
            lines.append("  What it does:")
            for l in textwrap.wrap(r["explanation"], width=56):
                lines.append(f"    {l}")
            lines.append("")

        quality = r.get("overall_quality", "unknown")
        lines.append(f"  Quality: {quality.upper()}")
        if r.get("summary"):
            for l in textwrap.wrap(r["summary"], width=56):
                lines.append(f"  {l}")
        lines.append("")

        flaws = r.get("flaws", [])
        if flaws:
            lines.append("  AI-detected issues:")
            for flaw in flaws:
                sev = flaw.get("severity", "info").upper()
                line_ref = f"L{flaw['line']}" if flaw.get("line") else "   "
                lines.append(f"  [{sev:7}] {line_ref:>5}  {flaw.get('title','')}")
                if flaw.get("description"):
                    for l in textwrap.wrap(flaw["description"], width=52):
                        lines.append(f"            {l}")
            lines.append("")

        suggestions = r.get("suggestions", [])
        if suggestions:
            lines.append(f"  {len(suggestions)} fix suggestion(s) — run CLI with --fix to apply")

        return lines

    def _draw(self, stdscr):
        stdscr.erase()
        h, w = stdscr.getmaxyx()

        left_w = max(20, w // 3)
        right_w = w - left_w - 1

        # ── Left panel: file list ──────────────────────────────────────────────
        title = " FILES "
        border_attr = curses.color_pair(1) | curses.A_BOLD if self.active_panel == 0 else curses.color_pair(6)
        self._safe_addstr(stdscr, 0, 0, f"╔{'═' * (left_w - 2)}╗", border_attr)
        self._safe_addstr(stdscr, 0, 2, title, curses.color_pair(1) | curses.A_BOLD)

        visible_rows = h - 3
        start = max(0, self.selected_idx - visible_rows + 1)

        for row, idx in enumerate(range(start, min(start + visible_rows, len(self.files)))):
            filepath = self.files[idx]
            name = os.path.basename(filepath)
            display = name[:left_w - 4]
            y = row + 1
            if y >= h - 1:
                break
            if idx == self.selected_idx:
                attr = curses.color_pair(5) | curses.A_BOLD
                self._safe_addstr(stdscr, y, 0, f"║ ▶ {display:<{left_w - 5}}", attr)
            else:
                self._safe_addstr(stdscr, y, 0, f"║   {display:<{left_w - 5}}", curses.color_pair(6))

        for row in range(len(self.files), visible_rows):
            y = row + 1
            if y >= h - 1:
                break
            self._safe_addstr(stdscr, y, 0, "║" + " " * (left_w - 2))

        self._safe_addstr(stdscr, h - 2, 0, f"╚{'═' * (left_w - 2)}╝", border_attr)

        # ── Divider ────────────────────────────────────────────────────────────
        for row in range(h - 1):
            self._safe_addstr(stdscr, row, left_w, "│", curses.color_pair(6))

        # ── Right panel: analysis ──────────────────────────────────────────────
        r_border = curses.color_pair(1) | curses.A_BOLD if self.active_panel == 1 else curses.color_pair(6)
        r_title = " ANALYSIS "
        self._safe_addstr(stdscr, 0, left_w + 1, f"╔{'═' * (right_w - 2)}╗", r_border)
        self._safe_addstr(stdscr, 0, left_w + 3, r_title, curses.color_pair(1) | curses.A_BOLD)

        analysis_rows = h - 3
        visible_lines = self.analysis_lines[self.analysis_scroll:self.analysis_scroll + analysis_rows]

        for row, line in enumerate(visible_lines):
            y = row + 1
            if y >= h - 1:
                break
            # Color based on content
            if "[ERROR" in line:
                attr = curses.color_pair(4)
            elif "[WARNING" in line:
                attr = curses.color_pair(3)
            elif "[INFO" in line or "✓" in line:
                attr = curses.color_pair(2)
            elif "──" in line or "AI Analysis" in line:
                attr = curses.color_pair(1) | curses.A_BOLD
            else:
                attr = curses.color_pair(6)

            display = line[:right_w - 3]
            self._safe_addstr(stdscr, y, left_w + 2, f"{display:<{right_w - 3}}", attr)

        self._safe_addstr(stdscr, h - 2, left_w + 1, f"╚{'═' * (right_w - 2)}╝", r_border)

        # ── Status bar ─────────────────────────────────────────────────────────
        keys = "[q]Quit [Tab]Switch [↑↓]Nav [Enter]Analyze [e]Explain [f]Fix [n]NoAI [r]ScanDir"
        status = self.status_msg[:w - len(keys) - 3]
        bar = f" {status}  {keys}"
        self._safe_addstr(stdscr, h - 1, 0, bar[:w - 1], curses.color_pair(5))

        stdscr.refresh()

    def _safe_addstr(self, stdscr, y, x, text, attr=0):
        h, w = stdscr.getmaxyx()
        if y < 0 or y >= h or x < 0 or x >= w:
            return
        try:
            stdscr.addstr(y, x, text[:w - x], attr)
        except curses.error:
            pass
