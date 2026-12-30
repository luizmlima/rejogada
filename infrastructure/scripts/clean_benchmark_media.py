"""Remove only large synthetic media/data from completed benchmark runs.

Default: preview. Run as the project user, with all test runs stopped.
The production storage root, report JSON/CSV and logs are never removed.
"""
import argparse
import json
import re
import shutil
from pathlib import Path

RUN = re.compile(r"run-\d{8}T\d{6}Z-[0-9a-f]{8}")


def candidates(root):
    if root.is_symlink() or not root.is_dir():
        return
    for report in sorted(root.rglob("summary.json")):
        run = report.parent
        if not RUN.fullmatch(run.name):
            continue
        if any(p.is_symlink() for p in (report, run, *run.parents)):
            continue
        if not (run / "metrics.csv").is_file():
            continue
        try:
            info = json.loads(report.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(info, dict) or info.get("synthetic") is not True:
            continue
        for name in ("data", "source.mp4", "secondary.mp4"):
            path = run / name
            if path.is_symlink():
                continue
            if (name == "data" and path.is_dir()) or (name != "data" and path.is_file()):
                yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="delete the listed synthetic data")
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[2]
    storage = project / "storage"
    if storage.is_symlink():
        parser.error("storage is a symlink; refusing cleanup")
    root = storage / "benchmarks"
    paths = list(candidates(root))
    for path in paths:
        print(("DELETE" if args.apply else "WOULD DELETE"), path.relative_to(project))
        if args.apply:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
    print(f"{len(paths)} synthetic data paths; reports retained.")


if __name__ == "__main__":
    main()
