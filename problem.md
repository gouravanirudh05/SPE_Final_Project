DevSecOps
Zero-Trust Supply Chain Gate: Every commit produces an image that is scanned with Trivy, gets an SBOM via Syft, and is signed with Cosign (keyless). Kyverno or OPA Gatekeeper then refuses to admit any unsigned or vulnerable image into the cluster. The demo is to push a deliberately vulnerable or tampered image and watch the cluster reject it.
Self-Healing Vulnerability Patcher: When a new CVE is published against a deployed image (detected by continuous rescans with Trivy Operator), a bot automatically opens a PR bumping the base image or dependency. The PR is tested by the pipeline and, if it passes, rolled out via GitOps. The pipeline closes the loop from “vulnerability found” to “fixed in production” with no human action.

Kind of has LLM+DevSec also.
