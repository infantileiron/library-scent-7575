from collections import defaultdict

import numpy as np

from .odormap import distances


DISTANCE_FLOOR = 0.05
GATE_QUANTILE = 0.95
REFERENCE_BLOCK = 2048
SAMPLE_BLOCK = 1024


class Coverage:
    """按香液本身的偏离判定覆盖。

    每个香型只用本香型参考瓶的均值与标准差建立尺度，候选瓶与门槛都在
    该香型自己的空间内计算。其他香型参考瓶增加或减少，不会改变本香型
    任何一瓶的距离与结论。
    """

    def __init__(self, training_rows, training_matrix, holdout_rows, holdout_matrix):
        self.groups = defaultdict(list)
        for position, row in enumerate(training_rows):
            self.groups[row["accord"]].append(position)
        self.training_rows = training_rows
        self.params = {}
        self.reference_vectors = {}
        self.gates = {}
        holdout_by_accord = defaultdict(list)
        for row, vector in zip(holdout_rows, holdout_matrix):
            holdout_by_accord[row["accord"]].append(vector)
        for accord in sorted(self.groups):
            positions = self.groups[accord]
            block = np.asarray(training_matrix[positions])
            center = block.mean(axis=0)
            scale = block.std(axis=0)
            scale[scale < 1e-9] = 1.0
            self.params[accord] = (center, scale)
            self.reference_vectors[accord] = (block - center) / scale
            held_out = np.asarray(holdout_by_accord.get(accord, []))
            self.gates[accord] = self._gate(accord, held_out)

    def _gate(self, accord, holdout_vectors):
        reference = self.reference_vectors[accord]
        if len(holdout_vectors):
            sample = (holdout_vectors - self.params[accord][0]) / self.params[accord][1]
        else:
            # 留出为空时退回到训练瓶内部的最近邻距离，门槛仍只依赖本香型。
            sample = reference
        nearest = self._nearest(sample, reference)
        return max(DISTANCE_FLOOR, float(np.quantile(nearest, GATE_QUANTILE)))

    @staticmethod
    def _nearest(sample, reference):
        """双向分块的最近邻距离，单块矩阵保持小体积。"""
        minima = np.full(len(sample), np.inf)
        for start in range(0, len(reference), REFERENCE_BLOCK):
            block = reference[start:start + REFERENCE_BLOCK]
            for row in range(0, len(sample), SAMPLE_BLOCK):
                piece = sample[row:row + SAMPLE_BLOCK]
                minima[row:row + len(piece)] = np.minimum(
                    minima[row:row + len(piece)], distances(piece, block).min(axis=1))
        return minima

    def assess_rows(self, rows, raw_matrix):
        """整批评估，按香型与分块计算以控制 8000 瓶规模下的内存占用。"""
        order = defaultdict(list)
        for position, row in enumerate(rows):
            order[row["accord"]].append(position)
        results = [None] * len(rows)
        for accord in sorted(order):
            positions = order[accord]
            if accord not in self.gates:
                for position in positions:
                    results[position] = {
                        "support": "未有该香型参考",
                        "reference_bottle": None,
                        "reference_distance": None,
                        "coverage_limit": None,
                    }
                continue
            center, scale = self.params[accord]
            reference = self.reference_vectors[accord]
            reference_rows = [self.training_rows[index] for index in self.groups[accord]]
            vectors = (raw_matrix[positions] - center) / scale
            limit = self.gates[accord]
            nearest_index = np.zeros(len(vectors), dtype=int)
            nearest_value = np.full(len(vectors), np.inf)
            for ref_start in range(0, len(reference), REFERENCE_BLOCK):
                ref_block = reference[ref_start:ref_start + REFERENCE_BLOCK]
                for row in range(0, len(vectors), SAMPLE_BLOCK):
                    piece = vectors[row:row + SAMPLE_BLOCK]
                    block_distances = distances(piece, ref_block)
                    local_index = np.argmin(block_distances, axis=1)
                    local_value = block_distances[np.arange(len(piece)), local_index]
                    target = slice(row, row + len(piece))
                    improved = local_value < nearest_value[target]
                    nearest_value[target] = np.where(improved, local_value, nearest_value[target])
                    nearest_index[target] = np.where(
                        improved, local_index + ref_start, nearest_index[target])
            for position, index, distance in zip(positions, nearest_index, nearest_value):
                distance = float(distance)
                results[position] = {
                    "support": "受支持" if distance <= limit else "盲评超出参考范围",
                    "reference_bottle": reference_rows[int(index)]["case_id"],
                    "reference_distance": round(distance, 5),
                    "coverage_limit": round(limit, 5),
                }
        return results
