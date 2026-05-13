"""
core/scanner.py

Handles:
  - File discovery via `find`
  - File type detection via `file` command
  - Static pattern analysis via `grep`
  - Language-specific bad pattern libraries
"""

import subprocess
import os
import re
from pathlib import Path


# ── Supported languages ────────────────────────────────────────────────────────

LANGUAGE_MAP = {
    ".html": "html",
    ".htm":  "html",
    ".css":  "css",
    ".js":   "javascript",
    ".ts":   "typescript",
    ".py":   "python",
    ".c":    "c",
    ".h":    "c",
    ".sh":   "bash",
    ".bash": "bash",
}

# ── Pattern library ────────────────────────────────────────────────────────────
# Each entry: (pattern, severity, description)
# severity: "error" | "warning" | "info"

PATTERNS = {
    "html": [
        (r'<[a-zA-Z]+[^>]*[^/]>(?!.*</\1)',    "warning", "Possibly unclosed tag"),
        (r'style\s*=\s*"[^"]*"',                 "info",    "Inline style detected (consider CSS class)"),
        (r'onclick\s*=\s*"[^"]*"',               "warning", "Inline event handler (separation of concerns)"),
        (r'<img(?![^>]*alt=)',                    "warning", "img tag missing alt attribute"),
        (r'<a(?![^>]*href=)',                     "warning", "Anchor tag missing href"),
        (r'<!--.*?TODO.*?-->',                    "info",    "TODO comment found"),
        (r'&(?!amp;|lt;|gt;|quot;|apos;|#)',     "warning", "Unescaped & (should be &amp;)"),
        (r'<!DOCTYPE\s+html>',                   None,      None),   # presence check inverted below
    ],
    "css": [
        (r'!important',                          "warning", "!important used — specificity smell"),
        (r'color\s*:\s*#[0-9a-fA-F]{3,6}\b',    "info",    "Hardcoded color — consider CSS variable"),
        (r'^\s*\*\s*{',                          "warning", "Universal selector — performance concern"),
        (r'font-size\s*:\s*[0-9]+px',            "info",    "px font-size — consider rem for accessibility"),
        (r'/\*.*?TODO.*?\*/',                    "info",    "TODO comment found"),
        (r'z-index\s*:\s*[0-9]{3,}',            "warning", "Very high z-index value"),
    ],
    "javascript": [
        (r'\bvar\b',                             "warning", "var used — prefer let/const"),
        (r'==(?!=)',                             "warning", "Loose equality (==) — prefer ==="),
        (r'console\.log\(',                      "info",    "console.log left in code"),
        (r'eval\(',                              "error",   "eval() is dangerous — security risk"),
        (r'document\.write\(',                   "error",   "document.write() deprecated and risky"),
        (r'innerHTML\s*=\s*[^=]',               "warning", "innerHTML assignment — XSS risk"),
        (r'\/\/\s*TODO',                         "info",    "TODO comment found"),
        (r'undefined\s*==',                     "warning", "Comparing to undefined — use typeof"),
        (r'function\s*\([^)]*\)\s*{[^}]{500,}', "warning", "Function body very long — consider refactoring"),
    ],
    "python": [
        (r'except\s*:',                          "warning", "Bare except clause — catches everything"),
        (r'print\s*\(',                          "info",    "print() left in code"),
        (r'import \*',                           "warning", "Wildcard import — pollutes namespace"),
        (r'eval\(',                              "error",   "eval() — security risk"),
        (r'exec\(',                              "error",   "exec() — security risk"),
        (r'#\s*TODO',                            "info",    "TODO comment found"),
        (r'==\s*True\b',                         "info",    "Explicit == True comparison — use truthiness"),
        (r'==\s*False\b',                        "info",    "Explicit == False comparison — use 'not'"),
        (r'except\s+Exception\s*:',             "warning", "Catching broad Exception — be specific"),
    ],
    "c": [
        (r'gets\s*\(',                           "error",   "gets() is unsafe — use fgets()"),
        (r'strcpy\s*\(',                         "warning", "strcpy() — consider strncpy() for safety"),
        (r'sprintf\s*\(',                        "warning", "sprintf() — consider snprintf()"),
        (r'malloc\s*\(',                         "info",    "malloc() found — ensure free() is paired"),
        (r'//\s*TODO',                           "info",    "TODO comment found"),
        (r'scanf\s*\(',                          "warning", "scanf() without width limit — buffer overflow risk"),
    ],
    "bash": [
        (r'\bls\b.*\|',                          "info",    "Parsing ls output — consider globbing instead"),
        (r'\[\s*\$\w+\s*[=!]',                  "warning", "Unquoted variable in test — quote it"),
        (r'rm\s+-rf\s+/',                        "error",   "Dangerous rm -rf / pattern"),
        (r'#\s*TODO',                            "info",    "TODO comment found"),
        (r'echo\s+\$\w+\b(?![\"\'])',            "info",    "Unquoted echo of variable"),
        (r'`[^`]+`',                             "info",    "Backtick substitution — prefer $()"),
    ],
}

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


