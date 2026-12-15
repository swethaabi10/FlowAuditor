"""CLI entry point for Flow Auditor (defaults to /data/in -> /data/out)."""
import sys

from .auditor import audit


def main() -> None:
    in_dir = sys.argv[1] if len(sys.argv) > 1 else "/data/in"
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "/data/out"
    audit(in_dir, out_dir)


if __name__ == "__main__":
    main()
