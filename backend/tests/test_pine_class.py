"""松柏班配样业务验收测试（纯计算，无需数据库/Redis）。

覆盖：
- 偏离判定只看香液本身，不随其他香型参考瓶数量变化；
- 偏样一律退回盲评，不进入样盒；
- 重跑与输入乱序结果逐字节一致，补瓶后旧瓶归属与瓶位不变；
- 满载 8000 瓶的耗时与内存约束；
- 配样向量化实现与原算法语义一致；
- 导出原子化，中断保留完整旧版。
"""
import copy
import csv
import glob
import json
import os
import random
import resource
import sys
import tempfile
import time
import unittest
from pathlib import Path
from random import Random

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.business.demo import CENTERS, ACCORD_CODES, rows as demo_rows
from src.business.model import calculate
from src.business.notation import DIMENSIONS, reference_split
from src.business.packing import select as vectorized_select
from src.exports import publish_export


def clip(value):
    return min(10.0, max(0.0, value))


def payload(result):
    return json.dumps(result, sort_keys=True, ensure_ascii=False)


def slots(result):
    return sorted((item["bottle_slot"], item["case_id"])
                  for item in result["items"] if item["bottle_slot"])


def fixed_pine_history():
    rng = Random(99)
    center = CENTERS["松柏"]
    history = []
    for index in range(14):
        lift = rng.gauss(0, 0.52)
        values = [clip(round(base + lift * (1 if j % 2 == 0 else -1) + rng.gauss(0, 0.19), 2))
                  for j, base in enumerate(center)]
        history.append({"case_id": f"SR-P-H{index:03}", "cohort": "history",
                        "accord": "松柏", **dict(zip(DIMENSIONS, values))})
    return history


def build_history(citrus_refs, floral_refs, pine_history):
    rng = Random(7)
    history = list(pine_history)
    for accord, count, code in (("柑橘", citrus_refs, "C"), ("花香", floral_refs, "F"),
                                ("木香", 32, "W")):
        center = CENTERS[accord]
        for index in range(count):
            lift = rng.gauss(0, 0.52)
            values = [clip(round(base + lift * (1 if j % 2 == 0 else -1) + rng.gauss(0, 0.19), 2))
                      for j, base in enumerate(center)]
            history.append({"case_id": f"SR-{code}-H{index:03}", "cohort": "history",
                            "accord": accord, **dict(zip(DIMENSIONS, values))})
    return history


class PineClassTests(unittest.TestCase):
    def test_demo_shape(self):
        data = demo_rows()
        counts = {}
        for row in data:
            if row["cohort"] == "history":
                counts[row["accord"]] = counts.get(row["accord"], 0) + 1
        self.assertEqual(counts["松柏"], 14)
        self.assertGreaterEqual(counts["柑橘"], 200)
        self.assertGreaterEqual(counts["花香"], 200)

    def test_kit_has_four_slots_and_covers_pine(self):
        result = calculate(demo_rows(), {})
        self.assertEqual(result["metrics"]["filled_slots"], 4)
        chosen = [item for item in result["items"] if item["bottle_slot"]]
        self.assertEqual(len(chosen), 4)
        self.assertIn("松柏", result["metrics"]["covered_accords"])
        self.assertEqual(sorted(item["bottle_slot"] for item in chosen), [1, 2, 3, 4])

    def test_deviation_depends_only_on_liquid_not_other_accords(self):
        pine_history = fixed_pine_history()
        pine_center = CENTERS["松柏"]
        for drift in (0.0, 0.6, 1.5):
            candidate = {"case_id": "SR-P-X", "cohort": "candidate", "accord": "松柏",
                         **dict(zip(DIMENSIONS, [clip(round(v + drift, 2)) for v in pine_center]))}
            signatures = set()
            for citrus, floral in ((32, 32), (240, 240), (400, 80), (120, 360), (800, 800)):
                history = build_history(citrus, floral, pine_history)
                training, holdout = reference_split(history)
                from src.business.coverage import Coverage
                from src.business.notation import matrix
                coverage = Coverage(training, matrix(training), holdout, matrix(holdout))
                assessment = coverage.assess_rows([candidate], matrix([candidate]))[0]
                signatures.add((assessment["support"], assessment["reference_distance"],
                                assessment["coverage_limit"]))
            self.assertEqual(len(signatures), 1, f"drift={drift} 结论随别香型参考数量翻转")

    def test_deviating_bottles_go_back_to_blind_review(self):
        result = calculate(demo_rows(), {})
        actions = {item["case_id"]: item for item in result["items"]}
        for case_id in ("SR-NEW-01", "SR-W-OD"):
            self.assertNotEqual(actions[case_id]["support"], "受支持")
            self.assertIsNone(actions[case_id]["bottle_slot"])
            self.assertEqual(actions[case_id]["action"], "补做盲评")
        # 任何入盒瓶都必须是受支持瓶
        for item in result["items"]:
            if item["bottle_slot"]:
                self.assertEqual(item["support"], "受支持")


