# ProcureFlow — Đề nghị mua sắm nội bộ

Nghiệp vụ độc lập minh họa Plug & Play của DX-OS: cài gói → tạo đề nghị → kiểm tra
ngân sách → phê duyệt → mua hàng → nghiệm thu. Gói và giao diện nằm trong ví dụ này;
Core thực thi dữ liệu, quyền và BPMN. Không cần OpenCity backend, frontend, mobile,
AI hay dữ liệu AQI. Không bổ sung route nghiệp vụ mua sắm vào mã Core.

## Cấu trúc

```text
package/       Manifest, biểu mẫu, role và quy trình BPMN
web/           Giao diện riêng của ProcureFlow, gọi trực tiếp API Core
scripts/       Build gói, tạo tài khoản demo, cài/tắt gói, kiểm thử toàn luồng
tests/         Kiểm tra hợp đồng Core và UI
```

Không có backend nghiệp vụ hay DB riêng. Dữ liệu đề nghị thuộc tenant được lưu ở
Workflow của Core. Portal dùng OAuth Authorization Code + PKCE qua client nền tảng
`dxos-web`; CLI kiểm thử dùng `dxos-cli`. Đây là các client dùng chung của Core,
không phụ thuộc backend nghiệp vụ OpenCity. Khi cùng trỏ tới realm Core mà OpenCity
sử dụng, hai giao diện dùng chung tài khoản và phiên SSO. Thư viện OIDC tự gia hạn
access token, khôi phục phiên khi trở lại tab; token lưu
trong sessionStorage của portal và không chứa trong gói nghiệp vụ.

## Chạy độc lập ở máy

Yêu cầu: Docker Desktop, Compose 2.24.4+, Node.js 22+, Python 3.12+.
Ví dụ nằm tại `examples/procureflow/` trong repo `dxos-core`. Chỉ cần clone Core;
CI kiểm thử gói trên chính mã Core trong cùng checkout.

Trong repo Core, tạo `.env` từ `.env.example` nếu chưa có và chạy riêng Core:

```powershell
cd D:/MNM2026/dxos-core
docker compose up --build -d
```

Từ thư mục Core, mở một terminal khác cho portal:

```powershell
cd D:/MNM2026/dxos-core/examples/procureflow
python scripts/demo.py setup
python scripts/demo.py install
npm ci
npm run dev
```

Mở **http://localhost:3000**. Dừng web khác đang chiếm cổng 3000 trước khi chạy
portal này. Cổng/origin mặc định đã nằm trong cấu hình client/CORS dùng chung của
Core; không cần sửa Gateway để thêm route mua sắm. Nếu chọn origin khác, quản trị
viên phải cấu hình redirect URI và CORS tương ứng.

`setup` mặc định đọc `.env` ở gốc Core (`../../.env`); dùng `--core-env` nếu
muốn chọn tệp khác. Lệnh chỉ tạo/cập nhật các tài khoản demo có tiền tố `procure-demo-`, role mua
sắm và thuộc tính tenant qua API Keycloak. Mật khẩu ngẫu nhiên lưu trong
`.demo-accounts.env` (đã gitignore), không in ra terminal. Đọc file này để đăng nhập.
Tài khoản OUTSIDER dùng tenant khác để kiểm thử cách ly; không dùng nó xử lý hồ sơ.

| Tài khoản | Vai trò | Thao tác |
| --- | --- | --- |
| ADMIN | admin trong tenant | Cài/tắt gói, xem hồ sơ, xuất và kiểm chứng lịch sử |
| REQUESTER | purchase_requester | Lập đề nghị, xem hồ sơ của mình |
| FINANCE | purchase_finance | Thông qua/từ chối ngân sách |
| APPROVER | purchase_approver | Phê duyệt, nghiệm thu, xử lý quá hạn |
| BUYER | purchase_buyer | Cập nhật nhà cung cấp/kết quả giao nhận, xác nhận mua |

Đăng xuất rồi đăng nhập vai trò kế tiếp để đi hết quy trình. Quyền thực thi và
chống người tạo tự duyệt được Core kiểm tra ở API; ẩn nút chỉ là trải nghiệm UI.
Ngân sách dùng khoảng giá trị khai báo và số lượng dùng lựa chọn cố định để Core
kiểm tra hợp lệ; gói minh họa không thực hiện thanh toán hay hạch toán kế toán.

