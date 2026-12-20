# SPDX-License-Identifier: MIT
# Author: Abu Samet Ibna Haque
"""Command-line entry point."""
import argparse
import json
import sys

from . import __version__
from .engine import allocate, sensitivity_sweep, top_two_break_even
from .rates import load_orders_csv, load_rate_card
from .report import render_csv, render_text, result_to_dict


def build_parser():
    p = argparse.ArgumentParser(
        prog="courier-choice-optimizer",
        description="Pick the courier that costs least per successful delivery, not per parcel.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("--rates", required=True, help="rate card JSON (seller's own negotiated rates)")
    p.add_argument("--orders", required=True, help="orders CSV")
    p.add_argument("--format", choices=("text", "json", "csv"), default="text")
    p.add_argument("--lang", choices=("en", "bn"), default="en")
    p.add_argument("--strict", action="store_true",
                   help="exit 2 if any order is unassigned or any row is invalid")
    p.add_argument("--annual-capital-rate", type=float, default=0.0,
                   help="percent per year; adds payout-delay carrying cost")
    p.add_argument("--speed-penalty-per-day", type=float, default=0.0,
                   help="BDT per avg delivery day added to ranking cost only")
    p.add_argument("--max-share-percent", type=float, default=None,
                   help="cap any single courier at this share of orders")
    p.add_argument("--sensitivity", action="store_true",
                   help="include success-rate sensitivity sweep and break-even")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        rate_card = load_rate_card(args.rates)
        orders, errors = load_orders_csv(args.orders)
        result = allocate(orders, rate_card,
                          annual_capital_rate=args.annual_capital_rate,
                          speed_penalty_per_day=args.speed_penalty_per_day,
                          max_share_percent=args.max_share_percent)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    sensitivity = break_even = None
    if args.sensitivity:
        sensitivity = sensitivity_sweep(
            orders, rate_card, annual_capital_rate=args.annual_capital_rate,
            speed_penalty_per_day=args.speed_penalty_per_day,
            max_share_percent=args.max_share_percent)
        break_even = top_two_break_even(orders, rate_card, args.annual_capital_rate,
                                        args.speed_penalty_per_day)
    if args.format == "json":
        print(json.dumps(result_to_dict(result, sensitivity, break_even, errors),
                         ensure_ascii=False, indent=2))
    elif args.format == "csv":
        sys.stdout.write(render_csv(result))
        for e in errors:
            print(f"invalid row: {e}", file=sys.stderr)
    else:
        sys.stdout.write(render_text(result, args.lang, sensitivity, break_even, errors))
    if args.strict and (result.unassigned or errors):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
