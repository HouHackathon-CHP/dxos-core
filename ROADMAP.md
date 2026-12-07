<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->

# Lộ trình / Roadmap

Lộ trình có thể thay đổi theo góp ý của cộng đồng. Mở [issue đề xuất tính năng](https://github.com/HouHackathon-CHP/dxos-core/issues/new/choose) để thảo luận.

## Đã hoàn thành (1.x)

- Lõi headless: Keycloak SSO, API Gateway `RS256`, Data Service đa tenant có lịch sử, SeaweedFS S3, Workflow Engine BPMN Flowable và JSON legacy; gói model/form/role theo tenant, UI `/apps` ở frontend.
- OpenCity: phản ánh hiện trường có điều phối theo đơn vị, xe buýt, chất lượng không khí, y tế, giáo dục, du lịch, đỗ xe, bản đồ xã/phường.
- AI chạy CPU, giấy phép mở: Multilingual E5, PhoWhisper, VieNeu-TTS.
- Web và Android cho công dân; triển khai tự động theo release.
- Tuân thủ REUSE/SPDX ở mọi repo, SBOM trong CI, dựng toàn bộ bằng một lệnh.

## Tiếp theo (2.0)

- [ ] Xuất bản image container lên GHCR kèm chữ ký và SBOM, để dựng hệ thống không cần build.
- [ ] Mở rộng test Android và đưa full-stack/browser tests vào CI; Vitest và Playwright cho Web đã có.
- [ ] Thay SQLite của backend bằng PostgreSQL dùng chung để chạy nhiều bản sao.
- [ ] Giới hạn tần suất và tăng cường bảo vệ biên mạng; ClamAV đã quét ở Data trước storage và backend preflight.
- [ ] Lập lịch backup và diễn tập khôi phục định kỳ; CLI backup/restore drill đã có cho PostgreSQL, SeaweedFS và SQLite ứng dụng.
- [ ] Thông báo đẩy dùng giải pháp mở (UnifiedPush/ntfy) thay cho hộp thư trong ứng dụng.

## Xa hơn

- [ ] Biểu đồ Helm để triển khai trên Kubernetes.
- [ ] Bộ công cụ cho tỉnh/thành khác: mẫu tenant, dữ liệu địa giới và danh mục dịch vụ có thể cấu hình.
- [ ] Liên thông dữ liệu mở theo chuẩn OGC API và DCAT.

## Mở rộng nền tảng

- [ ] SDK, hợp đồng tích hợp và vòng đời đăng ký ứng dụng có backend riêng.
- [ ] Connector sự kiện/tác vụ ngoài core với xác thực, retry và idempotency.
- [ ] Phân tách hot/cold data, IT/OT, quản trị phả hệ và nhật ký chống sửa bằng mật mã.
- [ ] RAG có căn cứ và kiểm soát quyền/tenant.
