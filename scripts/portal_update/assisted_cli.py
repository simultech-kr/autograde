"""Operator output for the maintenance tool. The reviewed engine remains isolated."""
import argparse
import errno
import json
import sys
from time import monotonic


class Usage(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unrecognized arguments to stderr.
        raise Usage


def _unique(items):
    result = {}
    for name, value in items:
        if name in result:
            raise ValueError
        result[name] = value
    return result


class Attempt:
    """Record a single action's outcome, never its arguments, paths or raw logs."""

    def __init__(self, describe):
        self.describe = describe
        self.started = monotonic()
        self.operation = None
        self.phase = "command"

    def error(self, reason="", *, stdout=b"", stderr=b""):
        return self.describe(self.operation, reason, phase=self.phase, stdout=stdout, stderr=stderr,
                             elapsed=monotonic() - self.started)

    def response(self, process, result_line):
        self.phase = "verification"
        # A failed or incomplete receipt cannot prove the previous program is active.
        if process.returncode not in (0, 1):
            return self.error()
        lines = (process.stderr if process.returncode else process.stdout).splitlines()
        try:
            if not lines:
                return self.error()
            recorded = json.loads(lines[-1], object_pairs_hook=_unique)
            reply = result_line(process)
            if reply != recorded:
                return self.error()
        except (TypeError, ValueError, IndexError, RecursionError):
            return self.error()
        if not reply["ok"]:
            self.phase = "engine"
            return self.error(reply["message"], stdout=process.stdout, stderr=process.stderr)
        return reply


def dispatch(parser, run, describe):
    attempt = Attempt(describe)
    exit_code = 1
    try:
        args = parser.parse_args()
        attempt.operation = args.action
        attempt.phase = "preflight"
        reply = run(args, attempt)
    except Usage:
        reply = attempt.error()
        exit_code = 2
    except KeyboardInterrupt:
        attempt.phase = "verification"
        reply = attempt.error()
        exit_code = 130
    except Exception as exc:
        # Never allow data from a child exception to become a support message.
        if type(exc) is ValueError:
            reason = str(exc)
        elif isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
            reason = "ENOSPC request"
        else:
            reason = ""
        reply = attempt.error(reason)
    print(json.dumps(reply, ensure_ascii=False), file=sys.stdout if reply["ok"] else sys.stderr)
    return 0 if reply["ok"] else exit_code
