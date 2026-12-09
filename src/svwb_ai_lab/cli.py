"""Command-line entry point."""

import argparse
from collections.abc import Sequence
from importlib.metadata import version


def main(argv: Sequence[str] | None = None) -> int:
    """Parse command-line arguments and show help when no option is given."""
    parser = argparse.ArgumentParser(
        prog="svlab",
        description="Offline research tools for card game development.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {version('svwb-ai-lab')}",
    )
    parser.parse_args(argv)
    parser.print_help()
    return 0
