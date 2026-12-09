<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP -->
<!-- SPDX-License-Identifier: Apache-2.0 -->
# Quản trị người dùng trong phạm vi tenant

Core cung cấp API `/api/identity/*`; giao diện Tầng 2 tại `/admin/users` của
OpenCity gọi API này trực tiếp qua Gateway. Thành phần UI
`src/components/tenant-admin/TenantUsersPanel.tsx` đọc nhãn, role và thuộc tính từ
Core; không chứa danh sách role OpenCity hay quy tắc mua sắm. Các ứng dụng khác
có thể gọi cùng API với client OIDC được Gateway cho phép.

Đây là quản trị định danh/thành viên, không phải bộ nghiệp vụ HR/payroll.
Core vẫn headless. Không bật Organizations/FGAP hoặc nâng phiên bản Keycloak
trong thay đổi này; cách ly được thực thi bởi facade API và các bài kiểm thử bên dưới.

## Hai cấp quản trị

- Quản trị nền tảng dùng Keycloak để cấu hình realm/client, cấp `tenant_admin`
  và thiết lập policy. Không cấp vai quản trị Keycloak cho quản trị viên tenant.
- Người có role realm `tenant_admin` quản lý tài khoản thường trong đúng tenant
  qua Core. Role ứng dụng `admin` cũ không tự động có quyền này; muốn dùng cả hai
  chức năng, quản trị nền tảng cấp thêm `tenant_admin` một cách tường minh.

Gateway xác thực JWT và tự đặt lại header danh tính. Với `tenant_admin`, token
thiếu/sai tenant không được rơi về tenant mặc định. Facade kiểm tra lại tài khoản
quản trị đang bật, thuộc đúng tenant và còn được gán trực tiếp `tenant_admin` tại
Keycloak ở mỗi yêu cầu. App credential `dxapp.*` không truy cập được API định danh.

## Cấu hình lần đầu

1. Chạy Core và tạo một người quản trị trong realm `dxos`, đặt user attribute
   `tenant_id` thành một giá trị duy nhất, ví dụ `demo`. Chỉ quản trị nền tảng được
   sửa thuộc tính này. Nếu tài khoản đã có sẵn, kiểm tra lại giá trị trước khi cấp quyền.
2. Từ gốc repo, chạy bằng Python trên máy quản trị:

   ```powershell
   python scripts/configure_identity_admin.py --manager <username> --tenant demo
   docker compose up -d --build data gateway
   ```

   Dùng `--identity http://127.0.0.1:8081` hoặc URL Keycloak có Admin API truy cập
   được từ máy quản trị. Có thể chọn tệp môi trường bằng `--core-env <path>`.
   Script chỉ dùng mật khẩu quản trị để bootstrap, không truyền nó cho Data.
3. Script sinh `IDENTITY_ADMIN_CLIENT_SECRET` vào `.env` riêng tư nếu còn trống,
   tạo confidential client `dxos-identity-admin`, tắt đăng nhập tương tác, bật
   service account, giới hạn role scope. Service account được cấp `manage-users`
   và `view-realm` của client `realm-management`; không cấp `manage-realm`,
   `manage-clients` hay `realm-admin`. Script từ chối tự xoay secret của client đã có.
4. Đăng nhập lại portal bằng tài khoản được cấp `tenant_admin`, mở `/admin/users`.
   Nhãn tổ chức và các role có thể gán được lấy từ policy theo tenant.

`IDENTITY_ADMIN_CLIENT_SECRET` trống khiến broker đóng với HTTP 503. Giữ secret ở
backend; không đưa vào biến `VITE_*`, manifest gói, response API hoặc Git.

## Policy do quản trị nền tảng sở hữu

`identity/tenant-admin-policies.json` được mount read-only vào Data. Mỗi khóa là
tenant được cho phép, chứa `label`, `roles` (tên role → nhãn hiển thị) và
`attributes` (thuộc tính → nhãn và các lựa chọn hợp lệ). Có mẫu `demo` và
`procure-demo`. Cấu hình này không tự tạo role hoặc thay đổi policy Keycloak.
API policy chỉ hiển thị những role không composite đã tồn tại ở Keycloak và nằm
trong allowlist; role chưa được provision hoặc không an toàn không thành lựa chọn ở UI.

Khi thêm ứng dụng, quản trị nền tảng cập nhật danh sách role nghiệp vụ được cấp
cho tenant và tạo những role đó ở Keycloak. Core không sửa mã nghiệp vụ để thêm role.
Chỉ role realm không composite được gán; role client/composite và các role quản
trị/hệ thống bị chặn. Tenant admin không có API sửa policy, client, nhóm hay realm.

