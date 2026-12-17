.PHONY: help build test test-mirandopolis run filter-tom filter-cnae-tom

SHARE_TOKEN ?= YggdBLfdninEJX9
REMOTE_DIR ?= /2026-12
OUTPUT_DIR ?= /downloads
COUNT ?= 10
ATTEMPTS ?= 5
NO_RESUME ?= 0
UF ?= SP
TOM ?= 6703
CNAE ?=
NO_SECONDARY_CNAE ?= 0
TEST_PATH ?= src/__test__

help:
	@echo "Alvos disponíveis:"
	@echo "  make help               Exibe esta ajuda e os parâmetros configuráveis"
	@echo "  make build              Faz o build da imagem Docker do serviço downloader"
	@echo "  make test               Executa o pytest (TEST_PATH=src/__test__)"
	@echo "  make test-mirandopolis  Executa apenas os testes do filtro por município/TOM"
	@echo "  make run                Executa o downloader com todos os parâmetros configurados"
	@echo "  make filter-tom         Executa o filtro direto via --skip-download e --tom"
	@echo "  make filter-cnae-tom    Executa o filtro direto via --skip-download, --tom e --cnae"
	@echo ""
	@echo "Parâmetros padrão:"
	@echo "  SHARE_TOKEN=$(SHARE_TOKEN)  REMOTE_DIR=$(REMOTE_DIR)  OUTPUT_DIR=$(OUTPUT_DIR)"
	@echo "  COUNT=$(COUNT)  ATTEMPTS=$(ATTEMPTS)  NO_RESUME=$(NO_RESUME)  UF=$(UF)  TOM=$(TOM)"
	@echo "  CNAE=$(CNAE)  NO_SECONDARY_CNAE=$(NO_SECONDARY_CNAE)"

build:
	docker compose build downloader

test:
	docker compose run --rm \
		-w /app \
		-e PYTHONPATH=/app/src \
		-v "$(CURDIR)/src:/app/src" \
		--entrypoint pytest \
		downloader -v -o cache_dir=/tmp/pytest_cache $(TEST_PATH)

test-mirandopolis:
	$(MAKE) test TEST_PATH=src/__test__/test_mirandopolis_sp.py

run:
	docker compose run --rm -it downloader \
		--share-token "$(SHARE_TOKEN)" \
		--remote-dir "$(REMOTE_DIR)" \
		--output-dir "$(OUTPUT_DIR)" \
		--count "$(COUNT)" \
		--attempts "$(ATTEMPTS)" \
		--uf "$(UF)" \
		--tom "$(TOM)" \
		$(if $(strip $(CNAE)),--cnae "$(CNAE)",) \
		$(if $(filter 1 true yes,$(NO_SECONDARY_CNAE)),--no-secondary-cnae,) \
		$(if $(filter 1 true yes,$(NO_RESUME)),--no-resume,)

filter-tom:
	docker compose run --rm -it downloader \
		--share-token "$(SHARE_TOKEN)" \
		--remote-dir "$(REMOTE_DIR)" \
		--output-dir "$(OUTPUT_DIR)" \
		--count "$(COUNT)" \
		--uf "$(UF)" \
		--tom "$(TOM)" \
		--skip-download

filter-cnae-tom:
	@if [ -z "$(strip $(CNAE))" ]; then \
		echo "Erro: informe CNAE (ex.: make filter-cnae-tom CNAE=4711302 TOM=6703)"; \
		exit 1; \
	fi
	docker compose run --rm -it downloader \
		--share-token "$(SHARE_TOKEN)" \
		--remote-dir "$(REMOTE_DIR)" \
		--output-dir "$(OUTPUT_DIR)" \
		--count "$(COUNT)" \
		--uf "$(UF)" \
		--tom "$(TOM)" \
		--cnae "$(CNAE)" \
		$(if $(filter 1 true yes,$(NO_SECONDARY_CNAE)),--no-secondary-cnae,) \
		--skip-download

run-api:
	docker compose up -d downloader-api
	curl -X POST "http://localhost:8000/downloads/start?uf=SP&tom=6703&count=1&attempts=3" \
  -H "accept: application/json"

see-status-download-api:
	curl -X POST "http://localhost:8000/downloads/start?uf=SP&tom=6703&count=1&attempts=3" \
  -H "accept: application/json"

see-logs-status-download-api:
	curl -N "http://localhost:8000/downloads/logs/stream"