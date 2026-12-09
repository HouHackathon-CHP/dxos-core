<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->

# Kiến trúc OpenCity & DX-OS

*English summary: DX-OS Core is the deliberately small, domain-free Layer 1. Domain logic, AI and clients live in separate repositories that plug into the core through the gateway. One command builds the whole stack: see [Dựng toàn bộ hệ thống](#dung-toan-bo).*

## Ba tầng, bảy repository

| Tầng | Repository | Vai trò | Ngôn ngữ chính |
| --- | --- | --- | --- |
| 1. Lõi | [`dxos-core`](https://github.com/HouHackathon-CHP/dxos-core) | Định danh, API Gateway, dữ liệu, tệp, workflow. Bộ thực thi dùng chung; kèm gói/định nghĩa minh họa. | Python, Keycloak |
| 3. Nghiệp vụ chuyên ngành | [`opencity-backend`](https://github.com/HouHackathon-CHP/opencity-backend) | API đô thị: phản ánh, xe buýt, không khí, y tế, giáo dục, du lịch, đỗ xe, xã/phường... | Python (FastAPI) |
| 3. Nghiệp vụ chuyên ngành | [`opencity-ai`](https://github.com/HouHackathon-CHP/opencity-ai) | Phân loại phản ánh (Multilingual E5), nhận dạng giọng nói (PhoWhisper), đọc xác nhận (VieNeu-TTS) | Python (ONNX Runtime) |
| 2/3. Giao diện dùng chung/chuyên ngành | [`opencity-frontend`](https://github.com/HouHackathon-CHP/opencity-frontend) | Cổng web cho công dân và cán bộ | TypeScript (React) |
| 2/3. Giao diện dùng chung/chuyên ngành | [`opencity-mobile`](https://github.com/HouHackathon-CHP/opencity-mobile) | Ứng dụng Android cho công dân | Kotlin (Jetpack Compose) |
| Tài liệu | [`opencity-documents`](https://github.com/HouHackathon-CHP/opencity-documents) | Trang tài liệu MkDocs | Markdown |
| Tổ chức | [`.github`](https://github.com/HouHackathon-CHP/.github) | Hồ sơ tổ chức, mẫu cộng đồng mặc định | Markdown |

### Vì sao lõi nhỏ

`dxos-core` cố ý chỉ chứa những gì mọi hệ thống chuyển đổi số đều cần: đăng nhập, cổng bảo mật, lưu bản ghi có lịch sử, lưu tệp, quét mã độc và workflow BPMN (cùng JSON legacy). Tỉnh/thành hoặc lĩnh vực khác có thể dùng lại nguyên lõi mà không phải gỡ nghiệp vụ đô thị của OpenCity ra. Mô hình AI và nghiệp vụ chạy ngoài lõi để lõi không phụ thuộc GPU, mô hình hay quy tắc địa phương.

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
  GW --> APPS[Package runtime]
  APPS --> F[Flowable BPMN]
  APPS --> PG
  WF --> F
  F --> PG
  D --> AV[ClamAV]
  AV --> S3[(SeaweedFS S3)]
  WF --> PG
```

1. Ứng dụng đăng nhập qua Keycloak (OIDC + PKCE S256) và nhận JWT `RS256`.
2. Gateway kiểm tra chữ ký JWT qua JWKS, rồi gắn `X-DXOS-User`, `X-DXOS-Tenant`, `X-DXOS-Unit`, `X-DXOS-Roles` và secret nội bộ. Dịch vụ phía sau không tin header từ Internet.
3. Gateway chuyển yêu cầu theo tiền tố: `/api/data`, `/api/workflow`, `/api/apps` vào lõi; `/api/opencity` vào backend nghiệp vụ.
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

## Phạm vi plug-and-play

Theo khung DX-OS, Tầng 2 là năng lực H-P-D-I dùng chung, Tầng 3 là ứng dụng chuyên ngành. Repo không tương ứng một-một với tầng: `/apps` là giao diện chung, còn các trang đô thị là trải nghiệm chuyên ngành. Core cung cấp năng lực phân loại tư vấn `/api/intelligence/classify`, nhận nhãn/ví dụ tùy gói và gọi provider ngoài Core. Input/output và phiên bản được audit; không cho kết quả AI tự hoàn thành task. Nhận dạng giọng nói và các tiện ích AI đô thị khác vẫn nằm ở repo AI, chưa phải mọi năng lực AI đều tổng quát.

Gói `dxos.bizapp.v1` cài model/form/role/BPMN theo tenant, giữ revision cho từng hồ sơ và dùng UI chung. Ứng dụng độc lập đăng ký manifest `dxos.connection.v1` qua `/api/connections/applications`: cài/nâng cấp, bật/tắt, cấp/thu hồi credential theo scope và lưu lịch sử. Gateway tra registry ở mỗi yêu cầu; vô hiệu hóa chặn cả người dùng vào app và backend gọi Core. `EXTRA_UPSTREAMS` còn dành cho triển khai cũ chưa đăng ký.

Manifest kết nối chỉ định backend theo quy ước DNS nội bộ `<id>-backend`, không nhận URL tùy ý. Record kind và workflow key được dành riêng theo app trong từng tenant. Credential chỉ được cấp một tập con scope của manifest và mất quyền ngay khi scope bị rút ở bản nâng cấp. `identity.delegate` là quyền rõ ràng để backend đáng tin cậy đại diện người dùng; tenant lấy từ credential, vai trò bị giới hạn bởi manifest, không cho đại diện role `admin`. Đây là ủy quyền cho backend, không phải chứng minh chữ ký người dùng cuối. Credential và secret riêng của app chỉ lưu ở backend; browser/mobile không giữ chúng.

Data và Workflow dùng package Python nội bộ `dxos-runtime` để ghi chuỗi băm theo tenant/dịch vụ trong cùng transaction. Data có worker xuất bản chụp tích lũy Parquet qua DuckDB, ký Ed25519 và liên kết checkpoint. Báo cáo chỉ đọc kho bản chụp; drill-down giữ event ID, resource ID và tham chiếu nguồn. Khóa ký và kho bản chụp là hai volume riêng, đều nằm trong backup. Chỉ lịch sử phát sinh sau khi bật audit được bảo vệ; không có bảo đảm hồi tố, WORM hoặc chống kẻ kiểm soát cả DB/kho/khóa. Cần ghim khóa công khai và mã checkpoint ngoài hệ thống để phát hiện rollback toàn bộ kho.

Đã có Flowable, ClamAV trước storage, backup/restore drill và đóng gói nguồn. Chưa có SDK plugin thực thi code, connector service task tùy ý, MQTT/NGSI-LD hoặc RAG chung theo tenant. Gói BPMN bị giới hạn grammar; không phải môi trường chạy plugin code. Kho lịch sử hiện giới hạn 50.000 sự kiện mỗi nguồn/bản chụp, chưa xóa nóng hay xuất phân vùng. UI báo cáo nằm trong frontend; chưa tích hợp Metabase/Superset.
