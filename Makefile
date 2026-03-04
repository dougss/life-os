# =============================================================================
# Life OS — Makefile
# =============================================================================
# Uso: make <target>
# Execute sempre na raiz do projeto (onde o .env está).
# Variáveis de ambiente são carregadas do .env automaticamente.
# =============================================================================

SHELL        := /bin/bash
COMPOSE_FILE := docker/docker-compose.yml
COMPOSE      := docker compose -f $(COMPOSE_FILE) --env-file .env
COMPOSE_PROD := docker compose -f $(COMPOSE_FILE) -f docker/docker-compose.prod.yml --env-file .env
COMPOSE_SERVER := docker compose -f docker/docker-compose.server.yml --env-file .env

# Carrega .env para substituição em targets que constroem DATABASE_URI
-include .env

.DEFAULT_GOAL := help

.PHONY: help \
        up down restart logs logs-db ps \
        db-migrate db-shell db-reset \
        install-dev test test-unit test-int \
        run lint format \
        setup clean status health \
        prod-up prod-down prod-logs prod-restart \
        backup restore

# =============================================================================
# Help — gerado automaticamente a partir dos comentários ##
# =============================================================================

help: ## Exibe esta ajuda
	@awk 'BEGIN {FS = ":.*##"; printf "\n\033[1mLife OS — Comandos disponíveis\033[0m\n"} \
	      /^##@/              { printf "\n\033[1m%s\033[0m\n", substr($$0, 5) } \
	      /^[a-z_-]+:.*?##/  { printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2 }' \
	      $(MAKEFILE_LIST)
	@echo ""

##@ Infraestrutura

up: ## Sobe postgres e redis em background
	$(COMPOSE) up -d

down: ## Para e remove os containers (mantém volumes)
	$(COMPOSE) down

restart: down up ## Para e reinicia todos os containers

logs: ## Streama logs de todos os serviços (Ctrl+C para sair)
	$(COMPOSE) logs -f

logs-db: ## Streama logs do PostgreSQL
	$(COMPOSE) logs -f postgres

ps: ## Lista containers e status atual
	$(COMPOSE) ps

##@ Database

db-migrate: ## Executa migrations pendentes (idempotente)
	@set -a; [ -f .env ] && source .env; set +a; \
	DATABASE_URI="postgresql://$${POSTGRES_USER:-life_os}:$${POSTGRES_PASSWORD}@localhost:$${POSTGRES_PORT:-5432}/$${POSTGRES_DB:-life_os}" \
	bash docker/scripts/run-migrations.sh

db-shell: ## Abre shell psql interativo no container postgres
	@set -a; [ -f .env ] && source .env; set +a; \
	docker exec -it life-os-db psql \
	  -U "$${POSTGRES_USER:-life_os}" \
	  -d "$${POSTGRES_DB:-life_os}"

db-reset: ## ⚠️  Apaga e recria o banco + re-executa migrations (DESTRUTIVO)
	@echo ""; \
	echo -e "\033[1;31m⚠️  ATENÇÃO: Esta ação irá APAGAR TODOS OS DADOS do banco!\033[0m"; \
	echo ""; \
	read -r -p "Digite 'yes' para confirmar: " confirm; \
	if [ "$$confirm" != "yes" ]; then \
	  echo "Operação cancelada."; \
	  exit 0; \
	fi; \
	set -a; [ -f .env ] && source .env; set +a; \
	echo "Removendo banco '$${POSTGRES_DB:-life_os}'..."; \
	docker exec life-os-db psql \
	  -U "$${POSTGRES_USER:-life_os}" \
	  -d postgres \
	  -c "DROP DATABASE IF EXISTS \"$${POSTGRES_DB:-life_os}\""; \
	echo "Recriando banco..."; \
	docker exec life-os-db psql \
	  -U "$${POSTGRES_USER:-life_os}" \
	  -d postgres \
	  -c "CREATE DATABASE \"$${POSTGRES_DB:-life_os}\" OWNER \"$${POSTGRES_USER:-life_os}\""; \
	echo "Executando migrations..."; \
	DATABASE_URI="postgresql://$${POSTGRES_USER:-life_os}:$${POSTGRES_PASSWORD}@localhost:$${POSTGRES_PORT:-5432}/$${POSTGRES_DB:-life_os}" \
	bash docker/scripts/run-migrations.sh

