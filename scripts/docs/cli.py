# SPDX-License-Identifier: Apache-2.0
"""``python -m scripts.docs``: build the docs site, check it, or build and serve it."""

import argparse
import functools
import sys
from collections.abc import Sequence
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .site import ROOT, Options, OutError, Sources, build, check

#: Where the site is built unless ``--out`` says.
SITE = ROOT / "site"
#: The port ``--serve`` takes without one.
PORT = 8001


def _say(text: str) -> None:
    _ = sys.stdout.write(f"{text}\n")


def _complain(text: str) -> None:
    _ = sys.stderr.write(f"{text}\n")


def _problems(problems: list[str]) -> int:
    _complain("The docs have problems:")
    for problem in problems:
        _complain(f"  {problem}")
    return 1


def make_server(out: Path, port: int) -> ThreadingHTTPServer:
    """A server for ``out`` on this machine only, at ``port`` (0: any free one)."""
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(out))
    return ThreadingHTTPServer(("127.0.0.1", port), handler)


def serve(out: Path, port: int) -> None:
    """Serve ``out`` until Ctrl-C."""
    server = make_server(out, port)
    _say(f"Serving {out} at http://127.0.0.1:{server.server_address[1]}/ (Ctrl-C stops)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _say("Stopped.")
    finally:
        server.server_close()


class _Args(argparse.Namespace):
    """The command's arguments, as `_parser` reads them."""

    out: Path = SITE
    check: bool = False
    guide_only: bool = False
    serve: int | None = None


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.docs",
        description="Build the docs site: the guide, the API reference and the flow schema.",
    )
    _ = parser.add_argument(
        "--out", type=Path, default=SITE, help="where to build (default: site/)"
    )
    _ = parser.add_argument(
        "--check", action="store_true", help="build and keep nothing; exit 1 on any problem"
    )
    _ = parser.add_argument(
        "--guide-only", action="store_true", help="leave the API reference out (quicker)"
    )
    _ = parser.add_argument(
        "--serve",
        nargs="?",
        const=PORT,
        type=int,
        metavar="PORT",
        help=f"serve the site once built (default port {PORT})",
    )
    return parser


def main(
    argv: Sequence[str] | None = None,
    sources: Sources | None = None,
    options: Options | None = None,
) -> int:
    """The command; its exit code. ``sources`` and ``options`` default to the checkout's."""
    args = _parser().parse_args(argv, namespace=_Args())
    given = sources if sources is not None else Sources.checkout()
    how = options if options is not None else Options()
    how = Options(api=how.api and not args.guide_only, run=how.run)
    if args.check:
        problems = check(given, how)
        if problems != []:
            return _problems(problems)
        _say("The docs build with no problems.")
        return 0
    out = args.out
    try:
        problems = build(given, out, how)
    except OutError as refused:
        _complain(str(refused))
        return 1
    if problems != []:
        return _problems(problems)
    _say(f"Built {out}")
    if args.serve is not None:
        serve(out, args.serve)
    return 0


__all__ = ["main", "make_server", "serve"]
