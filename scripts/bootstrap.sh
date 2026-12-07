#!/usr/bin/env sh
# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
#
# Dựng toàn bộ OpenCity + DX-OS bằng một lệnh (Linux/macOS, cần git và Docker Compose >= 2.20).
# Build the complete OpenCity + DX-OS stack with one command.
#
#   curl -fsSL https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.sh | sh
#
# Biến tùy chọn / Optional variables:
#   OPENCITY_HOME  thư mục chứa các repo (mặc định ./opencity)
#   OPENCITY_REF   nhánh hoặc tag cần dựng (mặc định main), ví dụ 1.2.2
set -eu

ORG="https://github.com/HouHackathon-CHP"
HOME_DIR="${OPENCITY_HOME:-$PWD/opencity}"
REF="${OPENCITY_REF:-main}"
REPOS="dxos-core opencity-ai opencity-backend opencity-frontend"

for tool in git docker; do
  command -v "$tool" >/dev/null 2>&1 || { echo "Thiếu $tool / $tool is required" >&2; exit 1; }
done
docker compose version >/dev/null 2>&1 || { echo "Cần Docker Compose v2 / Docker Compose v2 is required" >&2; exit 1; }

mkdir -p "$HOME_DIR"
cd "$HOME_DIR"
for repo in $REPOS; do
  if [ -d "$repo/.git" ]; then
    echo "==> Đã có $repo, giữ nguyên / $repo exists, leaving it unchanged"
  else
    echo "==> Tải $repo ($REF)"
    GIT_LFS_SKIP_SMUDGE=1 git clone -q --depth 1 --branch "$REF" "$ORG/$repo.git" "$repo"
  fi
done

echo "==> Dựng và khởi động toàn bộ hệ thống / Building and starting the stack"
cd opencity-backend
docker compose up --build -d

cat <<MSG

OpenCity đang chạy / is running:
  Web:      http://localhost:3000
  API:      http://localhost:8000/api/opencity/docs
  Keycloak: http://localhost:8081
Dừng / stop:  (cd "$HOME_DIR/opencity-backend" && docker compose down)
MSG