##@ Python / Backend

install-dev: ## Instala dependências de desenvolvimento (cria/atualiza .venv)
	uv sync --extra dev

run: ## Sobe o backend FastAPI em modo desenvolvimento (reload automático)
	uv run uvicorn src.api.main:app --reload --port 8000

lint: ## Roda ruff (lint apenas, sem corrigir)
	uv run ruff check src/ tests/

format: ## Roda ruff format + ruff check --fix (auto-corrige)
	uv run ruff format src/ tests/
	uv run ruff check --fix src/ tests/

##@ Testes

test: ## Roda todos os testes unitários
	uv run pytest tests/unit/ -v

test-unit: ## Roda testes unitários
	uv run pytest tests/unit/ -v

test-int: ## Roda testes de integração (requer infra ativa)
	uv run pytest tests/integration/ -v --timeout=60

##@ Utilidades

health: ## Verifica estado de toda a infraestrutura (Docker, PG, Redis, seed)
	@bash docker/scripts/health-check.sh

setup: ## First-time: sobe infra e executa migrations
	$(MAKE) up
	@echo "Aguardando PostgreSQL inicializar..."
	@sleep 3
	$(MAKE) db-migrate

clean: ## ⚠️  Remove containers E volumes Docker (apaga dados persistidos)
	@echo ""; \
	echo -e "\033[1;31m⚠️  ATENÇÃO: Isso irá remover todos os volumes (dados persistidos serão perdidos)!\033[0m"; \
	echo ""; \
	read -r -p "Digite 'yes' para confirmar: " confirm; \
	if [ "$$confirm" != "yes" ]; then \
	  echo "Operação cancelada."; \
	  exit 0; \
	fi; \
	$(COMPOSE) down -v

status: ## Exibe status e health checks dos containers
	@echo ""; \
	echo -e "\033[1m=== Containers ===\033[0m"
	@$(COMPOSE) ps
	@echo ""; \
	echo -e "\033[1m=== Health Status ===\033[0m"; \
	docker inspect --format '{{slice .Name 1}}: {{if .State.Health}}{{.State.Health.Status}}{{else}}no healthcheck{{end}}' \
	  life-os-db life-os-redis 2>/dev/null \
	  || echo "(containers não encontrados — rode 'make up' primeiro)"
	@echo ""

##@ Produção

prod-up: ## Sobe TODOS os serviços (postgres + redis + backend + frontend + nginx)
	$(COMPOSE_PROD) up -d --build

prod-down: ## Para todos os serviços de produção
	$(COMPOSE_PROD) down

prod-logs: ## Logs de todos os serviços de produção
	$(COMPOSE_PROD) logs -f

prod-restart: prod-down prod-up ## Restart completo de produção

##@ Server (shared infra — Mac Mini)

server-up: ## Sobe Life OS usando postgres/redis compartilhados (porta 3080)
	$(COMPOSE_SERVER) up -d --build

server-down: ## Para Life OS (não afeta postgres/redis compartilhados)
	$(COMPOSE_SERVER) down

server-logs: ## Logs do Life OS no servidor
	$(COMPOSE_SERVER) logs -f

server-restart: server-down server-up ## Restart completo no servidor

##@ Backup

backup: ## Faz backup do PostgreSQL (backups/life_os_*.sql.gz)
	@bash docker/scripts/backup.sh

restore: ## Restaura backup (uso: make restore FILE=backups/life_os_xxx.sql.gz)
	@if [ -z "$(FILE)" ]; then echo "Uso: make restore FILE=backups/xxx.sql.gz"; exit 1; fi; \
	echo "Restaurando $(FILE)..."; \
	gunzip -c "$(FILE)" | docker exec -i life-os-db psql -U "$${POSTGRES_USER:-life_os}" -d "$${POSTGRES_DB:-life_os}"; \
	echo "✓ Restauração completa."
