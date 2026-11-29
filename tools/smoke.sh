#!/usr/bin/env bash
# Быстрая проверка живого сервиса: перевод, детект, ошибки.
B=${1:-http://127.0.0.1:8790}
j() { python3 -c 'import sys,json; d=json.load(sys.stdin); print(json.dumps(d, ensure_ascii=False, indent=1)[:1500])'; }
post() { curl -s -X POST "$B$1" -H 'Content-Type: application/json' -H "Accept-Language: ${3:-ru}" -d "$2"; }
echo "== health"; curl -s $B/v1/health | j
echo "== SMS 1"; post /v1/translate '{"text":"[TB] Quý khách có 802 điểm Viettel++ sẽ hết hạn vào ngày 30/11/2026. Để đổi điểm lấy các ưu đãi hấp dẫn, vui lòng truy cập https://viettel.vn/tammi/vtplus .\nChi tiết liên hệ 198 (0đ). Trân trọng.","target":"ru","hints":["vi","ru"]}' | j
echo "== SMS 2"; post /v1/translate '{"text":"[TB] Nhằm kích cầu tiêu dùng trong nước, Bộ Công Thương phát động Chương trình khuyến mại tập trung quốc gia lần 2 năm 2026 từ ngày 01/12/2026 - 05/01/2027, doanh nghiệp sẽ thực hiện khuyến mại với hạn mức có thể lên đến 100%. Chi tiết https://kmttqg.vietrade.gov.vn ."}' | j
echo "== без диакритики"; post /v1/translate '{"texts":["Ma OTP cua ban la 482913. Khong chia se ma nay voi bat ky ai.","Don hang cua ban dang duoc giao, vui long giu dien thoai."]}' | j
echo "== русский (не переводится)"; post /v1/translate '{"text":"Ваш код 1234"}' | j
echo "== GET + en"; curl -s "$B/v1/translate?q=Hello%2C%20your%20parcel%20has%20arrived&target=ru" | j
echo "== detect"; curl -s "$B/v1/detect?q=Ban%20da%20nhan%20duoc%20500000%20VND&ui=ru" | j
echo "== ошибки"; post /v1/translate '{"text":"x","target":"zz"}' | j; post /v1/translate '{}' en | j; curl -s -X POST "$B/v1/translate" -H 'X-API-Key: bad' -d '{"text":"a"}' -H 'Content-Type: application/json' | j
echo "== languages"; curl -s "$B/v1/languages?ui=ru" | python3 -c 'import sys,json; d=json.load(sys.stdin); print(len(d["sources"]), "src;", [x for x in d["sources"] if x["code"] in ("vi","ru","th")])'
