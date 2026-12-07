<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->

# Quản trị dự án / Governance

## Vai trò

- **Người đóng góp (Contributor):** bất kỳ ai gửi issue, Pull Request, tài liệu hoặc góp ý.
- **Người duy trì (Maintainer):** có quyền duyệt và merge. Danh sách ở [MAINTAINERS.md](MAINTAINERS.md).

Người đóng góp thường xuyên, có ít nhất 5 Pull Request được merge và hiểu kiến trúc, có thể được đề cử làm maintainer. Maintainer hiện tại biểu quyết; cần đa số đồng ý.

## Ra quyết định

- Thay đổi thông thường: một maintainer duyệt và CI xanh là đủ để merge.
- Thay đổi kiến trúc, API công khai hoặc giấy phép: mở issue thảo luận ít nhất 3 ngày, cần hai maintainer đồng ý.
- Khi không đạt đồng thuận, maintainer biểu quyết theo đa số.

## Quy tắc chung

- Mọi thay đổi đi qua Pull Request, kể cả của maintainer.
- Mã mới phải có header SPDX, test phù hợp và qua `reuse lint`.
- Phụ thuộc mới phải có giấy phép tương thích Apache-2.0 và được ghi trong `NOTICE` hoặc `docs/license-audit.md`.
- Ứng xử theo [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Lỗ hổng bảo mật báo riêng theo [SECURITY.md](SECURITY.md).

## Phát hành

Phiên bản theo [SemVer](https://semver.org/). `CHANGELOG.md` sinh tự động từ Conventional Commits bằng git-cliff. Tag cùng tên được tạo đồng thời ở các repo lõi, backend, AI và frontend.