class Scanner:

    def find_files(self, directory: str) -> list[str]:
        """Use `find` to discover all supported source files in a directory."""
        extensions = list(LANGUAGE_MAP.keys())
        # Build: find <dir> \( -name "*.html" -o -name "*.js" ... \)
        name_clauses = []
        for ext in extensions:
            name_clauses += ["-o", "-name", f"*{ext}"]

        # Remove leading -o
        name_clauses = name_clauses[1:]

        cmd = ["find", directory, "-type", "f", "("] + name_clauses + [")"]
        # find needs escaped parens as separate args
        cmd = (
            ["find", directory, "-type", "f", r"\("]
            + name_clauses
            + [r"\)"]
        )
        # Simpler: use shell=True for complex find expressions
        ext_pattern = " -o ".join(f'-name "*{e}"' for e in extensions)
        shell_cmd = f'find "{directory}" -type f \\( {ext_pattern} \\)'

        result = subprocess.run(
            shell_cmd,
            shell=True,
            capture_output=True,
            text=True
        )

        files = [f.strip() for f in result.stdout.splitlines() if f.strip()]

        # Exclude common noise dirs
        excluded = {".git", "node_modules", "__pycache__", ".venv", "dist", "build"}
        files = [f for f in files if not any(ex in Path(f).parts for ex in excluded)]

        return sorted(files)

    def detect_language(self, filepath: str) -> str:
        """Detect language from extension, fall back to `file` command."""
        ext = Path(filepath).suffix.lower()
        if ext in LANGUAGE_MAP:
            return LANGUAGE_MAP[ext]

        # Fallback: use `file` command
        result = subprocess.run(
            ["file", "--brief", filepath],
            capture_output=True, text=True
        )
        output = result.stdout.lower()
        if "python" in output:
            return "python"
        if "bash" in output or "shell" in output:
            return "bash"
        if "html" in output:
            return "html"
        return "unknown"

    def grep_pattern(self, filepath: str, pattern: str) -> list[dict]:
        """Run grep on a file and return matches with line numbers."""
        result = subprocess.run(
            ["grep", "-nP", pattern, filepath],
            capture_output=True, text=True
        )
        matches = []
        for line in result.stdout.splitlines():
            parts = line.split(":", 1)
            if len(parts) == 2:
                lineno, content = parts
                matches.append({
                    "line": int(lineno),
                    "content": content.strip()
                })
        return matches

    def count_lines(self, filepath: str) -> int:
        """Use wc -l to count lines."""
        result = subprocess.run(
            ["wc", "-l", filepath],
            capture_output=True, text=True
        )
        try:
            return int(result.stdout.strip().split()[0])
        except (IndexError, ValueError):
            return 0

    def check_doctype(self, filepath: str, language: str) -> list[dict]:
        """HTML-specific: check for missing DOCTYPE."""
        if language != "html":
            return []
        result = subprocess.run(
            ["grep", "-i", "<!doctype", filepath],
            capture_output=True, text=True
        )
        if not result.stdout.strip():
            return [{
                "line": 1,
                "severity": "error",
                "description": "Missing <!DOCTYPE html> declaration",
                "content": "(not found)"
            }]
        return []

    def scan_file(self, filepath: str) -> dict:
        """
        Full static scan of a single file.
        Returns a structured result dict.
        """
        language = self.detect_language(filepath)
        line_count = self.count_lines(filepath)
        issues = []

        # HTML doctype special case
        issues += self.check_doctype(filepath, language)

        # Run all patterns for this language
        patterns = PATTERNS.get(language, [])
        for pattern, severity, description in patterns:
            if severity is None:
                continue
            matches = self.grep_pattern(filepath, pattern)
            for match in matches:
                issues.append({
                    "line": match["line"],
                    "severity": severity,
                    "description": description,
                    "content": match["content"],
                    "pattern": pattern,
                })

        # Deduplicate by (line, description)
        seen = set()
        unique_issues = []
        for issue in issues:
            key = (issue["line"], issue["description"])
            if key not in seen:
                seen.add(key)
                unique_issues.append(issue)

        # Sort by severity then line number
        unique_issues.sort(key=lambda i: (SEVERITY_ORDER.get(i["severity"], 99), i["line"]))

        return {
            "filepath": filepath,
            "language": language,
            "line_count": line_count,
            "issues": unique_issues,
            "error_count":   sum(1 for i in unique_issues if i["severity"] == "error"),
            "warning_count": sum(1 for i in unique_issues if i["severity"] == "warning"),
            "info_count":    sum(1 for i in unique_issues if i["severity"] == "info"),
        }
