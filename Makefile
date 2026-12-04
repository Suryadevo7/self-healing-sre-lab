# self-healing-sre-lab — every workflow is a make target.
SHELL := /usr/bin/env bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

export PATH := $(CURDIR)/.bin:$(PATH)
CLUSTER    ?= sre-lab
PYTHON     ?= python3
EXPERIMENT ?= all
N_MINUTES  ?= 10

.PHONY: help tools setup lab gameday report test lint down rules images

help: ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

tools: ## Install pinned CLIs (k3d, kubectl, helm, promtool, sloth, kubeconform) into .bin/
	@scripts/tools.sh

setup: tools ## Create the k3d cluster and install platform charts (Prometheus stack, Chaos Mesh, Blackbox)
	@scripts/setup.sh $(CLUSTER)

images: ## Build app images and import them into k3d
	@scripts/images.sh $(CLUSTER)

lab: images rules ## Deploy shop, SRE services, SLO rules, dashboards, synthetic checks
	@scripts/lab.sh

gameday: ## Run chaos experiments one by one (EXPERIMENT=all|<name>, N_MINUTES=10)
	$(PYTHON) -m gameday.run --experiment $(EXPERIMENT) --max-minutes $(N_MINUTES)

report: ## Render postmortem drafts from incident DB + RESULTS.md from gameday results
	@scripts/report.sh

rules: ## Regenerate Sloth SLO rules and the PrometheusRule bundle
	@scripts/rules.sh

test: ## Unit tests, promtool rule tests, generated-artifact freshness
	$(PYTHON) -m pytest -q
	promtool test rules slo/tests/*.yaml
	@scripts/rules.sh --check

lint: ## ruff, yamllint, shellcheck, promtool check, kubeconform, gitleaks
	ruff check . && ruff format --check .
	yamllint -s .
	shellcheck scripts/*.sh
	promtool check rules slo/generated/*.yaml slo/rules/*.yaml
	kubectl kustomize deploy | kubeconform -strict -summary -ignore-missing-schemas -
	@if command -v gitleaks >/dev/null; then gitleaks detect --no-banner --redact -c .gitleaks.toml; fi

down: ## Delete the k3d cluster
	k3d cluster delete $(CLUSTER)
