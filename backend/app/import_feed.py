import argparse
import json
import sys

from app.feed_import import FeedFileError, run_import_command


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate or import a manual product feed")
    parser.add_argument("--source", required=True, help="Local JSON file or gs://bucket/object")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and record the run without changing products or offers (the default)",
    )
    mode.add_argument(
        "--commit",
        action="store_true",
        help="Write valid offers to the catalog",
    )
    args = parser.parse_args()

    try:
        report = run_import_command(args.source, dry_run=not args.commit)
    except FeedFileError as error:
        print(str(error), file=sys.stderr)
        return 2
    except Exception as error:
        print(f"Feed import failed: {error}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2, default=str))
    return 0 if report["status"] in {"succeeded", "validated"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
