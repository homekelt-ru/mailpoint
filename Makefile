# MailPoint — управление стеком
SHELL := /bin/bash
COMPOSE := docker compose
ENV_FILE := .env

.PHONY: help init build up down restart logs ps backup restore test \
        cert-renew admin-create dkim-gen clean

help: ## Список команд
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

init: ## Сгенерировать .env с секретами
	@bash scripts/gen-env.sh
	@bash scripts/init-storage.sh

build: ## Собрать образы
	$(COMPOSE) build

up: ## Запустить стек
	$(COMPOSE) up -d --build
	@echo "• Статус:"; $(COMPOSE) ps

down: ## Остановить стек
	$(COMPOSE) down

restart: ## Перезапустить стек
	$(COMPOSE) restart

logs: ## Логи (SERVICE=postfix)
	$(COMPOSE) logs -f --tail=100 $(SERVICE)

ps: ## Статус контейнеров
	$(COMPOSE) ps

backup: ## Зашифрованный снимок Restic
	@bash scripts/backup.sh

restore: ## Восстановить снимок (RESTORE=идентификатор)
	@bash scripts/restore.sh --apply "$(RESTORE)"

.PHONY: backup-list restore-check
backup-list: ## Список снимков
	@bash scripts/backup.sh list

restore-check: ## Проверить последний снимок в изоляции
	@bash scripts/restore.sh --check latest

test: ## Smoke-тесты стека
	@bash tests/smoke.sh

security-check: ## Проверки безопасности
	@bash tests/security-check.sh

cert-renew: ## Выпустить/продлить сертификат (разово)
	$(COMPOSE) exec acme /usr/local/bin/acme-entrypoint.sh renew

admin-create: ## Создать админа панели: make admin-create EMAIL=me@x PASSWORD=...
	$(COMPOSE) exec admin python -m app.cli create-admin --email "$(EMAIL)" --password "$(PASSWORD)"

dkim-gen: ## Сгенерировать DKIM-ключ: make dkim-gen DOMAIN=example.com
	$(COMPOSE) exec admin python -m app.cli dkim-generate --domain "$(DOMAIN)"

clean: ## Остановить и удалить ТОЛЬКО контейнеры (данные остаются)
	$(COMPOSE) down --remove-orphans