`tenant_id` luôn do server đặt khi tạo tài khoản và giữ nguyên khi sửa. Payload
không nhận role/tenant/credentials ngoài schema, không nhận URL chuyển hướng
cho email. User ở tenant khác hoặc không có tenant rõ ràng trả 404; danh sách
vừa query theo tenant vừa kiểm tra lại từng kết quả, không trả số lượng toàn realm.

Tài khoản service, tài khoản đặc quyền, tài khoản đang có role ngoài policy và
tài khoản có membership nhóm được bảo vệ. Nhóm có thể mang quyền/thuộc tính kế
thừa; phiên bản đầu giữ các tài khoản đó ở chế độ quản trị nền tảng. Tài khoản
mới được tạo ở trạng thái khóa, bỏ membership mặc định trước khi gán role và mở
khóa. Nếu khởi tạo chưa xong, tài khoản vẫn khóa để quản trị nền tảng đối soát.
Không xóa/chuyển tenant hoặc sửa nhóm của người dùng qua facade.
Tên đăng nhập được chuẩn hóa chữ thường theo Keycloak; tiền tố `service-account-`
được giữ riêng cho tài khoản kỹ thuật, không thể đăng ký qua facade.

## API

| API Gateway | Tác dụng |
| --- | --- |
| `GET /api/identity/policy` | Role, nhãn và thuộc tính có thể quản lý trong tenant |
| `GET /api/identity/users?search=&first=0&limit=20` | Tìm và phân trang trong tenant |
| `GET /api/identity/users/{id}` | Chi tiết tài khoản thuộc tenant |
| `POST /api/identity/users` | Tạo tài khoản, role ban đầu, yêu cầu tự đặt mật khẩu |
| `PUT /api/identity/users/{id}` | Sửa họ tên, email và thuộc tính được cho phép |
| `PUT /api/identity/users/{id}/roles` | Gán/thu hồi một role qua `{role, assigned}` |
| `PUT /api/identity/users/{id}/enabled` | Khóa/mở khóa; khóa cũng thu hồi phiên tại Keycloak |
| `POST /api/identity/users/{id}/password-reset` | Gửi email yêu cầu người dùng tự đặt mật khẩu |
| `GET /api/identity/audit?before=&limit=30` | Lịch sử quản trị thuộc tenant |

SMTP phải được quản trị nền tảng cấu hình ở Keycloak để gửi email. Core không
trả mật khẩu hoặc link đặt mật khẩu cho tenant admin. Nếu SMTP lỗi, thao tác gửi
email trả lỗi; tài khoản vẫn tồn tại và có thể thử gửi lại sau khi sửa SMTP.

## Audit và giới hạn nhất quán

Các thao tác ghi lưu sự kiện `requested` trước khi gọi Keycloak và
`completed`/`failed` sau đó, kèm operation ID trong audit chain của Data. Không
ghi mật khẩu/token/email body. API lịch sử chỉ trả sự kiện `identity.user` cùng
tenant; việc đọc danh sách không tạo một sự kiện audit nghiệp vụ cho từng user.

Keycloak và PostgreSQL audit là hai hệ thống riêng, không có transaction phân tán.
Lỗi giữa chừng có thể để lại intent chưa hoàn tất hoặc một phần thao tác đã áp
dụng; quản trị viên cần làm mới và đối soát theo operation ID, không coi `failed`
là bảo đảm đã rollback mọi thay đổi. Đây không phải kho WORM.

Sau khi vai trò/tenant quản trị viên bị thu hồi, yêu cầu kế tiếp vào facade bị
từ chối nhờ kiểm tra trực tiếp. Đối với API ứng dụng khác, access token JWT đã phát hành vẫn có thể
hợp lệ đến hết TTL; logout thu hồi phiên/refresh token, không hủy mật mã JWT cũ.

## Kiểm thử lại

```powershell
python -m pytest -q
docker compose --env-file .env.example -p identity-admin-test -f compose.yaml -f compose.pnp-test.yaml -f compose.identity-test.yaml up --build -d
python scripts/smoke_identity_admin.py
docker compose --env-file .env.example -p identity-admin-test -f compose.yaml -f compose.pnp-test.yaml -f compose.identity-test.yaml down --volumes
```

Compose test dùng secret cố định chỉ cho fixture, hai tenant, tài khoản ngẫu nhiên
và SMTP sink nội bộ không relay email. Smoke kiểm tra Keycloak thật: service
credential, truy cập chéo tenant bằng ID, gán role trái phép, khóa/mở khóa, thu hồi
quyền với JWT cũ, email đặt mật khẩu và audit. Không chạy fixture vào production.

UI có các bài kiểm thử `tests/tenant-users.spec.ts`, bao gồm tạo tài khoản, gán
role, khóa, gửi email, tài khoản chỉ đọc, route guard và chiều rộng mobile.