## Kịch bản chứng minh Plug & Play

1. Dùng admin cài gói trong portal hoặc `python scripts/demo.py install`.
2. Requester lập đề nghị; Finance thông qua ngân sách; Approver phê duyệt; Buyer
   cập nhật giao nhận và xác nhận mua; Approver nghiệm thu.
3. Finance/Approver có thể từ chối. Mua hàng quá 48 giờ đi vào nhánh quá hạn.
4. Admin **Vô hiệu hóa gói** hoặc `python scripts/demo.py disable`: tạo đề nghị mới
   bị chặn, hồ sơ cũ và lịch sử được giữ. Hồ sơ đang xử lý vẫn tiếp tục theo revision
   đã ghim; đây là gỡ kích hoạt, không xóa dữ liệu hay dừng mọi hồ sơ đang chạy.
5. Cài lại cùng gói để tạo được đề nghị mới. Không rebuild hoặc restart Core.
6. Admin chọn **Kiểm chứng & xuất lịch sử**, hoặc `python scripts/demo.py export`.

Đổi form/quy trình trong gói và tăng version để nâng cấp; hồ sơ cũ giữ revision
đã tạo. Gói cài qua `dxos.bizapp.v1` vào `/api/apps`, khác với manifest kết nối
`dxos.connection.v1` cho ứng dụng có backend riêng như OpenCity.

## Kiểm thử

```powershell
npm run build
npm run check:licenses
npx playwright install chromium
npm run test:ui
../../.venv/Scripts/python -m unittest discover -s tests -v
python scripts/smoke.py
```

Unit test đọc schema/validator thật của Core trong cùng repo (có thể đặt
`DXOS_CORE_SOURCE`). UI test dùng API mock và không tuyên bố thay kiểm thử bảo mật.
Smoke cần Core đang chạy, đã chạy `setup`; nó tạo hồ sơ demo và xuất lịch sử trong
tenant demo. Smoke thử cả nâng cấp revision với timer 5 giây rồi kích hoạt lại gói
1.0.0; hồ sơ của từng revision vẫn được giữ. Không chạy smoke vào tenant production.

Workflow [Verify ProcureFlow example](../../.github/workflows/procureflow.yml)
chỉ checkout repo Core: build UI, kiểm tra giấy phép, chạy gói thật với
Keycloak/Flowable/PostgreSQL/Parquet, kiểm tra vai trò, tenant, retry, nhánh từ chối,
disable/cài lại, revision, SLA và audit. CI so trạng thái Git của Core và thời điểm
khởi chạy container trước/sau vòng đời gói để chứng minh không sửa/restart Core.

## Triển khai lên server trường

Portal là trang tĩnh. Dùng một hostname HTTPS riêng cho mỗi môi trường, cùng
Gateway và Keycloak tương ứng. Job triển khai chỉ thay bản portal đang phục vụ.
Gói nghiệp vụ được cài bằng tài khoản quản trị có quyền trên tenant đích.

Trên máy chủ Linux, tạo một thư mục cho từng môi trường. Ví dụ bên dưới dùng
`/srv/dxos-procurement/staging`. Tài khoản SSH triển khai cần ghi được thư mục
này và máy chủ web cần đọc được cây `releases`. Cài `bash`, `tar` và `flock`
(gói `util-linux` trên Ubuntu).

Trong virtual host HTTPS của portal, cấu hình Nginx như sau. Dùng thư mục
`production` tương ứng cho hostname production.

```nginx
root /srv/dxos-procurement/staging/current;
index index.html;

location / {
    try_files $uri $uri/ /index.html;
    add_header Cache-Control "no-cache";
}

location /assets/ {
    try_files $uri =404;
    add_header Cache-Control "public, max-age=31536000, immutable";
}
```

Route dự phòng `/index.html` phục vụ cả `/auth/callback`. Trong Keycloak,
thêm đúng URL `https://<hostname>/auth/callback` vào Valid redirect URIs
của client `dxos-web`, thêm origin HTTPS tương ứng vào Web Origins và
Valid post logout redirect URIs. Khi Gateway khác origin với portal, thêm
origin đó vào `CORS_ORIGINS` của Gateway, giữ các origin đang dùng.

Trong repo GitHub `dxos-core`, dùng Environment `procurement-staging` và
`procurement-production` cho portal, tách với môi trường triển khai dịch vụ Core.

