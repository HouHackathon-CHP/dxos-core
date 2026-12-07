<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->
# Security Policy

## Supported Versions

Chúng tôi duy trì và cập nhật bảo mật cho phiên bản phát hành chính thức của **DX-OS Core** (`dxos-core`). Các bản thử nghiệm hoặc cấu hình phát triển cục bộ (`localhost`) không được khuyến nghị mở trực tiếp ra Internet công cộng.

| Version | Supported |
| --- | --- |
| 1.0.x | Supported |
| < 1.0 | Not supported |

## Reporting a Vulnerability

Nếu bạn phát hiện lỗ hổng bảo mật liên quan đến xác thực OIDC/JWT, API Gateway, phân tách `tenant_id` / `unit_id`, hoặc lưu trữ dữ liệu/tệp tin trong **DX-OS Core**, vui lòng không công khai chi tiết khai thác trên Issue công cộng mà thông báo riêng cho nhóm phát triển qua:

- **GitHub Security Advisories**: Sử dụng tính năng *Report a vulnerability* tại tab **Security** của repository.
- **Email**: hotro@opencity.id.vn

### Quy trình xử lý

1. Xác nhận đã tiếp nhận báo cáo trong vòng **48 giờ**.
2. Phân tích và đánh giá mức độ nghiêm trọng trong vòng **7 ngày**.
3. Triển khai bản vá trong vòng **14 ngày** (hoặc sớm hơn đối với lỗi nghiêm trọng) và phản hồi kết quả tới người báo cáo.

Chúng tôi đánh giá cao sự hợp tác của cộng đồng trong việc giúp hệ sinh thái **OpenCity & DX-OS** an toàn và minh bạch hơn.
