import csv
import io
import json
import os
import tempfile
from hashlib import sha256

from src.settings import EXPORT_DIR


def spreadsheet_value(value):
    if isinstance(value, (list, dict)):
        value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def render_csv(rows):
    keys = ["case_id", "action"]
    keys.extend(sorted({key for row in rows for key in row} - set(keys)))
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=keys)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: spreadsheet_value(value) for key, value in row.items()})
    return stream.getvalue().encode("utf-8-sig")


def publish_export(run_id, rows):
    """原子生成签发清单。

    先写同目录临时文件并 fsync，再用 os.replace 一次替换；替换前任何中断
    都只会留下临时文件，旧版清单保持完整可读。同一 run 重复导出直接复用
    已落盘的版本，保证重跑、重试拿到的瓶位清单逐字节一致。
    """
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    payload = render_csv(rows)
    digest = sha256(payload).hexdigest()[:16]
    target = EXPORT_DIR / f"{run_id}-{digest}.csv"
    if target.exists():
        return target, False
    fd, temporary_name = tempfile.mkstemp(prefix=f".{run_id}-", suffix=".tmp", dir=EXPORT_DIR)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_name, target)
    except BaseException:
        try:
            os.unlink(temporary_name)
        except FileNotFoundError:
            pass
        raise
    return target, True