class DeterminismTests(unittest.TestCase):
    def setUp(self):
        self.data = demo_rows()

    def test_rerun_and_shuffle_identical(self):
        first = calculate(self.data, {})
        second = calculate(copy.deepcopy(self.data), {})
        shuffled = copy.deepcopy(self.data)
        random.Random(3).shuffle(shuffled)
        third = calculate(shuffled, {})
        self.assertEqual(payload(first), payload(second))
        self.assertEqual(payload(first), payload(third))

    def test_adding_references_keeps_split_and_slots_stable(self):
        base = [row for row in self.data if row["cohort"] == "history"]
        train_before, hold_before = reference_split(base)
        train_ids = {row["case_id"] for row in train_before}
        hold_ids = {row["case_id"] for row in hold_before}
        before = calculate(self.data, {})
        extra = []
        for index in range(20):
            extra.append({"case_id": f"SR-P-N{index:02}", "cohort": "history", "accord": "松柏",
                          "fresh": 4.0, "green": 6.5, "floral": 1.4,
                          "woody": 7.1, "spice": 4.1, "sweet": 3.5})
            extra.append({"case_id": f"SR-C-N{index:02}", "cohort": "history", "accord": "柑橘",
                          "fresh": 8.0, "green": 6.5, "floral": 2.6,
                          "woody": 1.8, "spice": 2.1, "sweet": 3.0})
        train_after, hold_after = reference_split(base + extra)
        self.assertTrue(train_ids <= {row["case_id"] for row in train_after})
        self.assertTrue(hold_ids <= {row["case_id"] for row in hold_after})
        after = calculate(self.data + extra, {})
        self.assertEqual(slots(before), slots(after))

    def test_large_reference_surge_keeps_slots_stable(self):
        before = calculate(self.data, {})
        surge = [{"case_id": f"SR-C-B{index:03}", "cohort": "history", "accord": "柑橘",
                  "fresh": 8.0, "green": 6.5, "floral": 2.6,
                  "woody": 1.8, "spice": 2.1, "sweet": 3.0} for index in range(500)]
        after = calculate(self.data + surge, {})
        self.assertEqual(slots(before), slots(after))


class PackingParityTests(unittest.TestCase):
    def test_representatives_are_closest_supported_bottles(self):
        items = [
            {"case_id": "P1", "accord": "松柏", "support": "受支持", "reference_distance": 0.30},
            {"case_id": "P2", "accord": "松柏", "support": "受支持", "reference_distance": 0.10},
            {"case_id": "P3", "accord": "松柏", "support": "盲评超出参考范围", "reference_distance": 9.0},
            {"case_id": "C1", "accord": "柑橘", "support": "受支持", "reference_distance": 0.20},
            {"case_id": "F1", "accord": "花香", "support": "受支持", "reference_distance": 0.40},
        ]
        chosen = vectorized_select(items, [[0.0, 0.0]] * len(items), 4)
        chosen_ids = [item["case_id"] for item in chosen]
        # 松柏代表取偏离最小的 P2，偏样 P3 不入围；香型按名定序，剩余瓶位由 P1 递补。
        self.assertEqual(chosen_ids, ["P2", "C1", "F1", "P1"])
        self.assertNotIn("P3", chosen_ids)

    def test_extra_slots_fill_by_nearest_then_case_id(self):
        items = [
            {"case_id": "A1", "accord": "柑橘", "support": "受支持", "reference_distance": 0.50},
            {"case_id": "A2", "accord": "柑橘", "support": "受支持", "reference_distance": 0.20},
            {"case_id": "A3", "accord": "柑橘", "support": "受支持", "reference_distance": 0.20},
        ]
        chosen = vectorized_select(items, [[0.0, 0.0]] * len(items), 3)
        self.assertEqual([item["case_id"] for item in chosen], ["A2", "A3", "A1"])

    def test_no_supported_bottle_yields_empty_kit(self):
        self.assertEqual(vectorized_select(
            [{"case_id": "X", "accord": "松柏", "support": "盲评超出参考范围",
              "reference_distance": 1.0}], [[0.0, 0.0]], 4), [])


