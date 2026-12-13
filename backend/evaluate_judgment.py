"""Standalone evaluation: default validates input without keys or network calls."""

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from app.services.judgment_service import JudgmentRequest, get_judgment_service


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--mode", choices=["llm", "jev", "compare"], default="llm")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Make billable model calls (compare makes two)",
    )
    args = parser.parse_args()
    request = JudgmentRequest.model_validate_json(args.input.read_text())
    if not args.live:
        print(
            json.dumps(
                {
                    "valid": True,
                    "input_id": request.input_id(),
                    "mode": args.mode,
                    "live_calls": 0,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    service = get_judgment_service(args.mode)
    result = asyncio.run(service.evaluate(request))
    result["primary"] = asdict(result["primary"])
    if result["shadow"]:
        result["shadow"] = asdict(result["shadow"])
    # Explicit evaluation output only: never invoked by Demo or application routes.
    result["input"] = request.model_dump()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not result["primary"]["success"] or (
        result["shadow"] and not result["shadow"]["success"]
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
