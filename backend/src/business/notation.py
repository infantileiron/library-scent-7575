from collections import defaultdict
from hashlib import blake2b

import numpy as np


DIMENSIONS = ("fresh", "green", "floral", "woody", "spice", "sweet")
HOLDOUT_MODULUS = 100
HOLDOUT_BUCKETS = 20
MIN_HISTORY_PER_ACCORD = 10


def matrix(rows):
    measurements = np.asarray([[row[dimension] for dimension in DIMENSIONS] for row in rows], dtype=float)
    if not np.isfinite(measurements).all() or (measurements < 0).any() or (measurements > 10).any():
        raise ValueError("盲评量表的六个维度必须为 0–10 分")
    return measurements


def _stable_bucket(case_id):
    # 哈希只依赖瓶号本身：补进新参考瓶不会改变旧瓶的训练/留出归属。
    digest = blake2b(case_id.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


def reference_split(history):
    by_accord = defaultdict(list)
    for row in history:
        by_accord[row["accord"]].append(row)
    if len(by_accord) < 2 or any(len(group) < MIN_HISTORY_PER_ACCORD for group in by_accord.values()):
        raise ValueError("参考至少含两个香型，各香型至少 10 瓶盲评")
    training, holdout = [], []
    for accord in sorted(by_accord):
        group = sorted(by_accord[accord], key=lambda row: row["case_id"])
        # 每瓶按瓶号哈希落入固定留出桶：归属只取决于瓶号本身，同香型补进
        # 任何新瓶都不会改变旧瓶的训练/留出身份，重跑与补瓶后瓶位保持一致。
        for row in group:
            if _stable_bucket(row["case_id"]) % HOLDOUT_MODULUS < HOLDOUT_BUCKETS:
                holdout.append(row)
            else:
                training.append(row)
    return training, holdout


def kit_options(options):
    unexpected = options.keys() - {"kit_slots"}
    if unexpected:
        raise ValueError("未知配样参数：" + ", ".join(sorted(unexpected)))
    slots = options.get("kit_slots", 4)
    if type(slots) is not int or not 1 <= slots <= 12:
        raise ValueError("样盒瓶位应为 1–12 的整数")
    return slots
