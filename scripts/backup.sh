#!/bin/sh
# بکاپ خودکار دیتابیس Postgres:
#  - یک بکاپ بلافاصله بعد از بالا اومدنِ سرویس (یعنی بعد از هر دیپلوی) و بعدش هر شب
#  - فایل‌ها به‌صورت shopdb_YYYY-MM-DD_HHMM.sql.gz توی BACKUP_DIR ذخیره میشن
#  - بکاپ‌های قدیمی‌تر از BACKUP_KEEP_DAYS روز خودکار پاک میشن
#  - BACKUP_ONCE=1 یعنی فقط یک بکاپ بگیر و خارج شو (برای بکاپِ دستی)
set -u

BACKUP_DIR="${BACKUP_DIR:-/backups}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
# زمان بکاپ شبانه به UTC (پیش‌فرض ۲۳:۳۰ UTC = ساعت ۳:۰۰ بامداد تهران)
HOUR="${BACKUP_HOUR_UTC:-23}"
MIN="${BACKUP_MINUTE_UTC:-30}"

mkdir -p "$BACKUP_DIR"

do_backup() {
    ts=$(date -u +%Y-%m-%d_%H%M)
    raw="$BACKUP_DIR/.shopdb_$ts.sql"
    tmp="$BACKUP_DIR/.shopdb_$ts.sql.gz"
    out="$BACKUP_DIR/shopdb_$ts.sql.gz"

    # اول توی فایل مخفی می‌نویسیم و آخرش rename می‌کنیم تا هیچ‌وقت فایل نیمه‌کاره دیده نشه
    if pg_dump -h "${PGHOST:-db}" -U "${PGUSER:-botuser}" -d "${PGDATABASE:-shopdb}" \
        --no-owner --clean --if-exists -f "$raw" \
        && gzip -c "$raw" > "$tmp" && [ -s "$tmp" ]; then
        mv "$tmp" "$out"
        echo "[backup] OK: $out ($(du -h "$out" | cut -f1))"
    else
        echo "[backup] FAILED at $ts" >&2
        rm -f "$tmp"
        rm -f "$raw"
        return 1
    fi
    rm -f "$raw"

    find "$BACKUP_DIR" -name 'shopdb_*.sql.gz' -mtime "+$KEEP_DAYS" -delete
}

do_backup
status=$?
[ "${BACKUP_ONCE:-0}" = "1" ] && exit "$status"

while true; do
    now=$(date -u +%s)
    sod=$((now % 86400))
    target=$((HOUR * 3600 + MIN * 60))
    wait=$(( (target - sod + 86400) % 86400 ))
    [ "$wait" -lt 60 ] && wait=$((wait + 86400))
    echo "[backup] next backup in ${wait}s"
    sleep "$wait"
    do_backup || true
done
