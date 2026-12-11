# Observability with the ELK stack

Everything the system does, from a request to the app to a bot merging a security fix, ends up in
Elasticsearch, and one Kibana dashboard ("zt-gate-heal Overview") tells the story. Versions:
Elasticsearch, Logstash, Kibana and Filebeat 8.19.23 (`VERSIONS.md`).

## Data flow

```
k3s pods (prod, kyverno, trivy-system) --Filebeat DaemonSet--> Logstash :5044 (beats)
Jenkins, exporter, patcher, demo scripts --HTTP JSON events--> Logstash :8085 (http)
Vault audit device --file on shared volume--> Logstash (file input, read-only)
jenkins / exporter / patcher containers --Docker GELF driver--> Logstash :12201/udp
                                   Logstash --> Elasticsearch spe-<dataset>-YYYY.MM.dd --> Kibana
```

Logstash routes every event by `event.dataset` (`compose/logstash/pipeline/`). Kibana's data view
`spe-*` covers all indices.

| Dataset (index) | Source | What it answers |
|---|---|---|
| `app` (`spe-app-*`) | Filebeat, app JSON logs | Traffic, status codes, latency, which pod served a request |
| `pipeline` (`spe-pipeline-*`) | Jenkinsfile → `scripts/ci/emit-event.sh` | Which build ran, each stage's outcome and duration, what was deployed |
| `security` (`spe-security-*`) | exporter, demo scripts, Vault audit, Filebeat (kyverno/trivy logs) | CVEs detected/resolved, vulnerability posture, admission denials, secret access |
| `remediation` (`spe-remediation-*`) | patcher | The self-healing timeline and MTTR |
| `ops` (`spe-ops-*`) | Docker GELF | The CI and bot processes' own logs: decisions, warnings, tracebacks |

## Event types (field `event.type`)

| Type | Dataset | Emitted by | Key fields |
|---|---|---|---|
| request log | app | zt-app via Filebeat | `path`, `status`, `latency_ms`, `request_id`, `version`, `kubernetes.pod.name` |
| `stage_start`, `stage_end` | pipeline | Jenkins | `stage.name`, `event.duration_ms`, `event.outcome`, `git.sha`, `git.branch` |
| `build_result`, `rollout_complete` | pipeline | Jenkins | `event.outcome`, `image.digest` |
| `scan_result`, `image_signed` | pipeline/security | Jenkins | `scan.critical`, `scan.high`, `image.digest` |
| `admission_denied` | security | exporter (Kubernetes events), demo scripts | `kyverno.policy`, `kyverno.rule`, `kyverno.reason`, `image.ref`, `source` |
| `cve_detected`, `cve_resolved` | security | exporter | `cve.id`, `cve.severity`, `cve.package`, `cve.fixed`, `image.digest`, `remediation.mttr_seconds` |
| `vuln_posture` | security | exporter, every 30 s | `scan.high`, `scan.critical`, `image.digest` |
| `secret_access` | security | Vault audit log | `vault.role`, `vault.path`, `vault.operation`, `event.outcome`, `vault.error` |
| `cve_detected` … `cve_resolved` | remediation | patcher | `remediation.id`, `remediation.pr_number`, `remediation.mttr_seconds` |
| `log` | ops | Docker GELF | `service.name`, `ops.level`, `ops.logger`, `message`, tag `traceback` |

## Dashboard "zt-gate-heal Overview"

Defined as code in `elk/kibana/generate.py` → `elk/kibana/dashboards.ndjson`, imported by
`elk/kibana/import.sh` (run by `make up`).

| Panel | Shows |
|---|---|
| App: requests by status / p95 latency / top paths | Service health, zero-downtime rollouts |
| Pipeline: builds by outcome / stage duration / latest builds | CI health and what is deployed |
| Gate: admission denials by rule / recent denials | The supply-chain gate refusing attacks |
| Vulnerabilities: open HIGH by image digest | Rises on CVE publication, drops after the patch |
| Latest MTTR / Remediation timeline | `cve_detected → pr_opened → ci_passed → pr_merged → rollout_complete → cve_resolved` |
| Vault: secret access by role | Who read which secret; the patcher being **denied** the signing key |
| Ops: warnings and errors / patcher decisions | Why the bot did (or did not) act |

Saved search "Security timeline" lists security and remediation events in order.

## Useful queries (Kibana Discover, KQL)

```
event.type:admission_denied and source:kyverno-event          # real denials from the cluster
event.type:secret_access and event.outcome:failure            # least-privilege refusals
event.dataset:remediation and remediation.pr_number:14        # one remediation, end to end
event.type:stage_end and event.outcome:failure                # failing pipeline stages
event.dataset:ops and tags:traceback                          # crashes in the CI/bot containers
event.dataset:app and status >= 500                           # server errors
```

## Design decisions

- **No secrets in ELK.** The HTTP input drops request headers. Vault audit events keep only path,
  role, operation and outcome; bodies are dropped even though Vault HMAC-hashes them. Verified by
  exact-string search for every token and key (`docs/evidence/p12/vault-audit-elk.txt`).
- **Idempotent audit ingestion.** The Vault audit file is re-read on every Logstash restart and
  indexed with `document_id` = Vault request id: nothing is lost or double-counted.
- **Gauge plus change events.** `cve_detected`/`cve_resolved` say *when*; `vuln_posture` makes the
  rise-and-drop line drawable.
- **Retention.** ILM policy `spe-retention` deletes new `spe-*` indices after 30 days.
- **Lab trade-offs.** Elasticsearch security is off and ES/Kibana listen on 127.0.0.1 only; the
  Logstash beats/HTTP ports are open on all interfaces because pods reach them via `HOST_IP`.
  Kibana alerting needs Elasticsearch security (API keys), so alerts are future work.
