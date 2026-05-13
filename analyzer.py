"""
core/analyzer.py

Handles:
  - Reading file content (with chunking for large files)
  - Building language-aware prompts
  - Calling Anthropic API
  - Parsing structured AI response
"""

import os
import json
import urllib.request
import urllib.error
from pathlib import Path


# Max lines to send to AI in one chunk (avoids context overflow)
MAX_LINES_PER_CHUNK = 300

SYSTEM_PROMPT = """You are a senior code reviewer and software engineer.
You analyze code for:
1. What the code does (explanation)
2. Logic flaws, anti-patterns, and bad practices
3. Syntax issues that may cause runtime errors
4. Security vulnerabilities
5. Suggested fixes with concrete diffs

Respond ONLY with a valid JSON object. No markdown, no backticks, no preamble.

Schema:
{
  "explanation": "string — what this code does in 2-4 sentences",
  "flaws": [
    {
      "line": <int or null>,
      "severity": "error|warning|info",
      "title": "short title",
      "description": "detailed explanation of the problem"
    }
  ],
  "suggestions": [
    {
      "title": "short description of the fix",
      "confidence": "high|medium|low",
      "original": "the exact original code line(s)",
      "replacement": "the fixed code line(s)",
      "explanation": "why this fix helps"
    }
  ],
  "overall_quality": "good|fair|poor",
  "summary": "1-2 sentence overall assessment"
}
"""


def build_user_prompt(filepath: str, language: str, code: str,
                      scan_issues: list, explain: bool, suggest_fixes: bool) -> str:
    issues_text = ""
    if scan_issues:
        issues_text = "\n\nStatic analysis already found these issues:\n"
        for issue in scan_issues:
            issues_text += f"  Line {issue['line']} [{issue['severity'].upper()}]: {issue['description']}\n"

    tasks = []
    if explain:
        tasks.append("Explain what this code does")
    tasks.append("Identify logic flaws, anti-patterns, and potential runtime errors")
    if suggest_fixes:
        tasks.append("Provide concrete fix suggestions with original and replacement code")

    task_text = "\n".join(f"{i+1}. {t}" for i, t in enumerate(tasks))

    return f"""Language: {language}
File: {filepath}
{issues_text}

Tasks:
{task_text}

Code:
```{language}
{code}
```"""


class Analyzer:

    def __init__(self):
        self.api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = "claude-sonnet-4-20250514"
        self.api_url = "https://api.anthropic.com/v1/messages"

    def _read_file_chunked(self, filepath: str) -> list[str]:
        """Read file and split into chunks of MAX_LINES_PER_CHUNK."""
        with open(filepath, "r", errors="replace") as f:
            lines = f.readlines()

        chunks = []
        for i in range(0, len(lines), MAX_LINES_PER_CHUNK):
            chunk = "".join(lines[i:i + MAX_LINES_PER_CHUNK])
            chunks.append(chunk)
        return chunks

    def _call_api(self, user_prompt: str) -> dict:
        """Call Anthropic API and return parsed JSON response."""
        if not self.api_key:
            return self._mock_response()

        payload = json.dumps({
            "model": self.model,
            "max_tokens": 2048,
            "system": SYSTEM_PROMPT,
            "messages": [
                {"role": "user", "content": user_prompt}
            ]
        }).encode("utf-8")

        req = urllib.request.Request(
            self.api_url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01"
            },
            method="POST"
        )

        try:
            with urllib.request.urlopen(req) as response:
                raw = json.loads(response.read().decode("utf-8"))
                text = raw["content"][0]["text"]
                # Strip any accidental markdown fences
                text = text.replace("```json", "").replace("```", "").strip()
                return json.loads(text)
        except urllib.error.HTTPError as e:
            body = e.read().decode()
            return {"error": f"API error {e.code}: {body}", "flaws": [], "suggestions": []}
        except json.JSONDecodeError as e:
            return {"error": f"Failed to parse AI response: {e}", "flaws": [], "suggestions": []}
        except Exception as e:
            return {"error": str(e), "flaws": [], "suggestions": []}

    def _mock_response(self) -> dict:
        """Fallback when no API key is set — for testing the pipeline."""
        return {
            "explanation": "[No ANTHROPIC_API_KEY set — AI layer disabled]",
            "flaws": [],
            "suggestions": [],
            "overall_quality": "unknown",
            "summary": "Set ANTHROPIC_API_KEY to enable AI analysis."
        }

    def analyze(self, filepath: str, scan_result: dict,
                explain: bool = False, suggest_fixes: bool = False) -> dict:
        """
        Run AI analysis on a file.
        Chunks large files and merges results.
        """
        language = scan_result["language"]
        scan_issues = scan_result["issues"]
        chunks = self._read_file_chunked(filepath)

        all_flaws = []
        all_suggestions = []
        explanation = ""
        overall_quality = "good"
        summary = ""

        for idx, chunk in enumerate(chunks):
            chunk_label = f"{filepath}" if len(chunks) == 1 else f"{filepath} (chunk {idx+1}/{len(chunks)})"
            prompt = build_user_prompt(
                filepath=chunk_label,
                language=language,
                code=chunk,
                scan_issues=scan_issues if idx == 0 else [],
                explain=(explain and idx == 0),
                suggest_fixes=suggest_fixes
            )

            result = self._call_api(prompt)

            if idx == 0:
                explanation = result.get("explanation", "")
                overall_quality = result.get("overall_quality", "unknown")
                summary = result.get("summary", "")

            all_flaws += result.get("flaws", [])
            all_suggestions += result.get("suggestions", [])

            if "error" in result:
                return {
                    "error": result["error"],
                    "explanation": "",
                    "flaws": [],
                    "suggestions": [],
                    "overall_quality": "unknown",
                    "summary": ""
                }

        return {
            "explanation": explanation,
            "flaws": all_flaws,
            "suggestions": all_suggestions,
            "overall_quality": overall_quality,
            "summary": summary,
            "chunks_analyzed": len(chunks)
        }
