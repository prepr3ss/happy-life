from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from recommendations import build_recommendations

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_PATH = BASE_DIR / "data" / "recommendations.json"


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the daily Happy Life follow-up recommendation list.")
    parser.add_argument("--limit", type=int, default=15)
    parser.add_argument("--no-llm", action="store_true", help="Use deterministic templates only.")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    result = build_recommendations(limit=args.limit, use_llm=not args.no_llm)
    if args.dry_run:
        print(json.dumps({"generated_at": result["generated_at"], "count": result["count"]}, ensure_ascii=False))
        return 0

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT_PATH.with_name(OUTPUT_PATH.name + ".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, OUTPUT_PATH)
    print(f"Generated {result['count']} recommendations at {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())