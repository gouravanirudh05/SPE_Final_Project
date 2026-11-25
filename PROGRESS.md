# PROGRESS

| Phase | Name | Status | Date | Commit | Notes | Fallback used |
|---|---|---|---|---|---|---|
| P0 | Scaffolding and guard rails | done | 2026-11-16 | phase-0-done | doctor + lint pass; tools installed rootless | none |
| P1 | Demo app, tests, container | done | 2026-11-16 | phase-1-done | 7 tests; non-root uid 10001; JSON logs | none |
| P2 | Ansible bootstrap + k3s | done | 2026-11-17 | phase-2-done | k3s v1.35.10 Ready, metrics ok, rerun changed=0, scoped RBAC verified | none (docker role incident fixed, see decisions) |
| P3 | Manual deploy, HPA, zero downtime | done | 2026-11-17 | phase-3-done | :30080 renders; banner v2 visible after redeploy; 560/560 HTTP 200 during rollout; HPA 2→6 | none |
| P4 | ELK + log shipping | done | 2026-11-17 | phase-4-done | ES green; app logs parsed into spe-app-* with k8s metadata; HTTP events into spe-pipeline-*; data view spe-* | none |
| P5 | Vault | done | 2026-11-17 | phase-5-done | KV v2 + AppRoles; jenkins/patcher least-privilege verified both ways; no secrets in git; re-seed after wipe keeps cosign.pub | encrypted cosign key seed kept in .secrets (see decisions) |
| P6 | Jenkins baseline pipeline (MVP) | done | 2026-11-17 | phase-6-done, mvp | webhook-triggered build #3: test→build→push→deploy-by-digest→smoke; banner v3 visible; events in Kibana; failing test (#4) stops before build | none |
| P7 | Trivy, Syft, Cosign | done | 2026-11-17 | phase-7-done | build #7: scan CRIT=0 → SBOM 111 pkgs → push → sign + 2 attestations → pre-flight verify → deploy; host cosign verify ok; CRITICAL base (#9) blocked, nothing pushed | none |
| P8 | Kyverno admission gate | done | 2026-11-17 | phase-8-done | Audit clean → Enforce; attacks A–E all DENIED with named rule, cluster unchanged; legit deploy admitted (build #12); deployer cannot touch policies; kyverno test 9/9 | none |
| P9 | Trivy Operator, simulated CVE, exporter | done | 2026-11-17 | phase-9-done | OLD 3.12.15-bookworm / NEW 3.12.16-bookworm; baseline HIGH=0 → simulate → HIGH=4 w/ fixedVersion in ~30s; cve_detected + admission_denied in spe-security; reset/simulate x2 + embargo fallback verified | variant widened to bookworm; operator pinned 0.31.2 (upstream #3022) |
| P10 | Patcher opens PR | done | 2026-11-17 | phase-10-done | PR opened 86s after simulate (PR #3); diff = Dockerfile line 1 + changelog append; Jenkins autofix build strict scan PASS, status on PR; re-runs → pr-open (no 2nd PR); 27 unit tests | none |
| P11 | Closed loop auto-merge | done* | 2026-11-25 | phase-11-done | *P11.1 branch protection NOT met (option C). Live runs: 1 pass, 2 failed (network reset exposed bug, fixed), 3+4 consecutive pass: MTTR 258/243/237 s, 0 non-200; failing CI never merged | green-CI enforced by patcher code |
| P12 | Kibana dashboards | doing | 2026-11-25 | | dashboard as code imports and renders with real data in all panels; not yet tested on a fresh stack; posture panel changed to bars, not re-imported | |
| P13 | Demo, evidence, report | blocked | 2026-11-25 | | scripts and docs written; 0 of 3 valid rehearsals (Docker stopped, host OOM); backup video and clean-machine test are for a human | |
