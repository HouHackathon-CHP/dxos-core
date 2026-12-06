<!-- Copyright 2026 HouHackathon-CHP

 Licensed under the Apache License, Version 2.0 (the "License");
 you may not use this file except in compliance with the License.
 You may obtain a copy of the License at

     http://www.apache.org/licenses/LICENSE-2.0

 Unless required by applicable law or agreed to in writing, software
 distributed under the License is distributed on an "AS IS" BASIS,
 WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 See the License for the specific language governing permissions and
 limitations under the License. -->
# Hướng dẫn sử dụng git-cliff

Tệp `CHANGELOG.md` của dự án được cấu hình tự động hóa bằng **[git-cliff](https://git-cliff.org)** thông qua tệp `cliff.toml` và GitHub Actions workflow `.github/workflows/changelog.yml`.

## 1. Tự động cập nhật trên GitHub
Mỗi khi có commit hoặc Pull Request được merge vào nhánh `main` (hoặc tạo tag phiên bản mới), workflow `.github/workflows/changelog.yml` sẽ tự động chạy `git-cliff` và cập nhật `CHANGELOG.md`.

## 2. Chạy thủ công trên máy cá nhân (tùy chọn)

Cài đặt `git-cliff`:
```powershell
winget install orhun.git-cliff
```

Sinh lại `CHANGELOG.md`:
```powershell
git-cliff -o CHANGELOG.md
```

Sinh changelog cho một tag phát hành mới (ví dụ `1.0.1`):
```powershell
git-cliff --tag 1.0.1 -o CHANGELOG.md
```
