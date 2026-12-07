<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->

# Kiến trúc OpenCity & DX-OS

*English summary: DX-OS Core is the deliberately small, domain-free Layer 1. Domain logic, AI and clients live in separate repositories that plug into the core through the gateway. One command builds the whole stack: see [Dựng toàn bộ hệ thống](#dung-toan-bo).*

## Ba tầng, bảy repository

| Tầng | Repository | Vai trò | Ngôn ngữ chính |
| --- | --- | --- | --- |
| 1. Lõi | [`dxos-core`](https://github.com/HouHackathon-CHP/dxos-core) | Định danh, API Gateway, dữ liệu, tệp, workflow. Không chứa nghiệp vụ. | Python, Keycloak |
| 2. Nghiệp vụ | [`opencity-backend`](https://github.com/HouHackathon-CHP/opencity-backend) | API đô thị: phản ánh, xe buýt, không khí, y tế, giáo dục, du lịch, đỗ xe, xã/phường... | Python (FastAPI) |
| 2. Nghiệp vụ | [`opencity-ai`](https://github.com/HouHackathon-CHP/opencity-ai) | Phân loại phản ánh (Multilingual E5), nhận dạng giọng nói (PhoWhisper), đọc xác nhận (VieNeu-TTS) | Python (ONNX Runtime) |
| 3. Ứng dụng | [`opencity-frontend`](https://github.com/HouHackathon-CHP/opencity-frontend) | Cổng web cho công dân và cán bộ | TypeScript (React) |
| 3. Ứng dụng | [`opencity-mobile`](https://github.com/HouHackathon-CHP/opencity-mobile) | Ứng dụng Android cho công dân | Kotlin (Jetpack Compose) |
| Tài liệu | [`opencity-documents`](https://github.com/HouHackathon-CHP/opencity-documents) | Trang tài liệu MkDocs | Markdown |
| Tổ chức | [`.github`](https://github.com/HouHackathon-CHP/.github) | Hồ sơ tổ chức, mẫu cộng đồng mặc định | Markdown |

### Vì sao lõi nhỏ

`dxos-core` cố ý chỉ chứa những gì mọi hệ thống chuyển đổi số đều cần: đăng nhập, cổng bảo mật, lưu bản ghi có lịch sử, lưu tệp và máy trạng thái. Tỉnh/thành hoặc lĩnh vực khác có thể dùng lại nguyên lõi mà không phải gỡ nghiệp vụ đô thị của OpenCity ra. Mô hình AI và nghiệp vụ chạy ngoài lõi để lõi không phụ thuộc GPU, mô hình hay quy tắc địa phương.

Tách repo giúp mỗi phần có vòng đời phát hành, CI và giấy phép phụ thuộc riêng. Để người mới không phải tự ghép, [`scripts/bootstrap.sh`](scripts/bootstrap.sh) dựng toàn bộ bằng một lệnh.

## Luồng một yêu cầu

```mermaid
flowchart LR
  U[Web / Android] -->|OIDC + PKCE| KC[Keycloak]
  U -->|Bearer JWT| GW[API Gateway]
  GW -->|X-DXOS-* + secret nội bộ| D[Data Service]
  GW --> WF[Workflow Engine]
  GW -->|EXTRA_UPSTREAMS| BE[opencity-backend]
  BE --> D
  BE --> WF
  BE --> AI[opencity-ai]
  D --> PG[(PostgreSQL)]
  D --> S3[(SeaweedFS S3)]
  WF --> PG
```

1. Ứng dụng đăng nhập qua Keycloak (OIDC + PKCE S256) và nhận JWT `RS256`.
2. Gateway kiểm tra chữ ký JWT qua JWKS, rồi gắn `X-DXOS-User`, `X-DXOS-Tenant`, `X-DXOS-Unit`, `X-DXOS-Roles` và secret nội bộ. Dịch vụ phía sau không tin header từ Internet.
3. Gateway chuyển yêu cầu theo tiền tố: `/api/data`, `/api/workflow` vào lõi; `/api/opencity` vào backend nghiệp vụ.
4. Các route GET công khai được khai báo rõ trong `PUBLIC_GET_ROUTES` và gắn vào một tenant cố định.

## Ranh giới tin cậy

- Trong lõi, chỉ Gateway (`:8000`) và Keycloak (`:8081`) mở cổng ra ngoài Docker. Web demo (`:3000`) chỉ mở trên loopback.
- PostgreSQL, SeaweedFS, Data, Workflow, backend và AI nằm trong mạng Docker nội bộ.
- Mọi dữ liệu tách theo `tenant_id` lấy từ token, không lấy từ tham số người dùng gửi lên.

## Dựng toàn bộ hệ thống <a id="dung-toan-bo"></a>

```sh
curl -fsSL https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.sh | sh
```

Trên Windows PowerShell:

```powershell
irm https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.ps1 | iex
```

Script tải 4 repo cạnh nhau rồi chạy `docker compose up --build -d` trong `opencity-backend`, nơi `compose.yaml` ghép lõi, backend, AI và web. CI của lõi kiểm tra cấu hình này ở mỗi lần đẩy mã (job `full-stack-config`).

## Phát hành và triển khai

Mỗi repo phát hành bằng tag SemVer chung (ví dụ `1.2.2`). Máy chủ demo chỉ triển khai một phiên bản khi cả bốn repo `dxos-core`, `opencity-ai`, `opencity-backend`, `opencity-frontend` có release cùng tag và CI ở commit đó chạy thành công.
