<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP -->
<!-- SPDX-License-Identifier: Apache-2.0 -->
# Ví dụ sử dụng DX-OS Core

Các ví dụ là ứng dụng/gói tiêu thụ API công khai của Core. Core khởi động độc lập;
không nhập mã nghiệp vụ trong `examples/` vào dịch vụ nền tảng.

| Ví dụ | Nội dung | Hướng dẫn |
| --- | --- | --- |
| ProcureFlow | Đề nghị mua sắm → kiểm tra ngân sách → phê duyệt → mua hàng → nghiệm thu | [Chạy và kiểm thử](procureflow/README.md) |

ProcureFlow gồm gói khai báo và portal riêng. Portal dựng biểu mẫu từ schema của
gói nhưng vẫn có phần hiển thị dành cho mua sắm; đây chưa phải portal tự dựng mọi
nghiệp vụ bất kỳ. Cài/tắt gói không cần sửa mã hoặc khởi động lại Core.
