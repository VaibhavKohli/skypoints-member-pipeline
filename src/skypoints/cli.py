"""Command line interface: `python -m skypoints`."""

import argparse
from collections.abc import Sequence
from importlib.metadata import version


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m skypoints", description="SkyPoints member pipeline."
    )
    parser.add_argument("--version", action="version", version=f"skypoints {version('skypoints')}")
    parser.parse_args(argv)
    parser.print_help()
    return 0
