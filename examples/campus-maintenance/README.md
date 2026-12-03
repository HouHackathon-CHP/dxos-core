# Một lõi DX-OS cho hai quy trình

Người dân báo cống tắc cạnh công viên. Một sinh viên báo máy chiếu mất tín hiệu. Cả hai gửi hồ sơ qua cùng Gateway. Ca đô thị kết thúc khi cán bộ xử lý xong. Với máy chiếu, lần kiểm tra đầu thất bại nên kỹ thuật viên phải sửa lại. Thiết bị chỉ được đưa vào sử dụng sau khi kiểm tra đạt.

| Hồ sơ | Quy trình được chạy |
| --- | --- |
| Phản ánh đô thị | `submitted → triaged → assigned → resolved` |
| Bảo trì máy chiếu | `reported → repairing → testing → repairing → testing → back_in_service` |

[Cấu hình Compose](compose.yaml) gắn thêm [định nghĩa bảo trì](campus-maintenance.json) vào thư mục cấu hình của Workflow. Định nghĩa đô thị `report-handling` có sẵn trong image. CLI tạo hai hồ sơ riêng, nối từng hồ sơ với một phiên workflow qua `reference_id`, rồi đọc lại lịch sử từ Gateway.

## Chạy tại máy demo

Dùng Docker Compose và Python 3.10 trở lên. Chạy từ thư mục gốc `dxos-core`, sau khi tạo `.env` theo [hướng dẫn của lõi](../../README.md). Lệnh smoke khởi tạo ba tài khoản demo cục bộ và kiểm tra các dịch vụ.

```sh
docker compose -f compose.yaml -f examples/campus-maintenance/compose.yaml up -d --build
python scripts/smoke.py
python examples/campus-maintenance/demo.py
```

Mỗi lần chạy CLI tạo hai hồ sơ giả lập mới. Để lưu bằng chứng của một lượt chạy, dùng lệnh sau thay cho lệnh cuối.

```sh
python examples/campus-maintenance/demo.py > evidence.json
```

## Đọc bằng chứng

- Tìm `test_failed` trong `cases[1].timeline`. Sự kiện đưa máy chiếu từ `testing` về `repairing`. Lần `bench_test` kế tiếp mới dẫn tới `test_passed`. Mốc thời gian do dịch vụ Workflow ghi.
- Trong `access_checks_http`, tài khoản thuộc tenant khác nhận `404` khi đọc hồ sơ, đọc workflow và thực hiện thao tác đầu tiên. Người tạo hồ sơ cùng tenant nhận `403` cho thao tác đó. Cán bộ cùng tenant thực hiện được và người tạo đọc lại được toàn bộ lịch sử.
- JSON xuất ra chỉ chứa khóa workflow, mã HTTP và lịch sử gồm hành động, trạng thái trước/sau, thời điểm. CLI trả mã thoát khác 0 nếu một kết quả khác dự kiến.

## Phát lại tín hiệu cảm biến giả lập

Sau bước smoke, chạy một trong hai lệnh sau. Mỗi lệnh tạo một hồ sơ mới trong tenant demo. Lệnh đầu để hồ sơ chờ tiếp nhận. Với lệnh thứ hai, người trình diễn chọn `--accept` để tiếp nhận hồ sơ mới bằng tài khoản cán bộ.

```sh
python examples/campus-maintenance/sensor_replay.py
python examples/campus-maintenance/sensor_replay.py --accept
```

Ba mẫu nhiệt độ giả lập của máy chiếu DEMO-P01 lần lượt là 54, 63 và 72 °C. Mẫu đầu tiên đạt ngưỡng minh họa 70 °C tạo hồ sơ. JSON bằng chứng đọc lại nguồn, thời điểm, giá trị từng mẫu và ngưỡng từ hồ sơ đã lưu. Trường `observed_at` thuộc bộ dữ liệu giả lập, còn `timeline[].created_at` do máy chủ ghi khi chạy. Tài khoản gửi tín hiệu nhận HTTP 403 khi thử tiếp nhận. Trạng thái là `reported` trong lượt mặc định và `repairing` khi cán bộ chọn `--accept`.
