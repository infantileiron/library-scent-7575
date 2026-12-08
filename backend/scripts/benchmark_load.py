"""满载基准：8000 瓶（含 14 瓶松柏参考的不均衡场景）的耗时与内存。

运行：python3.11 -I scripts/benchmark_load.py
"""
import resource
import sys
import time
from random import Random

sys.path.insert(0, ".")

from src.business.demo import CENTERS, ACCORD_CODES
from src.business.model import calculate
from src.business.notation import DIMENSIONS

TOTAL = 8000
DIM = len(DIMENSIONS)


def clip(value):
    return min(10.0, max(0.0, value))


def build_rows():
    random = Random(55117)
    rows = []
    # 约 7600 瓶参考 + 400 候选，保留松柏 14 瓶的不均衡结构。
    plan = {"柑橘": 3800, "花香": 3400, "木香": 386, "松柏": 14}
    for accord, count in plan.items():
        center = CENTERS[accord]
        code = ACCORD_CODES[accord]
        for index in range(count):
            lift = random.gauss(0, 0.52)
            values = [clip(round(base + lift * (1 if j % 2 == 0 else -1) + random.gauss(0, 0.19), 3))
                      for j, base in enumerate(center)]
            rows.append({"case_id": f"SR-{code}-H{index:04}", "cohort": "history",
                         "accord": accord, **dict(zip(DIMENSIONS, values))})
    for accord, center in CENTERS.items():
        code = ACCORD_CODES[accord]
        for index in range(100):
            offset = random.uniform(0.0, 0.4)
            values = [clip(round(base + offset, 3)) for base in center]
            rows.append({"case_id": f"SR-{code}-V{index:03}", "cohort": "candidate",
                         "accord": accord, **dict(zip(DIMENSIONS, values))})
    assert len(rows) == TOTAL, len(rows)
    return rows


def main():
    rows = build_rows()
    start = time.perf_counter()
    result = calculate(rows, {"kit_slots": 4})
    elapsed = time.perf_counter() - start
    peak_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    metrics = result["metrics"]
    print(f"rows={len(rows)} elapsed={elapsed:.3f}s peak_rss={peak_kib/1024:.1f}MiB")
    print(f"reference={metrics['reference_bottles']} holdout={metrics['holdout_bottles']} "
          f"landmarks={metrics['map_landmarks']} stress={metrics['holdout_stress']} "
          f"filled={metrics['filled_slots']} blind={metrics['blind_review_bottles']}")
    slots = sorted((i["bottle_slot"], i["case_id"], i["accord"])
                   for i in result["items"] if i["bottle_slot"])
    for slot in slots:
        print("slot", slot)
    if elapsed > 12:
        raise SystemExit("耗时超过 12 秒")
    if peak_kib > 512 * 1024:
        raise SystemExit("内存超过 512 MiB")


if __name__ == "__main__":
    main()
