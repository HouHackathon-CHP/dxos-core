<!-- SPDX-FileCopyrightText: 2026 HouHackathon-CHP
     SPDX-License-Identifier: Apache-2.0 -->

# Lộ trình / Roadmap

Lộ trình có thể thay đổi theo góp ý của cộng đồng. Mở [issue đề xuất tính năng](https://github.com/HouHackathon-CHP/dxos-core/issues/new/choose) để thảo luận.

## Đã hoàn thành (1.x)

- Lõi headless: Keycloak SSO, API Gateway `RS256`, Data Service đa tenant có lịch sử, SeaweedFS S3, Workflow Engine theo JSON.
- OpenCity: phản ánh hiện trường có điều phối theo đơn vị, xe buýt, chất lượng không khí, y tế, giáo dục, du lịch, đỗ xe, bản đồ xã/phường.
- AI chạy CPU, giấy phép mở: Multilingual E5, PhoWhisper, VieNeu-TTS.
- Web và Android cho công dân; triển khai tự động theo release.
- Tuân thủ REUSE/SPDX ở mọi repo, SBOM trong CI, dựng toàn bộ bằng một lệnh.

## Tiếp theo (2.0)

- [ ] Xuất bản image container lên GHCR kèm chữ ký và SBOM, để dựng hệ thống không cần build.
- [ ] Mở rộng test: unit test web (Vitest), Android (JUnit), test tích hợp toàn hệ thống trong CI.
- [ ] Thay SQLite của backend bằng PostgreSQL dùng chung để chạy nhiều bản sao.
- [ ] Giới hạn tần suất (rate limiting) và quét mã độc tệp tải lên tại Gateway.
- [ ] Sao lưu và khôi phục tự động cho PostgreSQL và SeaweedFS.
- [ ] Thông báo đẩy dùng giải pháp mở (UnifiedPush/ntfy) thay cho hộp thư trong ứng dụng.

## Xa hơn

- [ ] Biểu đồ Helm để triển khai trên Kubernetes.
- [ ] Bộ công cụ cho tỉnh/thành khác: mẫu tenant, dữ liệu địa giới và danh mục dịch vụ có thể cấu hình.
- [ ] Liên thông dữ liệu mở theo chuẩn OGC API và DCAT.
