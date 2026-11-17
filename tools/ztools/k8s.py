"""Thin, read-only Kubernetes access (tools-reader identity)."""

from __future__ import annotations

from typing import Any

from kubernetes import client, config

VR_GROUP, VR_VERSION, VR_PLURAL = "aquasecurity.github.io", "v1alpha1", "vulnerabilityreports"


class Kube:
    def __init__(self, kubeconfig: str | None = None) -> None:
        config.load_kube_config(config_file=kubeconfig)
        self.custom = client.CustomObjectsApi()
        self.apps = client.AppsV1Api()
        self.core = client.CoreV1Api()

    def vulnerability_reports(self, namespace: str) -> list[dict[str, Any]]:
        res = self.custom.list_namespaced_custom_object(VR_GROUP, VR_VERSION, namespace, VR_PLURAL)
        return res.get("items", [])

    def active_replicasets(self, namespace: str, deployment: str) -> set[str]:
        rs_list = self.apps.list_namespaced_replica_set(namespace)
        active = set()
        for rs in rs_list.items:
            owners = rs.metadata.owner_references or []
            if (
                any(o.kind == "Deployment" and o.name == deployment for o in owners)
                and (rs.status.replicas or 0) > 0
            ):
                active.add(rs.metadata.name)
        return active

    def deployment_image(self, namespace: str, deployment: str) -> str:
        dep = self.apps.read_namespaced_deployment(deployment, namespace)
        return dep.spec.template.spec.containers[0].image

    def kyverno_violation_events(self) -> list[dict[str, Any]]:
        evs = self.core.list_namespaced_event(
            "default", field_selector="reason=PolicyViolation,involvedObject.kind=ClusterPolicy"
        )
        out = []
        for e in evs.items:
            ts = (
                e.event_time
                or e.last_timestamp
                or e.first_timestamp
                or e.metadata.creation_timestamp
            )
            out.append(
                {
                    "uid": e.metadata.uid,
                    "policy": e.involved_object.name,
                    "message": e.message or "",
                    "time": ts,
                    "source": (e.source.component if e.source else None) or e.reporting_component,
                }
            )
        return out
