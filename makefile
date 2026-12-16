.PHONY: test test-mirandopolis build

TEST_PATH ?= src/__test__

test:
	docker compose run --rm \
		-w /app \
		-e PYTHONPATH=/app/src \
		-v "$(CURDIR)/src:/app/src" \
		--entrypoint pytest \
		downloader -v -o cache_dir=/tmp/pytest_cache $(TEST_PATH)

test-mirandopolis:
	$(MAKE) test TEST_PATH=src/__test__/test_mirandopolis_sp.py

build:
	docker compose build downloader
