"""Last-resort fallback (Handout B5): replay a captured VulnerabilityReport."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ReplayKube:
    def __init__(self, report_file: str) -> None:
        self.report = json.loads(Path(report_file).read_text())

    def vulnerability_reports(self, namespace: str) -> list[dict[str, Any]]:
        return [self.report]

    def active_replicasets(self, namespace: str, deployment: str) -> set[str]:
        return {self.report["metadata"]["labels"]["trivy-operator.resource.name"]}

    def deployment_image(self, namespace: str, deployment: str) -> str:
        return "replay@" + self.report["report"]["artifact"]["digest"]
