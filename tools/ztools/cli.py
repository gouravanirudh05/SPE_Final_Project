"""ztools command line: `ztools exporter` (P9) and `ztools patcher` (P10/P11)."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ztools")
    parser.add_argument("--log-level", default=os.environ.get("LOG_LEVEL", "INFO"))
    sub = parser.add_subparsers(dest="cmd", required=True)

    exp = sub.add_parser("exporter", help="emit cve_detected/cve_resolved/admission_denied events")
    exp.add_argument("--once", action="store_true")
    exp.add_argument(
        "--interval", type=float, default=float(os.environ.get("EXPORTER_INTERVAL", 15))
    )
    exp.add_argument("--namespace", default="prod")
    exp.add_argument("--deployment", default="zt-app")
    exp.add_argument("--state", default=os.environ.get("STATE_DIR", "/state") + "/exporter.json")
    exp.add_argument("--embargo", default=os.environ.get("EMBARGO_FILE", "/simulation/embargo.txt"))
    exp.add_argument("--dry-run", action="store_true")

    args, rest = parser.parse_known_args(argv)
    logging.basicConfig(
        level=args.log_level.upper(),
        stream=sys.stdout,
        format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}',
    )
    if args.cmd == "exporter":
        from .events import Emitter
        from .exporter import State, run
        from .k8s import Kube

        run(
            Kube(os.environ.get("KUBECONFIG")),
            Emitter(dry_run=args.dry_run),
            State(Path(args.state)),
            namespace=args.namespace,
            deployment=args.deployment,
            embargo_file=args.embargo,
            interval=args.interval,
            once=args.once,
        )
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
