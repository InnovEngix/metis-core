"""Machine-readable local command-line interface."""

import argparse
import json
import sys
from pathlib import Path

from .db import init
from .interface import OPERATIONS, Rejection, dumps, failure, schemas, success
from .store import run_call


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejection("invalid_input", message)


def parser():
    root = Parser(prog="metis-core")
    sub = root.add_subparsers(dest="verb", required=True)
    sub.add_parser("init", help="Initialize or check the dedicated database")
    schema = sub.add_parser("schema", help="Print one operation argument schema")
    schema.add_argument("operation", choices=OPERATIONS)
    sub.add_parser("mcp", help="Serve MCP only over stdin/stdout")
    call = sub.add_parser("call", help="Call a local operation")
    call.add_argument("operation", choices=OPERATIONS)
    group = call.add_mutually_exclusive_group()
    group.add_argument("--json", help="JSON argument object")
    group.add_argument("--input", help="UTF-8 JSON file, or - for stdin")
    return root


def without_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("non-finite JSON value")


def input_payload(args):
    try:
        if args.input is not None:
            raw = (sys.stdin.buffer.read().decode("utf-8") if args.input == "-"
                   else Path(args.input).read_text(encoding="utf-8"))
        elif args.json is not None:
            raw = args.json
        else:
            raw = "{}"
        return json.loads(raw, object_pairs_hook=without_duplicate_keys,
                          parse_constant=invalid_constant)
    except (OSError, ValueError, RecursionError):
        raise Rejection("invalid_input", "Arguments must be readable, valid UTF-8 JSON.") from None


def main(argv=None):
    try:
        args = parser().parse_args(argv)
    except Rejection as error:
        print(dumps(failure(error)), file=sys.stderr)
        return 2

    if args.verb == "schema":
        match = next(row for row in schemas() if row["name"] == args.operation)
        print(dumps({**match["inputSchema"], "title": f"{args.operation} arguments"}))
        return 0

    if args.verb == "call":
        try:
            payload = input_payload(args)
        except Rejection as error:
            print(dumps(failure(error)))
            return 2

    if args.verb == "mcp":
        from .mcp_stdio import main as mcp_main
        return mcp_main()

    try:
        if args.verb == "init":
            result = init()
        else:
            result = run_call(args.operation, payload)
    except Rejection as error:
        print(dumps(failure(error)))
        return 1

    print(dumps(success(result)))
    return 0
