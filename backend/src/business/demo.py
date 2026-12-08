from random import Random

from .notation import DIMENSIONS


# 松柏班开班：松柏参考仅 14 瓶，柑橘、花香各 240 瓶，木香沿用 32 瓶。
CENTERS = {
    "柑橘": (8.1, 6.6, 2.5, 1.7, 2.0, 3.1),
    "花香": (3.3, 2.7, 8.5, 1.9, 1.6, 6.6),
    "木香": (2.2, 4.3, 2.2, 8.2, 5.9, 2.7),
    "松柏": (3.9, 6.6, 1.3, 7.0, 4.0, 3.6),
}
HISTORY_COUNTS = {"柑橘": 240, "花香": 240, "木香": 32, "松柏": 14}
ACCORD_CODES = {"柑橘": "C", "花香": "F", "木香": "W", "松柏": "P"}
# 松柏只有 14 瓶，挑选含稳定留出桶成员的编号；补瓶沿用其它号段，不影响这 14 瓶。
PINE_HISTORY_IDS = (
    "SR-P-H000", "SR-P-H001", "SR-P-H002", "SR-P-H003", "SR-P-H004",
    "SR-P-H005", "SR-P-H006", "SR-P-H007", "SR-P-H008", "SR-P-H009",
    "SR-P-H010", "SR-P-H016", "SR-P-H017", "SR-P-H019",
)


def _within_scale(values):
    return [round(min(10.0, max(0.0, value)), 2) for value in values]


def rows():
    random = Random(21491)
    result = []
    for accord, center in CENTERS.items():
        code = ACCORD_CODES[accord]
        count = HISTORY_COUNTS[accord]
        history_ids = PINE_HISTORY_IDS if accord == "松柏" else \
            [f"SR-{code}-H{index:03}" for index in range(count)]
        for case_id in history_ids:
            lift = random.gauss(0, 0.52)
            values = [baseline + lift * (1 if j % 2 == 0 else -1) + random.gauss(0, 0.19)
                      for j, baseline in enumerate(center)]
            result.append({"case_id": case_id, "cohort": "history",
                           "accord": accord, **dict(zip(DIMENSIONS, _within_scale(values)))})
        for index, offset in enumerate((0.0, 0.012, 0.18, 0.32), 1):
            values = [value + offset for value in center]
            result.append({"case_id": f"SR-{code}-V{index}", "cohort": "candidate", "accord": accord,
                           **dict(zip(DIMENSIONS, _within_scale(values)))})
    result.extend([
        # 松柏偏样：六维整体漂移，应按香液本身偏离退回盲评，哪怕松柏参考只有 14 瓶。
        {"case_id": "SR-NEW-01", "cohort": "candidate", "accord": "松柏",
         **dict(zip(DIMENSIONS, (7.2, 8.4, 4.1, 8.6, 6.8, 5.9)))},
        # 木香偏样：保留原有盲评分流。
        {"case_id": "SR-W-OD", "cohort": "candidate", "accord": "木香",
         **dict(zip(DIMENSIONS, (8.7, 8.1, 8.4, 7.8, 8.2, 8.5)))},
    ])
    return result