class LoadTests(unittest.TestCase):
    @staticmethod
    def _build_eight_thousand():
        rng = Random(55117)
        rows = []
        plan = {"柑橘": 3800, "花香": 3400, "木香": 386, "松柏": 14}
        for accord, count in plan.items():
            center = CENTERS[accord]
            code = ACCORD_CODES[accord]
            for index in range(count):
                lift = rng.gauss(0, 0.52)
                values = [clip(round(base + lift * (1 if j % 2 == 0 else -1)
                                     + rng.gauss(0, 0.19), 3)) for j, base in enumerate(center)]
                rows.append({"case_id": f"SR-{code}-H{index:04}", "cohort": "history",
                             "accord": accord, **dict(zip(DIMENSIONS, values))})
        for accord, center in CENTERS.items():
            code = ACCORD_CODES[accord]
            for index in range(100):
                offset = rng.uniform(0.0, 0.4)
                values = [clip(round(base + offset, 3)) for base in center]
                rows.append({"case_id": f"SR-{code}-V{index:03}", "cohort": "candidate",
                             "accord": accord, **dict(zip(DIMENSIONS, values))})
        assert len(rows) == 8000
        return rows

    def test_full_load_within_budget(self):
        rows = self._build_eight_thousand()
        start = time.perf_counter()
        result = calculate(rows, {"kit_slots": 4})
        elapsed = time.perf_counter() - start
        peak_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
        self.assertEqual(len(rows), 8000)
        self.assertLessEqual(elapsed, 12.0)
        self.assertLessEqual(peak_mib, 512.0)
        self.assertEqual(result["metrics"]["filled_slots"], 4)


class ExportAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="yangfan-export-")
        self._old = os.environ.get("EXPORT_DIR")
        os.environ["EXPORT_DIR"] = self.tmpdir
        from src import exports
        self.exports = exports
        exports.EXPORT_DIR = type(exports.EXPORT_DIR)(self.tmpdir)

    def tearDown(self):
        if self._old is None:
            os.environ.pop("EXPORT_DIR", None)
        else:
            os.environ["EXPORT_DIR"] = self._old

    def test_publish_is_idempotent_and_keeps_old_version(self):
        rows_v1 = [{"case_id": "SR-W-V2", "action": "入盒贴签", "bottle_slot": 1}]
        path, created = self.exports.publish_export("run-1", rows_v1)
        self.assertTrue(created)
        with open(path, "rb") as stream:
            original = stream.read()
        again, created_again = self.exports.publish_export("run-1", rows_v1)
        self.assertFalse(created_again)
        self.assertEqual(path, again)
        with open(again, "rb") as stream:
            self.assertEqual(stream.read(), original)

        rows_v2 = rows_v1 + [{"case_id": "SR-P-V1", "action": "入盒贴签", "bottle_slot": 4}]
        new_path, created_new = self.exports.publish_export("run-1", rows_v2)
        self.assertTrue(created_new)
        self.assertNotEqual(path, new_path)
        with open(path, "rb") as stream:
            self.assertEqual(stream.read(), original)
        self.assertFalse(glob.glob(os.path.join(self.tmpdir, "*.tmp")))
        with open(new_path, encoding="utf-8-sig") as stream:
            parsed = list(csv.DictReader(stream))
        self.assertEqual(len(parsed), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
