# zt-gate-heal — entry points. See README.md.
SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

ROOT      := $(CURDIR)
TOOLS_BIN := $(ROOT)/.tools/bin
VENV      := $(ROOT)/.venv-tools
export PATH := $(TOOLS_BIN):$(VENV)/bin:$(PATH)
export ANSIBLE_CONFIG := $(ROOT)/ansible/ansible.cfg
export KUBECONFIG ?= $(HOME)/.kube/zt-admin.yaml
# Project-local Docker client config (git-ignored). Avoids the host's interactive
# credential helper and keeps the Docker Hub token scoped to this project.
export DOCKER_CONFIG := $(ROOT)/.secrets/docker
# Host docker group id, granted to the Jenkins container for the mounted socket.
export DOCKER_GID := $(shell getent group docker | cut -d: -f3)
export HOST_UID := $(shell id -u)
export HOST_GID := $(shell id -g)
$(shell mkdir -p $(ROOT)/.secrets/docker && test -f $(ROOT)/.secrets/docker/config.json || echo '{}' > $(ROOT)/.secrets/docker/config.json)

# Load .env (if present) so Ansible lookups see HOST_IP, DOCKERHUB_USER, tokens, ...
ANSIBLE_PLAYBOOK := set -a; [ -f $(ROOT)/.env ] && . $(ROOT)/.env; set +a; cd ansible && ansible-playbook
COMPOSE := docker compose --env-file $(ROOT)/.env -f $(ROOT)/compose/docker-compose.yml

.PHONY: help doctor tools bootstrap up down policies deploy demo reset test lint secrets-scan

help: ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-14s %s\n", $$1, $$2}'

doctor: ## Check required host tools and Docker
	@scripts/doctor.sh

tools: ## Install pinned CLIs (.tools/bin) and Python tools (.venv-tools); no root
	@scripts/install-tools.sh

bootstrap: ## Provision host + k3s + platform via Ansible (needs sudo)
	$(ANSIBLE_PLAYBOOK) playbooks/site.yml $(ARGS)

up: ## Start ELK + Vault, re-seed Vault, then Jenkins + ngrok tunnel
	$(ANSIBLE_PLAYBOOK) playbooks/site.yml -t compose_stack,vault_bootstrap,jenkins $(ARGS)

down: ## Stop compose stack (volumes kept)
	$(COMPOSE) down

policies: ## Apply Kyverno policies with the admin kubeconfig (never from Jenkins)
	$(ANSIBLE_PLAYBOOK) playbooks/policies.yml $(ARGS)

deploy: ## Deploy app by digest: make deploy IMAGE_REF=docker.io/<user>/zt-app@sha256:...
	@test -n "$(IMAGE_REF)" || { echo "IMAGE_REF is required"; exit 1; }
	$(ANSIBLE_PLAYBOOK) playbooks/deploy.yml -e image_ref=$(IMAGE_REF) $(ARGS)

demo: ## Run the scripted demo
	demo/run-all.sh

reset: ## Return the system to the demo baseline
	demo/00-reset.sh

test: ## Unit tests: app, tools, Kyverno policy tests
	cd app && python -m pytest -q
	@if [ -d tools/ztools ] && ls tools/tests/test_*.py >/dev/null 2>&1; then cd tools && python -m pytest -q; fi
	@if ls k8s/tests/*/kyverno-test.yaml >/dev/null 2>&1; then kyverno test k8s/tests/; fi

candidates: ## Regenerate simulation/candidates.yaml from registries (needs network)
	$(VENV)/bin/ztools candidates $(ARGS)

lint: ## ruff, yamllint, shellcheck, ansible-lint, gitleaks
	ruff check app tools
	ruff format --check app tools
	yamllint -s .
	@files=$$(git ls-files -co --exclude-standard '*.sh'); if [ -n "$$files" ]; then shellcheck -x -P SCRIPTDIR $$files; fi
	cd ansible && ansible-lint --offline
	$(MAKE) --no-print-directory secrets-scan

secrets-scan: ## Scan git history + every committable file (tracked or untracked, not ignored)
	gitleaks git --no-banner --redact .
	@tmp=$$(mktemp -d); trap 'rm -rf "$$tmp"' EXIT; \
	  git ls-files -co --exclude-standard -z | xargs -0 -r cp --parents -t "$$tmp" 2>/dev/null || true; \
	  cp .gitleaks.toml "$$tmp/"; \
	  gitleaks dir --no-banner --redact -c "$$tmp/.gitleaks.toml" "$$tmp"

