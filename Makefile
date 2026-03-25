# NeuroShell Makefile
.PHONY: help install dev-install test test-unit test-int lint fmt docker-up docker-down clean run-api run-worker

help:
	@echo "NeuroShell Dev Commands"
	@echo ""
	@echo "  make install       Install package (editable)"
	@echo "  make dev-install   Install with dev dependencies"
	@echo "  make test          Run all tests"
	@echo "  make test-unit     Run unit tests only"
	@echo "  make test-int      Run integration tests only"
	@echo "  make lint          Run ruff linter"
	@echo "  make fmt           Auto-format with ruff"
	@echo "  make docker-up     Start Docker services (postgres, redis)"
	@echo "  make docker-down   Stop Docker services"
	@echo "  make run-api       Start the FastAPI server"
	@echo "  make run-worker    Start the Celery worker"
	@echo "  make clean         Remove build artifacts"
	@echo ""

install:
	pip install -e .

dev-install:
	pip install -e ".[dev]"

test:
	pytest tests/ -v --cov=neuroshell --cov-report=term-missing

test-unit:
	pytest tests/unit/ -v

test-int:
	pytest tests/integration/ -v

test-e2e:
	pytest tests/e2e/ -v

lint:
	ruff check neuroshell apps tests

fmt:
	ruff format neuroshell apps tests
	ruff check --fix neuroshell apps tests

docker-up:
	docker-compose up -d postgres redis
	@echo "Waiting for services..."
	@sleep 3
	@echo "Services ready."

docker-down:
	docker-compose down

docker-all:
	docker-compose up -d

run-api:
	uvicorn apps.api.main:app --host 0.0.0.0 --port 8000 --reload

run-worker:
	celery -A neuroshell.workers.celery_app worker --loglevel=info

run-beat:
	celery -A neuroshell.workers.celery_app beat --loglevel=info

migrate:
	alembic upgrade head

migrate-make:
	alembic revision --autogenerate -m "$(MSG)"

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name "*.egg-info" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache  -exec rm -rf {} + 2>/dev/null || true
	rm -rf dist/ build/ .coverage coverage.xml htmlcov/
	@echo "Clean."

doctor:
	python -m apps.cli.main doctor

bootstrap:
	python scripts/bootstrap.py --quick

bootstrap-docker:
	python scripts/bootstrap.py --docker

check:
	python scripts/bootstrap.py --check

validate:
	python scripts/validate_platform.py

validate-full:
	python scripts/validate_platform.py --full

rotate-keys:
	python -m neuroshell.services.token_store.key_rotation --rotate