| Loại | Tên | Giá trị |
| --- | --- | --- |
| Variable | `DXOS_API_URL` | URL HTTPS gốc của Gateway |
| Variable | `DXOS_AUTHORITY` | URL issuer HTTPS của realm `dxos`, lấy từ trường `issuer` trong OpenID discovery |
| Variable | `SERVER_HOST`, `SERVER_PORT`, `SERVER_USER` | Đích SSH, mặc định cổng 22 |
| Variable | `PROCUREMENT_PUBLIC_BASE` | Đường dẫn portal, ví dụ `/procurement-staging/`, mặc định `/` |
| Variable | `PROCUREMENT_DEPLOY_ROOT` | Thư mục tuyệt đối đã tạo trên server |
| Secret | `SERVER_SSH_KEY` | Private key riêng cho tài khoản triển khai |
| Secret | `SERVER_KNOWN_HOSTS` | Bản ghi host key đã đối chiếu fingerprint qua kênh quản trị server |

URL Gateway và issuer không có dấu gạch chéo cuối. Runner GitHub cần kết nối
được tới cổng SSH. Nếu cổng chỉ mở trong mạng trường, dùng runner đã được
cấu hình trong mạng đó cho job triển khai.

Portal `/procurement-staging/` trên `opencity.id.vn` dùng **Core gốc**:
Gateway `https://opencity.id.vn`, issuer `https://opencity.id.vn/kc/realms/dxos`.
Workflow staging cố định hai địa chỉ này để không quay lại Keycloak/Gateway
staging riêng từ các variable cũ. Dữ liệu và quyền là của Core gốc, không phải
tenant thử nghiệm riêng. Production vẫn đọc hai variable tương ứng ở trên.
Đăng nhập OpenCity trước rồi mở portal sẽ khôi phục SSO; portal tự làm mới token.
Callback `/procurement-staging/auth/callback` phải được client `dxos-web` cho phép.
Thông tin commit và thời gian build nằm ở `licenses/build-info.json`.

API chỉ trả các gói mà vai trò hiện tại được phép truy cập. Vì vậy danh sách
rỗng có thể do thiếu quyền, không chứng minh gói chưa được cài. Portal phân biệt
trường hợp này với gói bị vô hiệu hóa và lỗi đọc trạng thái. Người lập đề nghị
cần `purchase_requester`; các bước còn lại dùng vai trò riêng, không tự cấp admin.

Push hoặc pull request chạy CI. Push vào `main` tự triển khai staging sau khi
CI đạt. Chạy tay bằng **Actions → Verify ProcureFlow example → Run workflow**;
chọn môi trường `staging` hoặc `production`. Production yêu cầu chọn tag.
Release Core không tự triển khai portal production.

Sau lần triển khai đầu, mở portal để thử đăng nhập và quay về callback, cài
gói qua tài khoản có quyền, rồi thử tạo đề nghị trong đúng tenant. Khi cần
quay lại bản trước, giữ các thư mục `releases` và đổi symlink `current` về
thư mục release đã xác minh trong lúc không có job triển khai.

## Giấy phép

Chuyển từ repo `HouHackathon-CHP/dxos-procurement`, commit
`433cf0cf59e13a8ff82e8f37375c6ba13a4ef7d5`. Lịch sử Git đầy đủ được sao lưu
trước khi xóa repo cũ. Gói vẫn có ID `procurement`, version `1.0.0`; hồ sơ và
revision trên Core không đổi khi di chuyển mã nguồn.

Mã nguồn và gói do đội viết: **Apache-2.0** ([LICENSE](LICENSE)). Thư viện trực tiếp:
[oidc-client-ts 3.5.0](https://github.com/authts/oidc-client-ts/tree/v3.5.0) Apache-2.0,
[Vite 6.4.5](https://github.com/vitejs/vite/tree/v6.4.5) MIT,
[Playwright](https://github.com/microsoft/playwright) Apache-2.0. Xem [NOTICE](NOTICE).
CI kiểm tra SPDX/REUSE và metadata giấy phép npm đã khóa trong `package-lock.json`;
đây không phải kiểm toán mọi tệp của browser hay image nền Core.

## Chạy trên Linux/macOS

Các lệnh Python/Node giống Windows. Trong phần kiểm thử, thay
`../../.venv/Scripts/python` bằng `../../.venv/bin/python` nếu dùng virtualenv.
