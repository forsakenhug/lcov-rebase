"""Rebase LCOV source paths against an explicit local project directory."""
import argparse
from pathlib import Path, PurePosixPath, PureWindowsPath
import sys


def checked_path(root, relative):
    candidate = root.joinpath(*relative.parts)
    if not candidate.resolve().is_relative_to(root):
        raise ValueError(f"path outside project: {relative}")
    return candidate


def relative_path(value):
    value = value.replace("\\", "/")
    path = PurePosixPath(value)
    if not value or path.is_absolute() or PureWindowsPath(value).drive or ".." in path.parts:
        raise ValueError(f"expected a project-relative path without '..': {value}")
    return path


def rebase(report, root, package, absolute=False):
    base = relative_path(package)
    if not checked_path(root, base).is_dir():
        raise ValueError(f"package not found under project: {base}")
    rows = []
    active = False
    records = 0
    for number, line in enumerate(report.splitlines(keepends=True), 1):
        if line.startswith(b"SF:"):
            if active:
                raise ValueError(f"line {number}: missing end_of_record")
            raw = line[3:].rstrip(b"\r\n")
            ending = line[3 + len(raw):]
            source = base / relative_path(raw.decode("utf-8"))
            candidate = checked_path(root, source)
            if not candidate.is_file():
                raise ValueError(f"line {number}: source not found: {source}")
            mapped = candidate.as_posix() if absolute else source.as_posix()
            line = b"SF:" + mapped.encode("utf-8") + ending
            active = True
        elif line.rstrip(b"\r\n") == b"end_of_record":
            if not active:
                raise ValueError(f"line {number}: record has no SF path")
            records += 1
            active = False
        rows.append(line)
    if active:
        raise ValueError("last record has no end_of_record")
    if not records:
        raise ValueError("no complete LCOV source records")
    return b"".join(rows), records


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="local checkout root")
    parser.add_argument("--package", required=True, help="producer working directory relative to root; use . for root")
    parser.add_argument("--absolute", action="store_true", help="emit absolute paths for consumers that need them")
    parser.add_argument("input", type=Path, help="original LCOV report")
    parser.add_argument("output", type=Path, help="new LCOV file; never overwritten")
    args = parser.parse_args(argv)
    try:
        root = args.root.resolve(strict=True)
        output, count = rebase(args.input.read_bytes(), root, args.package, args.absolute)
        with args.output.open("xb") as stream:
            stream.write(output)
    except (OSError, ValueError) as exc:
        print(f"lcov-rebase: {exc}", file=sys.stderr)
        return 1
    print(f"Rebased {count} source record(s) into {args.output}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
