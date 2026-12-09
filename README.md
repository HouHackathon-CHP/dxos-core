<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->
<div align="center">

<img src="docs/assets/brand/logo-3d.png" alt="OpenCity" width="140">

# DX-OS Core — Layer 1

**Lõi Hệ điều hành Chuyển đổi số Mở (Headless Open-Core) cho OLP 2026**

<p>
  <a href="#gioi-thieu">Giới thiệu</a> &bull;
  <a href="#kien-truc">Kiến trúc &amp; Module</a> &bull;
  <a href="#cong-nghe">Công nghệ</a> &bull;
  <a href="#cai-dat">Cài đặt</a> &bull;
  <a href="#api">API Lõi</a> &bull;
  <a href="#thanh-vien">Đội ngũ</a> &bull;
  <a href="#dong-gop">Đóng góp</a>
</p>

<p>
  <img src="https://img.shields.io/badge/License-Apache_2.0-0f172a?style=flat-square" alt="License">
  <img src="https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-0.158-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/Keycloak-26.4-4D4D4D?style=flat-square&logo=keycloak&logoColor=white" alt="Keycloak">
  <img src="https://img.shields.io/badge/PostgreSQL-16-336791?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker">
  <a href="https://opencity.id.vn/"><img src="https://img.shields.io/badge/Website-opencity.id.vn-0284c7?style=flat-square" alt="Website"></a>
  <a href="https://houhackathon-chp.github.io/opencity-documents/"><img src="https://img.shields.io/badge/Docs-OpenCity_%26_DX--OS-10b981?style=flat-square" alt="Documentation"></a>
</p>

</div>

---

## Giới thiệu <a id="gioi-thieu"></a>

**DX-OS Core** là tầng hạ tầng lõi *headless* được thiết kế cho bài toán **OLP 2026 — DX-OS Open-Core**. Thay vì để mỗi ứng dụng chuyển đổi số phải xây dựng lại từ đầu hệ thống đăng nhập, phân quyền, cổng API, lưu trữ dữ liệu hay quy trình xử lý hồ sơ, `dxos-core` tách riêng toàn bộ năng lực nền tảng dùng chung vào một lõi độc lập.

