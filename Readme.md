# Resumable File Downloader

A containerized Python CLI and FastAPI service for downloading Receita Federal (`Estabelecimentos`) datasets with byte-range resume support, municipality/CNAE filtering, background task execution, status polling, and real-time log/progress streaming over Server-Sent Events (SSE).

## Overview

The project is split into a synchronous download and filtering pipeline and a FastAPI service that exposes background dispatch, execution status, and real-time log streaming endpoints:

- **Background Pipeline Dispatch (`POST /downloads/start`)**: Validates CLI-compatible query parameters and runs the download and municipality/CNAE filter pipeline in a worker thread via `asyncio.to_thread` while preventing concurrent runs with an `asyncio.Lock`.
- **Execution Status (`GET /downloads/status`)**: Reports whether a background task is currently running along with the latest lifecycle state (`idle`, `running`, `completed`, or `failed`), message, and error details.
- **Real-Time Log & Progress Stream (`GET /downloads/logs/stream`)**: Streams buffered `logging` output and carriage-return (`\r`) progress updates (such as `tqdm` bars) over SSE (`text/event-stream`).
- **Persistent Bind Mounts**: Mounts `./downloads` and `./src` into containers so downloaded `.part`/`.zip` files persist across restarts and code changes remain accessible.

## Project Structure

```text
.
├── docker/
│   ├── Dockerfile.api/
│   │   └── DockerFile
│   └── Dockerfile.cli/
│       └── DockerFile
├── docker-compose.yml
├── downloads/
├── makefile
├── requirements.txt
└── src/
    ├── app/
    │   ├── download.py
    │   ├── logs.py
    │   ├── main.py
    │   ├── router.py
    │   └── status.py
    ├── cli.py
    ├── config.py
    ├── downloader.py
    ├── file_storage.py
    ├── http_session.py
    ├── mirandopolis_sp.py
    ├── progress_bar.py
    ├── receita_urls.py
    └── __test__/
        ├── test_app_main.py
        ├── test_downloader.py
        └── test_mirandopolis_sp.py
```

## Prerequisites

- Docker and Docker Compose
- `make` (optional, for targets defined in `makefile`)
- Python 3.12+ and dependencies from `requirements.txt` (if running tests or scripts locally outside Docker)

## Running with Docker Compose

Start the services using Docker Compose:

```bash
docker compose up --build
```

Inspect logs and status streams using the Makefile target or `curl`:

```bash
make see-logs-status-download-api
```

Or directly with `curl`:

```bash
curl -s http://localhost:8000/downloads/status
curl -N "http://localhost:8000/downloads/logs/stream?tail=50"
```

## API Endpoints

### `POST /downloads/start`

Dispatches the download and filtering pipeline in the background (returns `202 Accepted` when started, or `409 Conflict` if a task is already active).

Query parameters include:

- `share_token`: Public share token from the Receita Federal link (defaults to `DEFAULT_SHARE_TOKEN`).
- `remote_dir`: Remote directory inside the share, e.g. `/2026-12` (defaults to `DEFAULT_REMOTE_DIR`).
- `output_dir`: Local directory to save downloaded files (defaults to `DEFAULT_OUTPUT_DIR`).
- `count`: Number of `Estabelecimentos` files (`0..count-1`, default `10`).
- `attempts`: Max retry attempts per file (default `5`).
- `no_resume`: Disable byte-range resume when `true` (default `false`).
- `uf`: Two-letter state code for filtering (defaults to `DEFAULT_UF`, e.g. `SP`).
- `skip_download`: Skip downloads and filter existing local ZIP files when `true` (requires `tom`).
- `tom`: 4-digit Receita Federal TOM municipality code (e.g. `6703`).
- `cnae`: CNAE code (e.g. `4711302` or `4711-3/02`) to combine with the TOM filter (requires `tom`).
- `no_secondary_cnae`: Match only primary CNAE when `true` (default `false`).

### `GET /downloads/status`

Returns the current background pipeline status (`task_running`, `state`, `message`, and `error`).

### `GET /downloads/logs/stream`

Streams SSE log and progress lines (`tail` query parameter controls how many recent buffered lines to send initially, default `50`).

## Running Tests

Run the test suite under `src/__test__/` (for example with `pytest` from `src/`):

```bash
pytest
```
