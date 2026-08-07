SHELL := /bin/bash
PYTHON ?= python3

.PHONY: api-dev web-dev test test-api signoz-up signoz-check signoz-inspect signoz-snapshot signoz-verify signoz-guide signoz-export signoz-apply app-up app-down demo reliability-gate judge-demo-local judge-demo-live certification live-certification media-manifest finalize-live submission-doctor release-candidate release reset package

api-dev:
	cd apps/api && PYTHONPATH=src $(PYTHON) -m uvicorn tracedrill.main:app --reload --port 8001

web-dev:
	cd apps/web && npm run dev

test: test-api

test-api:
	cd apps/api && PYTHONPATH=src TRACEDRILL_OTEL_EXPORTER=none $(PYTHON) -m pytest -q

signoz-up:
	./scripts/bootstrap-signoz.sh

signoz-check:
	./scripts/verify-foundry.sh

signoz-inspect:
	$(PYTHON) scripts/signoz-assets.py inspect --output .tracedrill/signoz-capabilities.json

signoz-snapshot:
	$(PYTHON) scripts/signoz-assets.py snapshot

signoz-verify:
	$(PYTHON) scripts/signoz-assets.py verify --output artifacts/signoz-verification.json

signoz-guide:
	$(PYTHON) scripts/signoz-assets.py guide --output artifacts/signoz-asset-creation.md

signoz-export:
	$(PYTHON) scripts/signoz-assets.py export

signoz-apply:
	$(PYTHON) scripts/signoz-assets.py apply

app-up:
	docker compose -f docker-compose.app.yml up --build -d

app-down:
	docker compose -f docker-compose.app.yml down

demo:
	./scripts/run-drill.sh

reliability-gate:
	PYTHONPATH=apps/api/src TRACEDRILL_OTEL_EXPORTER=none $(PYTHON) -m tracedrill.cli --database .tracedrill/gate.db gate --fault tool_timeout --output artifacts/tracedrill-gate

judge-demo-local:
	./scripts/build-judge-demo.sh local

judge-demo-live:
	./scripts/build-judge-demo.sh live

certification:
	PYTHONPATH=apps/api/src TRACEDRILL_OTEL_EXPORTER=none $(PYTHON) -m tracedrill.cli --database .tracedrill/certification.db certify --output artifacts/certification

live-certification:
	PYTHONPATH=apps/api/src $(PYTHON) -m tracedrill.cli --otel --database .tracedrill/live-certification.db certify-signoz --output artifacts/live-signoz-certification

media-manifest:
	$(PYTHON) scripts/evidence-manifest.py --allow-missing

finalize-live:
	./scripts/finalize-live.sh

submission-doctor:
	$(PYTHON) scripts/submission-doctor.py

release-candidate:
	$(PYTHON) scripts/release-package.py --allow-incomplete

release:
	$(PYTHON) scripts/release-package.py

reset:
	./scripts/reset-demo.sh

package:
	cd .. && zip -r tracedrill-phase6.zip tracedrill-phase6 \
		-x 'tracedrill-phase6/.git/*' 'tracedrill-phase6/node_modules/*' 'tracedrill-phase6/**/node_modules/*' \
		'tracedrill-phase6/.venv/*' 'tracedrill-phase6/**/__pycache__/*' 'tracedrill-phase6/apps/web/dist/*' \
		'tracedrill-phase6/*.db' 'tracedrill-phase6/.tracedrill/*' 'tracedrill-phase6/**/*.tsbuildinfo' \
		'tracedrill-phase6/release/*'
