# role: trivy_operator
Installs Trivy Operator (pinned chart) in `trivy-system`, scanning only `prod`, HIGH/CRITICAL,
ignore-unfixed, short report TTL. Injects the T0 snapshot `simulation/baseline-ignore.txt` as
`trivy.ignoreFile` so the OLD base appears clean until `simulation/simulate-cve.sh` empties it.
Tags: `trivy_operator`.
