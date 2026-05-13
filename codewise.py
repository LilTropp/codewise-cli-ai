#!/usr/bin/env python3
"""
codewise — AI-powered code analysis and editing tool
Usage:
  codewise <file>                    # Quick CLI analysis
  codewise <file> --fix              # Suggest + apply fixes
  codewise <dir> --recursive         # Whole project scan
  codewise --tui                     # Launch interactive TUI
"""

import argparse
import sys
import os

# Make sure submodules are importable
sys.path.insert(0, os.path.dirname(__file__))

from core.scanner import Scanner
from core.analyzer import Analyzer
from core.patcher import Patcher
from core.reporter import Reporter


def parse_args():
    parser = argparse.ArgumentParser(
        prog="codewise",
        description="AI-powered code analysis and editing tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )

    parser.add_argument(
        "target",
        nargs="?",
        help="File or directory to analyze"
    )
    parser.add_argument(
        "--recursive", "-r",
        action="store_true",
        help="Recursively scan a directory"
    )
    parser.add_argument(
        "--fix", "-f",
        action="store_true",
        help="Suggest fixes and optionally auto-apply them"
    )
    parser.add_argument(
        "--explain", "-e",
        action="store_true",
        help="Include AI explanation of what the code does"
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="Launch the interactive TUI"
    )
    parser.add_argument(
        "--output", "-o",
        metavar="FILE",
        help="Write report to file instead of stdout"
    )
    parser.add_argument(
        "--no-color",
        action="store_true",
        help="Disable colored output (for piping/redirection)"
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output results as JSON"
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Run only static pattern analysis, skip AI layer"
    )

    return parser.parse_args()


def run_cli(args):
    """Standard CLI mode — analyze a file or directory."""
    target = args.target

    if not target:
        print("[codewise] Error: provide a file or directory, or use --tui")
        sys.exit(1)

    if not os.path.exists(target):
        print(f"[codewise] Error: '{target}' does not exist")
        sys.exit(1)

    reporter = Reporter(
        use_color=not args.no_color,
        output_file=args.output,
        json_mode=args.json
    )

    scanner = Scanner()
    analyzer = Analyzer() if not args.no_ai else None
    patcher = Patcher() if args.fix else None

    # --- Discover files ---
    if os.path.isfile(target):
        files = [target]
    elif os.path.isdir(target) and args.recursive:
        files = scanner.find_files(target)
    elif os.path.isdir(target):
        print("[codewise] Directory given without --recursive. Use -r to scan recursively.")
        sys.exit(1)
    else:
        files = [target]

    reporter.print_header(f"Analyzing {len(files)} file(s)")

    all_results = []

    for filepath in files:
        reporter.print_file_header(filepath)

        # 1. Static scan (grep patterns, structure checks)
        scan_result = scanner.scan_file(filepath)
        reporter.print_scan_results(scan_result)

        result = {"file": filepath, "scan": scan_result, "ai": None}

        # 2. AI analysis
        if analyzer and (scan_result["issues"] or args.explain):
            ai_result = analyzer.analyze(
                filepath=filepath,
                scan_result=scan_result,
                explain=args.explain,
                suggest_fixes=args.fix
            )
            reporter.print_ai_results(ai_result)
            result["ai"] = ai_result

            # 3. Patch / fix application
            if patcher and ai_result.get("suggestions"):
                patcher.apply_suggestions(
                    filepath=filepath,
                    suggestions=ai_result["suggestions"],
                    reporter=reporter
                )

        all_results.append(result)

    reporter.print_summary(all_results)
    reporter.close()


def run_tui(args):
    """Launch the interactive TUI."""
    from tui.dashboard import Dashboard
    app = Dashboard()
    app.run()


def main():
    args = parse_args()

    if args.tui:
        run_tui(args)
    else:
        run_cli(args)


if __name__ == "__main__":
    main()
