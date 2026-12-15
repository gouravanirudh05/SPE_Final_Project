"""ztools command line: `ztools exporter`, `ztools patcher` and `ztools candidates`."""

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

    pat = sub.add_parser("patcher", help="self-healing patcher")
    pat.add_argument("mode", choices=["once", "watch", "simulate"])
    pat.add_argument("--report", help="simulate: replay a captured VulnerabilityReport JSON")
    pat.add_argument(
        "--interval", type=float, default=float(os.environ.get("PATCHER_INTERVAL", 30))
    )
    pat.add_argument(
        "--automerge",
        action="store_true",
        default=os.environ.get("PATCHER_AUTOMERGE", "false").lower() == "true",
    )
    pat.add_argument(
        "--dry-run",
        action="store_true",
        help="do everything except merge (automerge path stops before merge)",
    )
    pat.add_argument("--state", default=os.environ.get("STATE_DIR", "/state") + "/patcher.json")
    pat.add_argument(
        "--candidates", default=os.environ.get("CANDIDATES_FILE", "/simulation/candidates.yaml")
    )
    pat.add_argument("--embargo", default=os.environ.get("EMBARGO_FILE", "/simulation/embargo.txt"))

    cand = sub.add_parser("candidates", help="regenerate candidates.yaml from registries")
    cand.add_argument("--sources", default="simulation/candidate-sources.yaml")
    cand.add_argument("--output", default="simulation/candidates.yaml")
    cand.add_argument("--dockerfile", default="app/Dockerfile", help="keep its base in the list")
    cand.add_argument("--check", action="store_true", help="exit 1 if the file is out of date")
    cand.add_argument("--dry-run", action="store_true", help="print instead of writing")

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
    if args.cmd == "patcher":
        return run_patcher(args)
    if args.cmd == "candidates":
        return run_candidates(args)
    return 2


def run_candidates(args) -> int:
    from .candidates import CandidateError, Registry, generate, load_policy

    try:
        return generate(
            load_policy(args.sources),
            Path(args.output),
            Registry(),
            dockerfile=args.dockerfile,
            check=args.check,
            dry_run=args.dry_run,
        )
    except CandidateError as exc:
        logging.getLogger("ztools.candidates").error("%s; %s left untouched", exc, args.output)
        return 2


def run_patcher(args) -> int:
    import time

    from .events import Emitter
    from .patcher.core import Config, Patcher
    from .patcher.fix import load_candidates
    from .patcher.github import GitHub
    from .patcher.state import PatcherState
    from .vault import read_secret

    log = logging.getLogger("ztools.patcher")
    if args.mode == "simulate":
        from .patcher.replay import ReplayKube

        kube = ReplayKube(args.report)
    else:
        from .k8s import Kube

        kube = Kube(os.environ.get("KUBECONFIG"))
    token = read_secret("zt/github-patcher", "token")  # AppRole "patcher"; never logged
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], token)
    if args.dry_run:
        from .patcher.github import DryRunMerge

        gh = DryRunMerge(gh)
    cfg = Config(
        candidates=load_candidates(args.candidates),
        embargo_file=args.embargo,
        automerge=args.automerge or args.dry_run,
    )
    patcher = Patcher(kube, gh, Emitter(), PatcherState(Path(args.state)), cfg)
    while True:
        try:
            log.info("patcher step: %s", patcher.run_once())
        except Exception:  # keep the loop alive; failures are visible in logs and ELK
            log.exception("patcher step failed")
        if args.mode != "watch":
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    sys.exit(main())
