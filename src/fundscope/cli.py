"""The single command line for the whole pipeline.

fundscope info      show where everything lives and what is installed
fundscope ingest    download raw data, derive scheme metadata  (P2, P3)
fundscope build     run dbt: seeds, staging, dims + facts, data tests  (P4)
fundscope export    write the files the website reads          (P10)
fundscope all       ingest, build and export in order          (used nightly, P11)
"""

from __future__ import annotations

import argparse
import importlib.metadata
import logging
import platform
from collections.abc import Callable, Sequence

from fundscope import __version__
from fundscope.config import Settings, get_settings
from fundscope.export import run as run_export
from fundscope.ingest import STEPS as INGEST_STEPS
from fundscope.ingest import run as run_ingest
from fundscope.transform import BuildError
from fundscope.transform import run as run_build

log = logging.getLogger("fundscope")

STAGES: dict[str, Callable[[Settings], None]] = {
    "ingest": run_ingest,
    "build": run_build,
    "export": run_export,
}


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not installed"


def cmd_info(settings: Settings) -> None:
    def where(path) -> str:
        return f"{path}  ({'exists' if path.exists() else 'not created yet'})"

    print(f"FundScope {__version__}")
    print(f"  Python      {platform.python_version()}")
    for pkg in ("duckdb", "pandas", "pyarrow", "dbt-core", "dbt-duckdb"):
        print(f"  {pkg:<11} {_package_version(pkg)}")
    print("Paths")
    print(f"  project     {settings.project_root}")
    print(f"  data        {where(settings.data_dir)}")
    print(f"  interim     {where(settings.interim_dir)}")
    print(f"  warehouse   {where(settings.warehouse_path)}")
    print(f"  dbt project {where(settings.transform_dir)}")
    print(f"  site export {where(settings.export_dir)}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fundscope",
        description="FundScope pipeline: a self-updating report card for Indian mutual funds.",
        epilog="Analysis, not investment advice.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="show debug messages")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)
    sub.add_parser("info", help="show paths and installed package versions")
    ingest = sub.add_parser("ingest", help="download raw data and build scheme metadata")
    ingest.add_argument("--force", action="store_true", help="re-download even if up to date")
    ingest.add_argument(
        "--keep-db", action="store_true", help="keep the decompressed SQLite file (~1.2 GB)"
    )
    ingest.add_argument("--only", choices=INGEST_STEPS, help="run one step: nav, amfi, ter or meta")
    build = sub.add_parser("build", help="build the DuckDB warehouse with dbt (runs all tests)")
    build.add_argument(
        "--select", metavar="NODES", help="build only these dbt nodes, e.g. 'dim_scheme+'"
    )
    build.add_argument("--docs", action="store_true", help="also generate dbt docs (lineage graph)")
    sub.add_parser("export", help="write the data files the website reads")
    sub.add_parser("all", help="run ingest, build and export in order")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%H:%M:%S",
    )
    settings = get_settings()

    if args.command == "info":
        cmd_info(settings)
        return 0

    settings.ensure_dirs()
    stages = list(STAGES) if args.command == "all" else [args.command]
    try:
        _run_stages(args, settings, stages)
    except BuildError as exc:
        log.error("%s", exc)
        return 1
    return 0


def _run_stages(args: argparse.Namespace, settings: Settings, stages: list[str]) -> None:
    for name in stages:
        log.info("== %s ==", name)
        if name == "ingest" and args.command == "ingest":
            run_ingest(settings, force=args.force, keep_db=args.keep_db, only=args.only)
        elif name == "build" and args.command == "build":
            run_build(settings, select=args.select, docs=args.docs)
        else:
            STAGES[name](settings)


if __name__ == "__main__":
    raise SystemExit(main())
