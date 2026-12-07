# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
#
# Dựng toàn bộ OpenCity + DX-OS bằng một lệnh (Windows PowerShell, cần git và Docker Desktop).
# Build the complete OpenCity + DX-OS stack with one command.
#
#   irm https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.ps1 | iex
#
# Biến tùy chọn: $env:OPENCITY_HOME (mặc định .\opencity), $env:OPENCITY_REF (mặc định main).
$ErrorActionPreference = 'Stop'

$Org = 'https://github.com/HouHackathon-CHP'
$HomeDir = if ($env:OPENCITY_HOME) { $env:OPENCITY_HOME } else { Join-Path (Get-Location) 'opencity' }
$Ref = if ($env:OPENCITY_REF) { $env:OPENCITY_REF } else { 'main' }
$Repos = 'dxos-core', 'opencity-ai', 'opencity-backend', 'opencity-frontend'

foreach ($tool in 'git', 'docker') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "Thiếu $tool / $tool is required" }
}
docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Cần Docker Compose v2 / Docker Compose v2 is required' }

New-Item -ItemType Directory -Force -Path $HomeDir | Out-Null
Push-Location $HomeDir
try {
    $env:GIT_LFS_SKIP_SMUDGE = '1'
    foreach ($repo in $Repos) {
        if (Test-Path (Join-Path $repo '.git')) {
            Write-Host "==> Đã có $repo, giữ nguyên / $repo exists, leaving it unchanged"
        } else {
            Write-Host "==> Tải $repo ($Ref)"
            git clone -q --depth 1 --branch $Ref "$Org/$repo.git" $repo
        }
        if ($LASTEXITCODE -ne 0) { throw "git thất bại ở $repo" }
    }
    Write-Host '==> Dựng và khởi động toàn bộ hệ thống / Building and starting the stack'
    Push-Location 'opencity-backend'
    docker compose up --build -d
    if ($LASTEXITCODE -ne 0) { throw 'docker compose up thất bại' }
    Pop-Location
} finally {
    Pop-Location
}

Write-Host @"

OpenCity đang chạy / is running:
  Web:      http://localhost:3000
  API:      http://localhost:8000/api/opencity/docs
  Keycloak: http://localhost:8081
Dừng / stop:  cd "$HomeDir\opencity-backend"; docker compose down
"@
