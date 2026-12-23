"""Doctor's public command surface: ``plan``, ``check``, ``validate``, ``explain``.

Every other ``atlas_doctor`` subcommand is internal: still callable by CI and
specialists, but hidden from ``--help``. A new public command must replace an
existing one (see ``tests/test_doctor_cli_surface.py``).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from .impact_engine import VIEWS, analyze

PUBLIC_COMMANDS = ("plan", "check", "validate", "explain")
GRAPH_MODES = {"live": "graph-live", "ui": "graph-ui", "compare": "graph-compare", "file": "file-audit"}
_HELP = {
    "plan": "Plan a change: scopes, rules, risk and the checks to run.",
    "check": "Fast local check of the change (targeted tests with --run-tests).",
    "validate": "Validate the change with canonical Atlas Integrity before a PR.",
    "explain": "Explain a plan, an impact (--view) or a ratchet rule (--rule).",
}
_TOOL_HELP = {
    "ruff": "Ruff lint rule. Details: `ruff rule {rule}`.",
    "pyright": "Pyright type rule. Details: https://microsoft.github.io/pyright/#/configuration?id={rule}",
    "vulture": "Vulture dead-code finding: remove the unused code or prove a dynamic use.",
}


def add_agent_options(parser: argparse.ArgumentParser) -> None:
    """Options shared by ``agent <action>`` and the public commands."""
    parser.add_argument('paths', nargs='*', help='Chemins relatifs du changement.')
    parser.add_argument('--compact', action='store_true',
                        help='Vue de lecture compacte pour plan --json; rapport détaillé sans ce flag.')
    parser.add_argument('--startup', action='store_true',
                        help='Group context index, independent work card and Doctor plan.')
    parser.add_argument('--quality', choices=('economy', 'balanced', 'best'))
    parser.add_argument('--received-rules', type=Path,
                        help='Explicit same-active-context retained exact ranges JSON; optional.')
    parser.add_argument('--include-rules', action='store_true',
                        help='Include exact missing BEFORE_EDIT rule text in grouped startup JSON.')
    parser.add_argument('--base-ref', default='HEAD')
    parser.add_argument('--structural', action='store_true')
    parser.add_argument('--level', choices=('SOFT', 'MEDIUM', 'HARD'))
    parser.add_argument('--run-tests', action='store_true', help='Autoriser les tests cibles pour check.')
    parser.add_argument('--run-oss', action='store_true',
                        help='Lancer le diagnostic OSS approuvé pour un check, consultatif uniquement.')
    parser.add_argument('--no-oss', action='store_true',
                        help='Désactiver les diagnostics OSS lors de check --run-tests.')
    parser.add_argument('--max-tests', type=int, choices=range(1, 9), default=None, metavar='1..8',
                        help='Liste courte au lieu de la sélection de la CI.')
    parser.add_argument('--timeout-seconds', type=int, choices=range(10, 1801), default=None, metavar='10..1800',
                        help='Durée maximale des tests ; par défaut, selon leur coût mesuré.')


def add_public_commands(sub: Any) -> None:
    for name in PUBLIC_COMMANDS:
        parser = sub.add_parser(name, help=_HELP[name], description=_HELP[name])
        add_agent_options(parser)
        if name == "explain":
            parser.add_argument('--view', choices=VIEWS, default='auto',
                                help='Impact view: auto (plan + impact), source, graph, consumers, change, tests.')
            parser.add_argument('--depth', type=int, choices=(1, 2), default=2)
            parser.add_argument('--symbol', help='Top-level symbol for the graph view.')
            parser.add_argument('--rule', help='Explain a static debt / architecture ratchet rule.')


def hide_internal(sub: Any) -> None:
    """Keep internal subcommands callable but list only the public ones."""
    sub._choices_actions = [action for action in sub._choices_actions
                            if action.dest in PUBLIC_COMMANDS]
    sub.metavar = "{" + ",".join(PUBLIC_COMMANDS) + "}"


def normalize_command(args: argparse.Namespace) -> None:
    """Route public commands and graph modes to their canonical handlers."""
    if args.command in {"plan", "check", "validate"}:
        args.agent_action, args.command = args.command, "agent"
    elif args.command == "graph" and getattr(args, "graph_mode", None):
        args.command = GRAPH_MODES[args.graph_mode]


def explain_rule(root: Path, rule: str) -> dict[str, Any]:
    from tools.static_debt import BASELINE
    from .architecture_rules import rule_help

    try:
        findings = json.loads(BASELINE.read_text(encoding="utf-8")).get("findings", {})
    except (OSError, ValueError):
        findings = {}
    tool = next((name for name, rules in findings.items() if rule in rules), None)
    paths = (findings.get(tool) or {}).get(rule, {}) if tool else {}
    why = rule_help(rule) if tool in (None, "atlas") else _TOOL_HELP.get(tool, "").format(rule=rule)
    known = bool(why) or tool is not None
    return {
        "schema_version": 1, "kind": "doctor_rule_explanation", "rule": rule,
        "status": "KNOWN" if known else "UNKNOWN", "exit_code": 0 if known else 2,
        "tool": tool, "why": why or "Unknown rule: see tools/static_debt_baseline.json.",
        "baseline_total": sum(paths.values()),
        "baseline_files": sorted(paths, key=lambda path: (-paths[path], path))[:20],
        "ratchet": "The total may only go down; a regression fails Static Debt in CI.",
    }


def command_explain(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    if args.rule:
        payload = explain_rule(root, args.rule)
        if not args.json:
            print(f"{payload['rule']} ({payload['tool'] or 'inconnu'}) : {payload['why']}")
            print(f"Dette de départ : {payload['baseline_total']}")
        return payload
    if not args.paths and args.view not in {"change", "tests"}:
        return {"schema_version": 1, "kind": "doctor_explain", "status": "BLOCKED",
                "exit_code": 2, "reason": "Give paths, --view change, --view tests or --rule."}
    if args.view == "auto":
        from tools.atlas_doctor import command_agent
        args.agent_action = "explain"
        payload = command_agent(root, args)
        payload["impact"] = analyze(root, list(args.paths), depth=args.depth, symbol=args.symbol)
        if not args.json:
            print(f"Impact : {payload['impact']['status']}")
        return payload
    try:
        payload = analyze(root, list(args.paths), view=args.view, depth=args.depth,
                          symbol=args.symbol, base_ref=args.base_ref)
    except (RuntimeError, ValueError) as exc:
        return {"schema_version": 1, "kind": "doctor_explain", "view": args.view,
                "status": "BLOCKED", "exit_code": 2, "reason": str(exc)}
    status = payload.get("status")
    payload["exit_code"] = (2 if status == "BLOCKED"
                            else 1 if (status == "REVIEW" and args.view in {"graph", "change"}
                                      or status == "UNCERTAIN")
                            else 0)
    if not args.json:
        print(f"Doctor explain --view {args.view} : {status}")
        print(payload.get("reason") or payload.get("limits") or "")
    return payload
