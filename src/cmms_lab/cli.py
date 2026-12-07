"""Command line: demo, analyze (also called report), check, policy, rules."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from cmms_lab import __version__
from cmms_lab.analysis import Analysis, analyze
from cmms_lab.demo import write_demo
from cmms_lab.html_report import to_html
from cmms_lab.loader import InputError, load
from cmms_lab.policy import POLICY_TOML, PolicyError, load_policy
from cmms_lab.reports import findings_csv, to_json, to_text
from cmms_lab.rules import RULES

FORMATS = {"text": to_text, "json": to_json, "html": to_html, "csv": findings_csv}
OUT_FILES = (("report.txt", "text"), ("report.json", "json"), ("report.html", "html"),
             ("findings.csv", "csv"))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cmms-lab", description="Maintenance work order review "
                                "from a CMMS export: a review queue with likely causes to "
                                "check.")
    p.add_argument("--version", action="version", version=f"cmms-lab {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("folder", help="a folder with assets.csv, pm_schedule.csv, crew.csv, "
                        "work_orders.csv and labor.csv")
        sp.add_argument("--policy", help="policy TOML (default: policy.toml in the folder, "
                        "else the built-in example policy)")
        sp.add_argument("-o", "--output", help="write to this file instead of stdout")

    d = sub.add_parser("demo", help="write the synthetic inputs and every output")
    d.add_argument("folder")
    d.add_argument("--inputs-only", action="store_true")
    d.add_argument("--seed", type=int, default=None, help="generator seed (default: the "
                   "committed demo's)")
    a = sub.add_parser("analyze", aliases=["report"], help="the full report as text, JSON, "
                       "HTML or CSV")
    common(a)
    a.add_argument("--format", choices=list(FORMATS), default="text")
    a.add_argument("--out-dir", help="write report.txt, report.json, report.html and "
                   "findings.csv here")
    c = sub.add_parser("check", help="list findings as CSV, exit 1 if any data-quality finding")
    common(c)
    c.add_argument("--rule", help="only this rule, such as CM003")
    c.add_argument("--asset", help="only findings on this asset, as named in assets.csv")
    po = sub.add_parser("policy", help="print the built-in example policy")
    po.add_argument("-o", "--output")
    sub.add_parser("rules", help="list the review rules and data-quality rules")
    return p


def _emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def _analysis(args: argparse.Namespace) -> Analysis:
    inp = load(args.folder)
    return analyze(inp, load_policy(args.policy, args.folder))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.cmd == "demo":
            kw = {} if args.seed is None else {"seed": args.seed}
            files = write_demo(args.folder, args.inputs_only, **kw)
            print(f"wrote {len(files)} files under {args.folder}")
            return 0
        if args.cmd == "policy":
            _emit(POLICY_TOML, args.output)
            return 0
        if args.cmd == "rules":
            for x in RULES.values():
                print(f"{x.id}  {x.severity:<6} {x.title}")
            return 0
        if args.cmd == "check" and args.rule and args.rule.upper() not in RULES:
            print(f"error: unknown rule {args.rule}", file=sys.stderr)
            return 2
        an = _analysis(args)
        if args.cmd == "check":
            if args.asset and args.asset not in an.inputs.assets:
                print(f"error: unknown asset {args.asset}", file=sys.stderr)
                return 2
            if args.rule:
                an.findings[:] = [f for f in an.findings if f.rule == args.rule.upper()]
            if args.asset:
                an.findings[:] = [f for f in an.findings if f.asset == args.asset]
            _emit(findings_csv(an), args.output)
            return 1 if any(f.severity == "data" for f in an.findings) else 0
        if args.out_dir:
            root = Path(args.out_dir)
            root.mkdir(parents=True, exist_ok=True)
            for name, fmt in OUT_FILES:
                (root / name).write_text(FORMATS[fmt](an), encoding="utf-8", newline="\n")
            print(f"wrote {len(OUT_FILES)} files under {args.out_dir}")
            return 0
        _emit(FORMATS[args.format](an), args.output)
        return 0
    except (InputError, PolicyError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
