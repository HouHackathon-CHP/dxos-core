# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

.PHONY: help up down core-up core-down test smoke lint

help:            ## Liệt kê lệnh / List targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'

up:              ## Dựng toàn bộ OpenCity + DX-OS (clone repo anh em) / Full stack
	OPENCITY_HOME=$(abspath ..) sh scripts/bootstrap.sh

down:            ## Dừng toàn bộ hệ thống / Stop the full stack
	cd ../opencity-backend && docker compose down

core-up:         ## Chỉ chạy lõi DX-OS / Core only
	test -f .env || cp .env.example .env
	docker compose up --build -d

core-down:       ## Dừng lõi DX-OS / Stop the core
	docker compose down

test:            ## Chạy unit test của lõi / Core unit tests
	python -m pytest -q

smoke:           ## Kiểm thử khói API lõi / Core smoke test
	python scripts/smoke.py

lint:            ## Kiểm tra SPDX/REUSE và giấy phép phụ thuộc / License checks
	reuse lint
	python scripts/check_direct_licenses.py