`dxos-core` cung cấp **dịch vụ headless dùng chung**, kèm các gói và định nghĩa quy trình minh họa. Backend riêng như [`opencity-backend`](https://github.com/HouHackathon-CHP/opencity-backend) được định tuyến bằng `EXTRA_UPSTREAMS`. Web và Android là client gọi API qua Gateway; chúng không phải upstream backend. Giao diện `/apps` ở repo frontend dùng bộ thực thi gói qua `/api/apps`.

> **Tài liệu kỹ thuật đầy đủ (Kiến trúc, Cài đặt Local, API & Bảo mật):** [https://houhackathon-chp.github.io/opencity-documents/](https://houhackathon-chp.github.io/opencity-documents/)

---

## Kiến trúc & 4 Module Lõi <a id="kien-truc"></a>

```text
dxos-core/
├── identity/          # Keycloak 26.4 realm config (OIDC + PKCE, tenant_id, unit_id, roles)
├── gateway/           # FastAPI API Edge (verify RS256 JWKS, CORS, routing, X-DXOS-* headers)
├── data/              # Structured JSON records (PostgreSQL) & S3 objects (SeaweedFS)
├── workflow/          # Flowable BPMN, declarative package runtime & legacy JSON workflows
├── postgres-init/     # Khởi tạo 3 database độc lập: dxos_identity, dxos_data, dxos_workflow
├── scripts/smoke.py   # Kiểm thử tự động Keycloak, Gateway, Data, Object Store & Workflow
├── docs/              # Kiểm toán giấy phép OSI (license-audit.md)
└── compose.yaml       # Đóng gói toàn bộ Layer 1 với image digest cố định
```

| Module | Thành phần triển khai | Vai trò trong hệ thống |
| --- | --- | --- |
| `identity/` | Keycloak `26.4.0` + PostgreSQL | Quản lý đăng nhập SSO (OIDC + PKCE S256 cho `dxos-web`, `dxos-mobile`, `dxos-cli`) và phân quyền vai trò theo `tenant_id`, `unit_id`. |
| `gateway/` | FastAPI + PyJWT + httpx | Cửa ngõ duy nhất tại `:8000`. Xác thực chữ ký `RS256` qua Keycloak JWKS, kiểm soát CORS, mở Public GET allowlist (`PUBLIC_GET_ROUTES`), tiêm `X-DXOS-*` và `X-Internal-Secret`. |
| `data/` | FastAPI + PostgreSQL 16 + SeaweedFS + DuckDB | Bản ghi JSON theo tenant, lưu trữ S3, audit theo chuỗi băm, bản chụp Parquet có chữ ký và báo cáo đọc kho lịch sử. |
| `workflow/` | FastAPI + PostgreSQL 16 | API workflow và gói nghiệp vụ: BPMN qua Flowable 7.2.0, tương thích instance JSON cũ, kiểm tra quyền và ghi lịch sử. |

---

## Công nghệ Sử dụng <a id="cong-nghe"></a>

| Lớp thành phần | Công nghệ | Lý do lựa chọn |
| --- | --- | --- |
| **SSO & RBAC** | Keycloak `26.4.0` | Chuẩn mở OIDC / OAuth 2.0, hỗ trợ PKCE S256, custom claim `tenant_id` và `unit_id`. |
| **API Edge & Microservices** | Python `3.12` + FastAPI + Uvicorn | Nhẹ, hiệu năng cao, dễ mở rộng upstream qua `EXTRA_UPSTREAMS`. |
| **Structured Storage** | PostgreSQL `16-alpine` + SQLAlchemy + psycopg | Đảm bảo toàn vẹn giao dịch cho định danh, bản ghi JSON và nhật ký workflow. |
| **Object Storage** | SeaweedFS `4.48` (S3) + boto3 | Lưu trữ tệp đính kèm chuẩn S3 nhẹ, giấy phép Apache-2.0. |
| **JWT & Security** | PyJWT `[crypto]` (`RS256` JWKS) | Xác thực token tập trung tại Gateway; dịch vụ nội bộ chỉ nhận traffic có `INTERNAL_GATEWAY_SECRET`. |

---

## Nhật ký kiểm chứng và kho dữ liệu lịch sử

Quản trị người dùng theo tenant: API `/api/identity/*` và giao diện Tầng 2
`/admin/users` dùng role riêng `tenant_admin`, kiểm tra lại phạm vi tại Keycloak,
chỉ gán role theo policy và ghi audit. Xem [cấu hình, API và kiểm thử](docs/tenant-identity.md).

Năng lực AI dùng chung `POST /api/intelligence/classify` nhận văn bản, danh sách
nhãn và ví dụ tham chiếu từ bất kỳ gói nghiệp vụ nào. Provider nằm ngoài Core,
cấu hình bằng `INTELLIGENCE_URL` và `INTELLIGENCE_SECRET` của Data. OpenCity Compose
nối provider E5 ở repo AI; Core đứng riêng trả 503 nếu chưa cấu hình. Input/output,
phiên bản và request ID được ghi audit. Kết quả chỉ tư vấn; Core không dùng gợi ý
AI để tự chuyển trạng thái hay cấp quyền. Scope app là `intelligence.classify`.

Manifest kết nối còn có `package_ids` dành riêng theo tenant; scope `packages.read`,
`cases.read`, `cases.create` chỉ cho backend đọc/tạo hồ sơ thuộc các gói được cấp.
Credential ứng dụng không được cài gói, sửa hay hoàn thành task thay cán bộ.
Ví dụ [ProcureFlow](examples/procureflow/README.md) trong `examples/` minh họa
mua sắm nội bộ bằng gói khai báo và giao diện riêng. Gói cài/chạy/vô hiệu hóa trên
Core đang chạy, không cần OpenCity hay sửa mã Core. CI của gói kiểm tra vòng đời,
vai trò, revision, SLA và audit trên chính checkout Core hiện tại, đồng thời so trạng
thái Git và thời điểm khởi chạy container trước/sau để xác nhận không sửa/restart.

Data và Workflow ghi sự kiện với SHA-256 theo chuỗi riêng cho từng tenant/dịch vụ,
trong cùng transaction với thay đổi nghiệp vụ. Sự kiện chứa tác nhân, hành động,
định danh bản ghi/hồ sơ và payload hoặc thông tin chuyển trạng thái.
Việc quan sát trạng thái Flowable được ghi tại lúc Core đối soát, không phải chứng
minh thời điểm timer bên engine thực sự chạy. Dữ liệu có trước nâng cấp không được
gán bảo đảm kiểm chứng hồi tố.

Data xuất bản chụp tích lũy Parquet (ZSTD), ký manifest bằng Ed25519 và giữ chuỗi
manifest liên kết nhau. Worker mặc định chạy mỗi 300 giây; admin có thể xuất ngay.
Báo cáo DuckDB chỉ đọc file Parquet, không truy vấn bảng nghiệp vụ. Giao diện ở
`http://localhost:3000/admin/data`: chọn nhóm trên biểu đồ để xem từng sự kiện nguồn.

| API Gateway (JWT admin theo tenant) | Chức năng |
| --- | --- |
| `GET /api/audit/key` | Khóa công khai để ghim độc lập |
| `GET /api/audit/verify` | Kiểm tra lịch sử đang chạy và đối chiếu checkpoint gần nhất |
| `GET/POST /api/analytics/exports` | Liệt kê/tạo bản chụp đã ký |
| `GET /api/analytics/exports/{id}/verify` | Kiểm tra chữ ký, SHA-256 file, chuỗi sự kiện và manifest trước |
| `GET /api/analytics/exports/{id}/report` | Nhóm theo `resource_type`, `action`, `stream`, `day` |
| `GET /api/analytics/exports/{id}/events` | Truy dòng nguồn; lọc theo nhóm hoặc `resource_id`, phân trang |

Volume `archive-data` chứa bản chụp, `audit-state` chứa khóa ký. Script backup đã
bao gồm cả hai. Khi sao chép một thư mục export ra máy độc lập có thể chạy:

```powershell
python scripts/verify_archive.py D:/audit-copy/EXPORT-ID --public-key BASE64-DA-GHIM --expected-sha256 SHA256-DA-GHIM
```

Cài requirements Data trước khi chạy script. Lấy **khóa công khai và mã manifest
từ kênh tin cậy riêng**, không tự tin khóa nằm trong file cần kiểm tra. Kẻ có cả
quyền sửa DB, kho bản chụp và khóa ký vẫn có thể tạo lịch sử mới; rollback cả kho
phải được phát hiện bằng checkpoint ghim bên ngoài. Đây là cơ chế phát hiện sửa
đổi, không phải WORM hay sổ cái phân tán. Kho lạnh hiện là volume tách biệt về
lưu trữ và truy vấn, chưa xóa lịch sử nóng, chưa áp dụng tier phần cứng.

Mỗi nguồn giới hạn 50.000 sự kiện/bản chụp; vượt ngưỡng trả lỗi, không cắt dữ liệu
âm thầm. Hai nguồn được chụp riêng, không phải snapshot đồng thời giữa hai DB.
Định dạng phân vùng/incremental, retention và BI ngoài Core là các bước tiếp theo.
Build Data/Workflow qua Compose để truyền named context `core_runtime`; chạy
Python trực tiếp cần `pip install -e packages/dxos-runtime`.

## Gói nghiệp vụ khai báo (Plug & Play)

### Ứng dụng có backend riêng

Registry `/api/connections/applications` quản lý manifest `dxos.connection.v1` theo tenant.
Admin cài/nâng cấp, bật/tắt, cấp credential với scope cụ thể và thu hồi từng credential.
Gateway tra registry ở mỗi yêu cầu, nên cài ứng dụng không cần sửa mã hay restart Core.
Backend phải được triển khai riêng ở tên dịch vụ nội bộ `<id>-backend`; registry không
chạy code, tạo container hay nhận URL đích tùy ý. Không có UI nằm trong Core.

Scope bao gồm `records.read/write`, `objects.read/write/scan`, `workflow.read/start/act`
và `identity.delegate`. Mỗi kind/key chỉ thuộc một ứng dụng trong tenant; backend không
được đọc loại hồ sơ hoặc workflow của ứng dụng khác. Quyền đại diện người dùng là cấp
cho backend đáng tin cậy, giới hạn role trong manifest và luôn lấy tenant từ credential.
Không cho đại diện role `admin`. Token ứng dụng lưu dạng SHA-256 ở registry; giá trị gốc
chỉ trả lúc tạo. Secret nhận request từ Gateway riêng cho app được lưu trong registry,
chỉ trả lần cài đầu và qua resolver nội bộ. Bảo vệ bản sao lưu DB như kho bí mật.

Giao diện quản trị ở OpenCity `/admin/connections`. Manifest và CLI đăng ký mẫu nằm ở
`opencity-backend/integration/manifest.json` và `scripts/register_connection.py`.
Ứng dụng chưa đăng ký tiếp tục dùng cấu hình `EXTRA_UPSTREAMS`; sau khi cài, trạng thái
registry luôn được ưu tiên và không fallback khi ứng dụng đã bị vô hiệu hóa.

Core hỗ trợ cả gói biểu mẫu–hồ sơ–quy trình và ứng dụng có backend/frontend riêng qua API. Manifest là tùy chọn, không thay thế mọi nghiệp vụ chuyên ngành. Xem [kiến trúc](ARCHITECTURE.md) và [hướng dẫn tích hợp](https://houhackathon-chp.github.io/opencity-documents/architecture/application-integration/).

Bộ thực thi gói nghiệp vụ bổ sung gói model/form/workflow theo tenant,
API `/api/apps`, hai gói mẫu và môi trường Docker riêng trên cổng 18000/18081.
Workflow của gói hỗ trợ BPMN 2.0 qua Flowable 7.2.0. Engine chạy nội bộ và lưu
process/task/timer trong PostgreSQL. API OpenCity và hồ sơ dùng JSON workflow cũ
tiếp tục hoạt động.

Chạy bản thử nghiệm riêng:

```powershell
docker compose --env-file .env.example -p dxos-pnp-test -f compose.yaml -f compose.pnp-test.yaml up --build -d
python scripts/smoke_bpmn.py
```

Gateway: `http://localhost:18000`; Keycloak: `http://localhost:18081`.
Script tạo user local `pnp-admin`, `pnp-citizen`, `pnp-repair`, `pnp-delegate`,
`pnp-supervisor`, `pnp-approver` thuộc tenant `pnp`; mật khẩu là giá trị
`DEMO_CITIZEN_PASSWORD` trong `.env.example`. Stack này có volume/project riêng.

- `packages/equipment-repair-bpmn`: phân công → đánh giá kỹ thuật và an toàn
  song song → hội tụ → xử lý; quá 30 giây ở bước xử lý thì timer chuyển cho giám sát.
- `packages/leave-request-bpmn`: phê duyệt/từ chối qua exclusive gateway,
  người lập không được tự duyệt.
- Gói gồm `manifest.json`, `forms.json`, `workflows.json` và resource `.bpmn`.
  CLI ghép XML vào bundle; cài gói không phải sửa code hoặc restart core.

Lấy access token cho CLI (giữ token trong biến môi trường):

```powershell
$auth = Invoke-RestMethod -Method Post -Uri 'http://localhost:18081/realms/dxos/protocol/openid-connect/token' -Body @{grant_type='password'; client_id='dxos-cli'; username='pnp-admin'; password='replace-with-a-long-random-password'}
$env:DXOS_TOKEN = $auth.access_token
python scripts/packages.py --url http://localhost:18000/api/apps install packages/equipment-repair-bpmn
python scripts/packages.py --url http://localhost:18000/api/apps list
```

Các endpoint sau nằm dưới `/api/apps`, nhận JWT và context tenant/role từ Gateway:

| API | Chức năng |
| --- | --- |
| `POST /packages/validate`, `POST /packages` | Kiểm tra/cài gói, yêu cầu admin trong tenant |
| `GET /packages`, `POST /packages/{id}/disable` | Liệt kê/vô hiệu hóa; giữ hồ sơ cũ |
| `GET /packages/{id}/models/{model}/form` | Metadata biểu mẫu |
| `POST /packages/{id}/models/{model}/cases` | Tạo hồ sơ, body `{"payload": {...}}`; hỗ trợ `Idempotency-Key` |
| `GET /cases`, `GET /cases/{id}`, `PATCH /cases/{id}` | Hồ sơ, trạng thái, form và lịch sử theo phiên bản |
| `POST /cases/{id}/actions/{action}?task_id={task}` | Hoàn thành task; chọn task cụ thể nếu nhiều task cùng action |
| `POST /cases/{id}/tasks/{task}/delegate` | Ủy quyền, body `{"user":"Keycloak sub"}` |
| `POST /cases/{id}/tasks/{task}/resolve` | Người được ủy quyền trả task về người giao |

Chi tiết hồ sơ BPMN trả `bpmn.tasks` và `engine_history`. Các role nhận task phải
được cấp trong Keycloak; người nhận ủy quyền phải cùng tenant, có quyền task và
quyền đọc model, từng xác thực qua API gói để core biết định danh. Khi resolve,
task quay lại người giao; chỉ người giao hoàn thành task. Role hiện tại và quy
tắc người lập không tự duyệt được kiểm tra ở mỗi hành động.

Mỗi hồ sơ giữ version gói và process definition riêng. Đổi gói phải tăng version;
disable chỉ chặn tạo mới. Form hiện hỗ trợ string/integer/number/boolean và lựa
chọn chuỗi. BPMN được giới hạn ở user task, gateway, sequence flow và timer;
script/service task, extension và biểu thức tùy ý bị chặn. Đây là runtime headless,
chưa có UI modeler. Giao diện `/apps` trong repo frontend tự dựng form và thao tác từ metadata; core vẫn chỉ cung cấp API.

Flowable là nguồn trạng thái BPMN; API đối soát trạng thái/task từ engine khi đọc.
Giao dịch engine và metadata core độc lập, không có distributed transaction.
Nếu mất phản hồi lúc start, API trả `case_id`; dùng lại `Idempotency-Key` hoặc đọc
case đó để đối soát theo business key. Khi chưa xác định engine đã start hay chưa,
core trả 503 và không tự start lần hai; quản trị viên cần kiểm tra engine nếu tình
trạng này kéo dài. Task/timer history trong engine hỗ trợ đối soát khi request thất bại.

```powershell
docker compose --env-file .env.example -p dxos-pnp-test -f compose.yaml -f compose.pnp-test.yaml down
```

## Hướng dẫn Cài đặt & Khởi chạy <a id="cai-dat"></a>

### Stack tích hợp để kiểm thử

```powershell
docker compose --env-file .env.example -p dxos-pnp-test -f compose.yaml -f compose.pnp-test.yaml -f compose.integration-test.yaml up --build -d
python scripts/smoke_full_stack.py
```

Web ở `http://localhost:18300/apps`, Gateway ở `18000`, Keycloak ở `18081`.
Smoke tạo tài khoản demo `pnp-citizen`, `pnp-admin`, `pnp-approver`, `pnp-unit`,
`pnp-dispatcher`; mật khẩu `DEMO_CITIZEN_PASSWORD` trong `.env.example`.
Gói mới có giao diện tạo hồ sơ và xử lý task trực tiếp. Admin cài gói bằng cách
chọn manifest/forms/workflows JSON và resource BPMN trong mục **Cài đặt ứng dụng**.

Phản ánh OpenCity mới dùng Flowable bên dưới API `/instances` hiện có. Hạn phân
công được đưa vào timer BPMN; phân công lại sẽ tạo lại timer theo hạn mới. Trạng
thái `assigned` vẫn được giữ khi leo thang để app Android tương thích; phản hồi
bổ sung `sla_escalated`. Các instance JSON cũ vẫn tiếp tục chạy theo định nghĩa cũ.

Tệp được ClamAV quét qua INSTREAM trước khi ghi vào SeaweedFS. Không có chế độ bỏ
qua scanner: phát hiện mã độc trả 422; scanner lỗi/chưa sẵn sàng trả 503 và không
lưu tệp. Backend quét trước khi tạo phản ánh có ảnh, sau đó Data API quét lại lúc
lưu. Đây là quét theo cơ sở nhận diện của ClamAV, không bảo đảm phát hiện mọi mã độc.

### Phục hồi, sao lưu và diễn tập restore

Flowable dùng business key `dxos:{id}` với unique index theo tenant trong lịch sử
process. Với PostgreSQL, API có thể đối soát và thử lại start sau lỗi mạng mà
không tạo process thứ hai; không xóa lịch sử engine khi còn hồ sơ tham chiếu.
Admin có thể chạy `python scripts/packages.py --url http://localhost:18000/api/apps reconcile`
với `DXOS_TOKEN` để đối soát hồ sơ gói. `python scripts/smoke_resilience.py` dừng/
khởi động lại riêng Flowable và ClamAV của stack `dxos-pnp-test` để kiểm tra phục hồi.

Backup tạm dừng các dịch vụ ghi của project được chỉ định để tạo snapshot nhất
quán, rồi tự khởi động lại. Gồm ba database core, tệp SeaweedFS và SQLite OpenCity
nếu có volume ứng dụng; không chứa secret, trọng số AI hoặc cơ sở chữ ký ClamAV.
Backup chứa dữ liệu nhạy cảm của ứng dụng nên cần lưu ở kho được mã hóa và giới hạn
truy cập. SHA256 kiểm tra tính toàn vẹn, không thay cho chữ ký hay mã hóa.

```powershell
python scripts/backup.py --project dxos-pnp-test -f compose.yaml -f compose.pnp-test.yaml -f compose.integration-test.yaml backup ../artifacts/backups/pnp-demo
python scripts/backup.py --project dxos-pnp-test verify ../artifacts/backups/pnp-demo
```

Restore chỉ chấp nhận project mới có hậu tố `-restore-drill`, chưa có container/
volume. Khi restore cả app, build trước cấu hình UI trỏ sang các cổng riêng:

```powershell
docker compose --env-file .env.example -p dxos-pnp-test-restore-drill -f compose.yaml -f compose.pnp-test.yaml -f compose.integration-test.yaml -f compose.restore-test.yaml -f compose.restore-app-test.yaml build
python scripts/backup.py --project dxos-pnp-test-restore-drill -f compose.yaml -f compose.pnp-test.yaml -f compose.integration-test.yaml -f compose.restore-test.yaml -f compose.restore-app-test.yaml restore ../artifacts/backups/pnp-demo
```

Stack khôi phục dùng Gateway `19000`, Keycloak `19081`, Web `19300`.
Kiểm tra hồ sơ, task và tệp đính kèm qua API trước khi dùng bản backup để vận hành.
`python scripts/verify_restore.py` đối chiếu report/case IDs, dữ liệu, metadata
SQLite, process ID và SHA256 của ảnh giữa stack kiểm thử nguồn và bản khôi phục.

Kiểm thử giao diện nằm ở repo frontend: `npm run test:e2e` sau khi chạy smoke
stack tích hợp; có thể dùng `E2E_CHROME_PATH` trỏ Chrome đã cài hoặc cài Chromium
qua Playwright. Kiểm thử đăng nhập thật bằng các tài khoản demo và tạo dữ liệu thử.

### Đóng gói bản phát hành để duyệt

```powershell
python scripts/package_release.py --version 0.2.0-preview --include-apps --output ../artifacts/releases/0.2.0-preview
```

Tạo source `.tar.gz`, bundle nguồn bốn repo theo cấu trúc thư mục anh em,
`release.json`, SBOM CycloneDX cho dependency Python trực tiếp của core/image refs
và `SHA256SUMS`. SBOM này chưa liệt kê toàn bộ dependency gián tiếp hoặc bên trong
image. Archive chứa cả thay đổi chưa commit; manifest ghi rõ base commit và trạng
thái working tree. Lệnh không tạo tag, không push và không công bố GitHub Release.

Yêu cầu: **Docker** (Linux engine) và **Python 3.10+**.

### Nhanh nhất: dựng toàn bộ hệ thống bằng 1 lệnh

Chỉ cần **git** và **Docker Compose 2.20+**. Script tải `dxos-core`, `opencity-backend`, `opencity-ai`, `opencity-frontend` cạnh nhau rồi dựng lõi, API nghiệp vụ, AI và web.

```sh
# Linux / macOS
curl -fsSL https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.sh | sh
```

```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/HouHackathon-CHP/dxos-core/main/scripts/bootstrap.ps1 | iex
```

Sau khi xong: web tại <http://localhost:3000>, tài liệu API tại <http://localhost:8000/api/opencity/docs>. Đặt `OPENCITY_REF=1.2.2` để dựng đúng một bản phát hành. Đã clone sẵn repo này thì dùng `make up`. Kiến trúc và lý do tách repo: [ARCHITECTURE.md](ARCHITECTURE.md).

Các mục dưới đây dành cho ai muốn chạy riêng lõi hoặc tự ghép từng phần. Yêu cầu: **Docker** (Linux engine) và **Python 3.10+**.

### 1. Chạy độc lập `dxos-core`

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
# Thay thế các secret mặc định trong .env nếu triển khai thực tế
docker compose up --build -d
python scripts/smoke.py
python scripts/configure_registration.py
```

Script `smoke.py` có thể chạy lặp lại an toàn (*idempotent*), tự động cấu hình mapper `tenant_id` trên Keycloak, kiểm tra thiết lập client trình duyệt và CORS, tạo 3 tài khoản test (`DEMO_CITIZEN_*`, `DEMO_OPERATOR_*`, `DEMO_OUTSIDER_*` từ `.env`), lấy token OIDC, kiểm tra cô lập tenant (`tenant isolation`) và kiểm thử đầy đủ các luồng Gateway $\rightarrow$ Data / Object Store / Workflow (không in mật khẩu hay token ra log).

Script `configure_registration.py` bật tính năng tự đăng ký cho công dân trên Keycloak realm (tài khoản mới mặc định có role `citizen` và tenant `demo` qua group mặc định; thuộc tính `tenant_id` gắn trực tiếp trên user sẽ được ưu tiên). Biểu mẫu đăng ký dùng trực tiếp giao diện Keycloak qua OIDC `prompt=create` (bản demo local chưa bật xác minh email gửi ra ngoài; cần cấu hình xác minh email và chống spam trước khi triển khai Internet).

Các cặp `DEMO_*_USERNAME` và `DEMO_*_PASSWORD` còn lại trong `.env.example` là tài khoản demo cho cán bộ và quản trị viên OpenCity, được tạo/cập nhật qua `opencity-backend/scripts/provision_roles.py`. Luôn giữ mật khẩu thật trong `.env` (đã ignore), không commit file này; `DEMO_ADMIN_*` dùng để đăng nhập trang `/admin` của OpenCity, còn `KEYCLOAK_ADMIN_PASSWORD` dành riêng cho quản trị viên master của Keycloak.

### 2. Chạy kết hợp toàn bộ Hệ sinh thái OpenCity

Để chạy kèm API nghiệp vụ `opencity-backend`, khởi động từ thư mục anh em `opencity-backend` bằng file `compose.stack.yaml`:

```powershell
cd ..\opencity-backend
docker compose --env-file ..\dxos-core\.env -f ..\dxos-core\compose.yaml -f compose.stack.yaml up --build -d
python ..\dxos-core\scripts\smoke.py
python scripts\smoke_app.py
```

* **Cổng công khai duy nhất**: `127.0.0.1:8000` (API Gateway) và `127.0.0.1:8081` (Keycloak). PostgreSQL, SeaweedFS và các API nội bộ nằm hoàn toàn trong mạng Docker Compose.
* **Kiểm thử nhanh không cần Docker**: Cài `requirements.txt` của từng module cùng `pytest` và chạy `python -m pytest -q`.

---

## Sơ lược API & Cơ chế Mở rộng <a id="api"></a>

* **Data API**: `POST /api/data/records`, `GET /api/data/records`, `GET /api/data/records/{id}`, `PATCH /api/data/records/{id}`, `GET /api/data/records/{id}/history`, `POST /api/data/objects?record_id={id}`, `GET /api/data/objects/{id}`.
* **Workflow API**: `GET /api/workflow/definitions`, `POST /api/workflow/instances`, `GET /api/workflow/instances/{id}`, `POST /api/workflow/instances/{id}/actions/{action}`.
* **Gắn Domain Backend & AI riêng**: Khai báo `EXTRA_UPSTREAMS='{"opencity":"http://opencity-backend:8000"}'` và `PUBLIC_GET_ROUTES` trên Gateway. Các dịch vụ AI chuyên biệt (như [OpenCity AI](https://github.com/HouHackathon-CHP/opencity-ai)) chạy tách rời ngoài lõi để giữ `dxos-core` hoàn toàn *headless*.

> **Phạm vi nguyên mẫu**: Đây là tầng lõi đầu tiên phục vụ cuộc thi [OLP 2026 DX-OS](https://vfossa.vn/tin-tuc/de-thi-phan-mem-nguon-mo-olp-2026-798.html). Không mở trực tiếp cấu hình Compose phát triển này ra Internet khi chưa cấu hình TLS, rate limiting, lịch backup, giám sát và quản lý secret production. ClamAV và script backup/restore đã có; cần cấu hình vận hành và diễn tập phù hợp môi trường.

---

## Thành viên Dự án <a id="thanh-vien"></a>

<table>
  <tr>
    <td align="center">
      <a href="https://github.com/hieutnago">
        <img src="https://github.com/hieutnago.png" width="96px" alt="Trương Ngọc Hiểu"/><br>
        <sub><b>Trương Ngọc Hiểu</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/HouHackathon-CHP">
        <img src="https://avatars.githubusercontent.com/u/168514215?v=4" width="96px" alt="Trần Trọng Chiến"/><br>
        <sub><b>Trần Trọng Chiến</b></sub>
      </a>
    </td>
    <td align="center">
      <a href="https://github.com/HouHackathon-CHP">
        <img src="https://avatars.githubusercontent.com/u/100331812?v=4" width="96px" alt="Nguyễn Hà Phương"/><br>
        <sub><b>Nguyễn Hà Phương</b></sub>
      </a>
    </td>
  </tr>
</table>

---

## Đóng góp & Giấy phép <a id="dong-gop"></a>

Tài liệu dự án: [Kiến trúc](ARCHITECTURE.md) · [Lộ trình](ROADMAP.md) · [Quản trị](GOVERNANCE.md) · [Người duy trì](MAINTAINERS.md) · [Đóng góp](CONTRIBUTING.md) · [Bảo mật](SECURITY.md) · [Trích dẫn](CITATION.cff)

1. Fork repository này và tạo nhánh mới từ `dev`: `git checkout -b feature/ten-tinh-nang`.
2. Commit thay đổi theo chuẩn rõ ràng, chạy `python -m pytest -q` trước khi mở Pull Request.
3. Gửi Pull Request kèm mô tả phạm vi thay đổi.

Phát hành theo giấy phép **Apache License 2.0** — xem [LICENSE](LICENSE), [docs/license-audit.md](docs/license-audit.md) và [CHANGELOG.md](CHANGELOG.md).

- **Trang web chính thức:** [https://opencity.id.vn/](https://opencity.id.vn/)
- **Email hỗ trợ & liên hệ:** `hotro@opencity.id.vn`
