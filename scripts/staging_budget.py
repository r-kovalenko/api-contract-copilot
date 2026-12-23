"""Compare user-supplied staging estimates offline in USD. No AWS access."""

import argparse
import re
from decimal import ROUND_CEILING, Decimal

OPTIONS = ("public-ecs", "private-ecs", "short-sessions", "ec2")


def amount(value, places=2):
    if not re.fullmatch(rf"[0-9]{{1,9}}(?:\.[0-9]{{1,{places}}})?", value):
        raise ValueError("Use unsigned decimal amounts within the allowed precision")
    return Decimal(value)


def compare(ceiling, estimates):
    limit = amount(ceiling)
    if not limit:
        raise ValueError("Monthly ceiling must be positive")
    rows = {}
    for name, fixed, hourly, hours, extras in estimates:
        if name not in OPTIONS or name in rows:
            raise ValueError("Choose each supported option at most once")
        duration = amount(hours)
        if duration > 744:
            raise ValueError("Active hours must be at most 744 per month")
        baseline = amount(fixed) + amount(extras)
        rate = amount(hourly, 8)
        available = limit - baseline
        max_hours = None
        if available >= 0:
            max_hours = min(744, int(available // rate)) if rate else 744
        total = baseline + rate * duration
        total = total.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
        rows[name] = (total, limit - total, max_hours)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ceiling", required=True, help="Monthly USD ceiling")
    parser.add_argument(
        "--option",
        nargs=5,
        action="append",
        required=True,
        metavar=("NAME", "FIXED", "HOURLY", "HOURS", "EXTRAS"),
        help=", ".join(OPTIONS),
    )
    args = parser.parse_args()
    try:
        rows = compare(args.ceiling, args.option)
    except ValueError as error:
        parser.error(str(error))
    print("Estimate only. No spending approval.")
    print("| Option | Monthly USD | Remaining USD | Budget | Max whole hours |")
    print("| --- | ---: | ---: | --- | ---: |")
    for name, (total, margin, max_hours) in rows.items():
        status = "Over" if margin < 0 else "Within"
        hours = "Over at idle" if max_hours is None else str(max_hours)
        print(f"| {name} | {total:.2f} | {margin:.2f} | {status} | {hours} |")


if __name__ == "__main__":
    main()
