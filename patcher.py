"""
core/patcher.py

Handles:
  - Generating unified diffs from AI suggestions
  - Interactive confirmation per fix
  - Applying fixes via sed or Python string replacement
  - Creating .bak backup before any modification
"""

import os
import shutil
import difflib
import subprocess
import tempfile
from pathlib import Path


COLORS = {
    "green":  "\033[32m",
    "red":    "\033[31m",
    "yellow": "\033[33m",
    "cyan":   "\033[36m",
    "reset":  "\033[0m",
    "bold":   "\033[1m",
}


def colorize(text: str, color: str, use_color: bool = True) -> str:
    if not use_color:
        return text
    return f"{COLORS.get(color, '')}{text}{COLORS['reset']}"


class Patcher:

    def __init__(self, use_color: bool = True):
        self.use_color = use_color

    def _backup(self, filepath: str) -> str:
        """Create a .bak copy before touching the file."""
        bak = filepath + ".bak"
        shutil.copy2(filepath, bak)
        return bak

    def _read_file(self, filepath: str) -> list[str]:
        with open(filepath, "r", errors="replace") as f:
            return f.readlines()

    def _write_file(self, filepath: str, lines: list[str]):
        with open(filepath, "w") as f:
            f.writelines(lines)

    def generate_diff(self, original_lines: list[str],
                      modified_lines: list[str], filepath: str) -> str:
        """Generate a unified diff string."""
        diff = difflib.unified_diff(
            original_lines,
            modified_lines,
            fromfile=f"a/{filepath}",
            tofile=f"b/{filepath}",
            lineterm=""
        )
        return "\n".join(diff)

    def print_diff(self, diff_text: str):
        """Print a colored unified diff."""
        for line in diff_text.splitlines():
            if line.startswith("+++") or line.startswith("---"):
                print(colorize(line, "bold", self.use_color))
            elif line.startswith("+"):
                print(colorize(line, "green", self.use_color))
            elif line.startswith("-"):
                print(colorize(line, "red", self.use_color))
            elif line.startswith("@@"):
                print(colorize(line, "cyan", self.use_color))
            else:
                print(line)

    def _apply_replacement(self, lines: list[str],
                            original: str, replacement: str) -> tuple[list[str], int]:
        """
        Try to replace `original` text with `replacement` in the file lines.
        Returns (new_lines, count_of_replacements).
        """
        original_content = "".join(lines)

        if original not in original_content:
            # Try line-stripped match
            stripped_original = original.strip()
            for i, line in enumerate(lines):
                if line.strip() == stripped_original:
                    # Preserve indentation
                    indent = len(line) - len(line.lstrip())
                    new_line = " " * indent + replacement.strip() + "\n"
                    new_lines = lines[:i] + [new_line] + lines[i+1:]
                    return new_lines, 1
            return lines, 0

        new_content = original_content.replace(original, replacement, 1)
        new_lines = new_content.splitlines(keepends=True)
        return new_lines, 1

    def apply_suggestions(self, filepath: str, suggestions: list[dict], reporter):
        """
        Walk through AI suggestions, show diffs, and ask user for confirmation.
        """
        if not suggestions:
            return

        print(colorize(f"\n  ── Fix suggestions for {filepath} ──", "cyan", self.use_color))

        original_lines = self._read_file(filepath)
        current_lines = list(original_lines)
        backed_up = False
        applied_count = 0

        for idx, suggestion in enumerate(suggestions, 1):
            title = suggestion.get("title", f"Fix {idx}")
            original_code = suggestion.get("original", "")
            replacement_code = suggestion.get("replacement", "")
            explanation = suggestion.get("explanation", "")
            confidence = suggestion.get("confidence", "medium")

            if not original_code or not replacement_code:
                continue

            # Show suggestion header
            conf_color = {"high": "green", "medium": "yellow", "low": "red"}.get(confidence, "yellow")
            print(f"\n  [{idx}/{len(suggestions)}] {colorize(title, 'bold', self.use_color)}")
            print(f"  Confidence: {colorize(confidence.upper(), conf_color, self.use_color)}")
            if explanation:
                print(f"  Why: {explanation}")

            # Generate and show diff
            test_lines, count = self._apply_replacement(
                list(current_lines), original_code, replacement_code
            )

            if count == 0:
                print(colorize("  ⚠ Could not locate this code in file — skipping", "yellow", self.use_color))
                continue

            diff_text = self.generate_diff(current_lines, test_lines, filepath)
            if diff_text:
                self.print_diff(diff_text)
            else:
                print(colorize("  (no visible diff — code may already be correct)", "yellow", self.use_color))
                continue

            # Ask for confirmation
            while True:
                choice = input(
                    colorize("  Apply this fix? [y/n/q(quit)] ", "yellow", self.use_color)
                ).strip().lower()
                if choice in ("y", "n", "q", "yes", "no", "quit"):
                    break
                print("  Please enter y, n, or q")

            if choice in ("q", "quit"):
                print(colorize("  Stopping fix application.", "yellow", self.use_color))
                break

            if choice in ("y", "yes"):
                if not backed_up:
                    bak = self._backup(filepath)
                    print(colorize(f"  Backup created: {bak}", "cyan", self.use_color))
                    backed_up = True

                current_lines = test_lines
                applied_count += 1
                print(colorize("  ✓ Fix applied", "green", self.use_color))
            else:
                print(colorize("  Skipped", "yellow", self.use_color))

        # Write final state to file
        if applied_count > 0:
            self._write_file(filepath, current_lines)
            print(colorize(
                f"\n  ✓ {applied_count} fix(es) written to {filepath}",
                "green", self.use_color
            ))
        else:
            print(colorize("\n  No fixes applied.", "yellow", self.use_color))
