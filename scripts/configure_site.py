import argparse
from pathlib import Path
from urllib.parse import urlparse


def main() -> int:
    parser = argparse.ArgumentParser(description="Configure the static site API endpoint")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--api-base-url", required=True)
    args = parser.parse_args()

    parsed = urlparse(args.api_base_url)
    if parsed.scheme != "https" or not parsed.netloc or parsed.path not in {"", "/"}:
        parser.error("--api-base-url must be an HTTPS origin without a path")

    source = args.input.read_text(encoding="utf-8")
    if "__API_BASE_URL__" not in source:
        raise SystemExit("The API URL placeholder is missing from index.html")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        source.replace("__API_BASE_URL__", args.api_base_url.rstrip("/")),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
