# Nhật ký thay đổi

Tất cả các thay đổi đáng chú ý của dự án này sẽ được ghi lại trong file này.

Định dạng dựa trên [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
và dự án này tuân thủ [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Chưa phát hành

### Tài liệu kiến trúc runtime

- Đồng bộ mô hình core headless, gói khai báo tùy chọn và ứng dụng chuyên ngành có code riêng; mô tả BPMN, quét tệp, giao diện gói, kiểm thử và giới hạn hiện tại.

### Đã thêm

- Phản ánh OpenCity mới chạy BPMN sau API tương thích, timer theo hạn phân công,
  ClamAV chặn file trước storage, đối soát process start qua business key duy nhất.
- Giao diện ứng dụng nghiệp vụ trong frontend, stack tích hợp và kiểm thử browser.
- Backup/restore drill độc lập, kiểm tra checksum và đóng gói source release/SBOM.

- Flowable 7.2.0 thực thi gói BPMN 2.0, task song song, nhánh quyết định,
  timer leo thang, delegate/resolve và lưu process trên PostgreSQL.
- Gói mẫu `equipment-repair-bpmn`, `leave-request-bpmn`, smoke test engine thật;
  giữ engine JSON cho API và các hồ sơ cũ.

- Runtime gói nghiệp vụ `dxos.bizapp.v1`: model/form/workflow khai báo, cài theo
  tenant, revision bất biến, vô hiệu hóa và API hồ sơ `/api/apps`.
- Hai gói mẫu sửa thiết bị và xin nghỉ phép; CLI, kiểm thử và Docker stack riêng.
- Quy tắc transition `different_from_starter` để chặn người tạo tự duyệt.

### Đã sửa

- Thêm `httpx>=0.27.0` vào `insight/requirements.txt` và bật `allow_headers=["*"]` trong Gateway `CORSMiddleware`.
- Mở public GET route cho `docs`, `redoc` và `openapi.json` trên Gateway để truy cập Swagger UI.

## [1.0.0] - 2026-11-27

### Đã thêm

- Configure citizen self-registration in Keycloak - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [80ca1f9](https://github.com/HouHackathon-CHP/dxos-core/commit/80ca1f9fa2232c32637389236d09170965af90d8)
- Configure citizen self-registration in Keycloak - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [4c8cb31](https://github.com/HouHackathon-CHP/dxos-core/commit/4c8cb3168ff8352e746a2aa92800460a04baea74)
- Keep civic AI outside DX-OS core - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [69a8ad1](https://github.com/HouHackathon-CHP/dxos-core/commit/69a8ad1325ca5783b876c50201caf89644e935d7)
- Allow configured anonymous GET routes through gateway - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [91d42cd](https://github.com/HouHackathon-CHP/dxos-core/commit/91d42cdb255a03ac68a4f0ab21953e290067cb17)
- Add internal insight service for text triage - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [568f7da](https://github.com/HouHackathon-CHP/dxos-core/commit/568f7da6e3b88d8ff30e22abfc405c8756cca679)
- Add OpenCity report dispatcher role - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [aad3810](https://github.com/HouHackathon-CHP/dxos-core/commit/aad3810e8b562dc0c52c1ad8ea36c08cdc05ba01)
- Forward verified unit scope to application APIs - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [f5801fa](https://github.com/HouHackathon-CHP/dxos-core/commit/f5801fa2911e972013e9ceae5e7b716193f56e6f)
- Restrict browser clients to application APIs - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [65d3f60](https://github.com/HouHackathon-CHP/dxos-core/commit/65d3f604d00bc407f89f5a133a73f9970953f160)
- Add native OIDC client for OpenCity mobile - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [064d837](https://github.com/HouHackathon-CHP/dxos-core/commit/064d837a8123f8efcb697e10129216a18ba94b27)
- Allow domain API upstreams and add source license notices - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [2bdfd79](https://github.com/HouHackathon-CHP/dxos-core/commit/2bdfd798760b840453e1ebfae879e5c2e7b917b9)
- Track structured record change history - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [f69f4ea](https://github.com/HouHackathon-CHP/dxos-core/commit/f69f4eaaa70b6973182498cb2ac6eccd845a2e1e)
- Prepare browser OIDC client with PKCE and scoped CORS - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [6e1cebc](https://github.com/HouHackathon-CHP/dxos-core/commit/6e1cebc058d554e09f20b266ac65f2aa8412d48d)
- Bootstrap headless DX-OS core - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [aa3f25a](https://github.com/HouHackathon-CHP/dxos-core/commit/aa3f25aa239a5b87d5f20d58057f3b560c60344b)

### Kiểm thử

- Run full Compose smoke test in CI - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [0ceaddc](https://github.com/HouHackathon-CHP/dxos-core/commit/0ceaddc771ec291740695a93d6bec898e685f2da)
- Expand tenant isolation smoke checks and update CI actions - Chien Tran ([@blueMonkey23](https://github.com/blueMonkey23)) in [43dafc9](https://github.com/HouHackathon-CHP/dxos-core/commit/43dafc95c53b38362a558ac34c8fc6c121f4d133)

### Bảo trì
- **compliance**: REUSE/SPDX headers, community templates, one-command stack and core tests - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [7575555](https://github.com/HouHackathon-CHP/dxos-core/commit/75755555c45d16c3cca8795a1d31fdd014f9e457)

### Các thay đổi khác
- Merge pull request #24 from HouHackathon-CHP/dev - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [5e61f15](https://github.com/HouHackathon-CHP/dxos-core/commit/5e61f15d923cd550038f69bd1763f7d302a50cae)
- Merge remote-tracking branch 'origin/main' into feature/core-plug-and-play - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [0f8c6f1](https://github.com/HouHackathon-CHP/dxos-core/commit/0f8c6f13ac9e492617caecc6b53f03a060ed2bf4)

### Tài liệu
- **changelog**: update CHANGELOG.md [skip ci] - github-actions[bot] in [b142dd6](https://github.com/HouHackathon-CHP/dxos-core/commit/b142dd64d7991be5d9952500cb828d8f4a1c4ef8)
- **changelog**: update CHANGELOG.md [skip ci] - github-actions[bot] in [78ee281](https://github.com/HouHackathon-CHP/dxos-core/commit/78ee2813e5f8369ed486d3afa7bbdc0cc87acdf2)

### Đã sửa
- **test**: reconcile upstream service fixtures and REUSE metadata - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [59769ac](https://github.com/HouHackathon-CHP/dxos-core/commit/59769ac9498aa5c78eeabeb8d55623b58e8b045d)

### Đã thêm
- **core**: add plug-and-play BPMN runtime and secure file handling - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [15369bf](https://github.com/HouHackathon-CHP/dxos-core/commit/15369bf41c7e2f84fe1fd8e8a2902f286544b990)
## [1.2.2] - 2026-12-06

### CI/CD
- **changelog**: only commit the changelog from branch runs - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [7fba673](https://github.com/HouHackathon-CHP/dxos-core/commit/7fba67360f9c87019a8cbbf8558e7cdd8a37cd2e)
## [1.2.0] - 2026-12-06

### Tài liệu
- **changelog**: update CHANGELOG.md [skip ci] - github-actions[bot] in [8ebc79a](https://github.com/HouHackathon-CHP/dxos-core/commit/8ebc79a20b16da66b03b97b2083fa5b48447d952)
## [1.2.1] - 2026-12-06

### Bảo trì
- **brand**: thiết kế logo - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [eb96ba8](https://github.com/HouHackathon-CHP/dxos-core/commit/eb96ba8fb455f3c88feb94e8a14463c5fbc2d7cb)
- **license**: add license - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [e00b2b2](https://github.com/HouHackathon-CHP/dxos-core/commit/e00b2b203c64297b4593ed2a09b6bff1ddb74ea5)

### Các thay đổi khác
- Merge pull request #8 from HouHackathon-CHP/dev - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [555b595](https://github.com/HouHackathon-CHP/dxos-core/commit/555b595117cc09563d60f8663c2236342ac30192)

### Tài liệu
- **legal**: add Apache-2.0 NOTICE file - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [8c785aa](https://github.com/HouHackathon-CHP/dxos-core/commit/8c785aafa91637cedb8a1978c27028c0c566deb2)
- **readme**: xử lý conflict và chuẩn hóa hướng dẫn smoke test, đăng ký Keycloak - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [0299165](https://github.com/HouHackathon-CHP/dxos-core/commit/02991653d7595fc501dfa0ee022da9376676f366)

### Đã sửa
- fixed test core - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [72ddb4a](https://github.com/HouHackathon-CHP/dxos-core/commit/72ddb4a95a6acc84c13bb31bd30734a929e31556)
- **gateway**: cho phép CORS headers, dotted public routes, và thêm docs - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [3be013f](https://github.com/HouHackathon-CHP/dxos-core/commit/3be013ff3c40c7df2a1d39ed2c26fa9dcfccc013)
## [1.1.0] - 2026-11-25

### Các thay đổi khác
- Merge pull request #6 from HouHackathon-CHP/dev - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [73af7cd](https://github.com/HouHackathon-CHP/dxos-core/commit/73af7cd650835da742c376f05ec2b99de9896170)
- Merge pull request #7 from HouHackathon-CHP/feature/citizen-registration - Nguyễn Hà Phương ([@ourstorycomic](https://github.com/ourstorycomic)) in [69e3953](https://github.com/HouHackathon-CHP/dxos-core/commit/69e39533610e57f26fe320f87f4426aa0e8280c9)
- Configure citizen self-registration in Keycloak - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [80ca1f9](https://github.com/HouHackathon-CHP/dxos-core/commit/80ca1f9fa2232c32637389236d09170965af90d8)
- Configure citizen self-registration in Keycloak - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [4c8cb31](https://github.com/HouHackathon-CHP/dxos-core/commit/4c8cb3168ff8352e746a2aa92800460a04baea74)
- Keep civic AI outside DX-OS core - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [69a8ad1](https://github.com/HouHackathon-CHP/dxos-core/commit/69a8ad1325ca5783b876c50201caf89644e935d7)
- Merge pull request #5 from HouHackathon-CHP/dev - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [4a55495](https://github.com/HouHackathon-CHP/dxos-core/commit/4a55495b09834e4602fb136f779706070c41882c)
- Document per-role demo credentials in core env - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [ace8408](https://github.com/HouHackathon-CHP/dxos-core/commit/ace8408b85a93a6e14c9d41697bed2e9a4ffa9cb)
- Document optional WAQI token in core env example - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [25c3ab5](https://github.com/HouHackathon-CHP/dxos-core/commit/25c3ab5d775fe66db9eab22525f5fdce1faf611d)
- Allow configured anonymous GET routes through gateway - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [91d42cd](https://github.com/HouHackathon-CHP/dxos-core/commit/91d42cdb255a03ac68a4f0ab21953e290067cb17)
- Merge pull request #2 from HouHackathon-CHP/dev - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [726d94c](https://github.com/HouHackathon-CHP/dxos-core/commit/726d94cc4f560117411c60990dea2c2626daf10d)
- Merge pull request #1 from HouHackathon-CHP/dev - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [049a484](https://github.com/HouHackathon-CHP/dxos-core/commit/049a484cb2a929d248d8216866e0fb3014181b03)
- Ignore unseen words in insight ranking - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [149cc82](https://github.com/HouHackathon-CHP/dxos-core/commit/149cc82f1a1db04244400c39a2d9f9f77d2ab691)
- Add internal insight service for text triage - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [568f7da](https://github.com/HouHackathon-CHP/dxos-core/commit/568f7da6e3b88d8ff30e22abfc405c8756cca679)
- Add OpenCity report dispatcher role - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [aad3810](https://github.com/HouHackathon-CHP/dxos-core/commit/aad3810e8b562dc0c52c1ad8ea36c08cdc05ba01)
- Forward verified unit scope to application APIs - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [f5801fa](https://github.com/HouHackathon-CHP/dxos-core/commit/f5801fa2911e972013e9ceae5e7b716193f56e6f)
- Restrict browser clients to application APIs - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [65d3f60](https://github.com/HouHackathon-CHP/dxos-core/commit/65d3f604d00bc407f89f5a133a73f9970953f160)
- Add native OIDC client for OpenCity mobile - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [064d837](https://github.com/HouHackathon-CHP/dxos-core/commit/064d837a8123f8efcb697e10129216a18ba94b27)
- Update OpenCity backend integration references - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [c70ffc0](https://github.com/HouHackathon-CHP/dxos-core/commit/c70ffc0348bd87f14fe1f6ecd6f21e10fe7f4b14)
- Allow domain API upstreams and add source license notices - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [2bdfd79](https://github.com/HouHackathon-CHP/dxos-core/commit/2bdfd798760b840453e1ebfae879e5c2e7b917b9)
- Track structured record change history - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [f69f4ea](https://github.com/HouHackathon-CHP/dxos-core/commit/f69f4eaaa70b6973182498cb2ac6eccd845a2e1e)
- Prepare browser OIDC client with PKCE and scoped CORS - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [6e1cebc](https://github.com/HouHackathon-CHP/dxos-core/commit/6e1cebc058d554e09f20b266ac65f2aa8412d48d)
- Pin scanned container digests and record SBOM limits - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [fb97688](https://github.com/HouHackathon-CHP/dxos-core/commit/fb976884e255e6b4e32952e4f98b30988afc8183)
- Run full Compose smoke test in CI - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [0ceaddc](https://github.com/HouHackathon-CHP/dxos-core/commit/0ceaddc771ec291740695a93d6bec898e685f2da)
- Gate direct Python dependency updates on license review - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [a31a9dd](https://github.com/HouHackathon-CHP/dxos-core/commit/a31a9dda8ec08e5188f6faa43817e198e83d2cbd)
- Expand tenant isolation smoke checks and update CI actions - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [43dafc9](https://github.com/HouHackathon-CHP/dxos-core/commit/43dafc95c53b38362a558ac34c8fc6c121f4d133)
- Enforce tenant claims and document OSI license audit - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [74a9da2](https://github.com/HouHackathon-CHP/dxos-core/commit/74a9da2ce30a1c02168af7fe972db15a5b7c244d)
- Bootstrap headless DX-OS core - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [aa3f25a](https://github.com/HouHackathon-CHP/dxos-core/commit/aa3f25aa239a5b87d5f20d58057f3b560c60344b)

### Tài liệu
- update OpenCity setup and feature guides - Trần Trọng Chiến ([@blueMonkey23](https://github.com/blueMonkey23)) in [9da52dc](https://github.com/HouHackathon-CHP/dxos-core/commit/9da52dc85c884c39dcf0b8502e820dc0408ad982)
---
*Changelog được tạo tự động bởi [git-cliff](https://git-cliff.org). Xem hướng dẫn tại [docs/GIT_CLIFF_GUIDE.md](docs/GIT_CLIFF_GUIDE.md)*
