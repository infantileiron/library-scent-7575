from collections import defaultdict

import numpy as np


MAX_LANDMARKS = 192


def distances(a, b):
    a_squared = np.einsum("ij,ij->i", a, a)[:, None]
    b_squared = np.einsum("ij,ij->i", b, b)[None, :]
    squared = a_squared + b_squared - 2 * (a @ b.T)
    return np.sqrt(np.maximum(squared, 0), out=squared)


def _balanced_indices(rows, limit):
    """按香型轮流取位，保证小香型（如 14 瓶松柏）在地图地标中仍有代表。"""
    grouped = defaultdict(list)
    for position, row in enumerate(rows):
        grouped[row["accord"]].append(position)
    for positions in grouped.values():
        positions.sort()
    accords = sorted(grouped)
    stride = max(1, limit // max(1, len(accords)))
    picked = []
    for accord in accords:
        positions = grouped[accord]
        if len(positions) <= stride:
            sampled = positions
        else:
            sampled = [positions[round(index * (len(positions) - 1) / (stride - 1))]
                       for index in range(stride)]
        picked.extend(sampled)
    picked = sorted(set(picked))
    if len(picked) > limit:
        step = len(picked) / limit
        picked = [picked[int(index * step)] for index in range(limit)]
    return np.asarray(picked, dtype=int)


class OdorMap:
    """二维香型地图。

    缩放尺度按各香型等权平均，地标按香型均衡抽取，使地图结构只取决于
    香液在六维量表上的相对位置，而不是某个香型塞进了多少瓶参考。
    """

    def __init__(self, reference_rows, reference_matrix):
        grouped = defaultdict(list)
        for position, row in enumerate(reference_rows):
            grouped[row["accord"]].append(position)
        self.center = reference_matrix.mean(axis=0)
        weights = np.zeros(reference_matrix.shape[0], dtype=float)
        for positions in grouped.values():
            weights[positions] = 1.0 / (len(positions) * len(grouped))
        self.scale = np.sqrt(np.average((reference_matrix - self.center) ** 2, axis=0, weights=weights))
        self.scale[self.scale < 1e-9] = 1.0
        self.reference = (reference_matrix - self.center) / self.scale
        index = _balanced_indices(reference_rows, min(MAX_LANDMARKS, len(reference_rows)))
        self.landmark_index = index
        self.landmarks = self.reference[index]
        squared = np.square(distances(self.landmarks, self.landmarks))
        np.fill_diagonal(squared, 0.0)
        self.column_mean = squared.mean(axis=0)
        self.overall_mean = squared.mean()
        gram = -0.5 * (squared - self.column_mean[None, :] - self.column_mean[:, None] + self.overall_mean)
        values, vectors = np.linalg.eigh(gram)
        if values[-2] < 1e-9:
            raise ValueError("参考瓶的盲评变化不足，无法建立二维香型地图")
        basis = vectors[:, -2:][:, ::-1]
        for column in range(2):
            anchor = int(np.argmax(np.abs(basis[:, column])))
            if basis[anchor, column] < 0:
                basis[:, column] *= -1
        self.projector = basis / np.sqrt(values[-2:][::-1])
        self.coordinates = gram @ self.projector

    def standardize(self, observations):
        return (observations - self.center) / self.scale

    def project(self, observations):
        squared = np.square(distances(observations, self.landmarks))
        inner = -0.5 * (squared - squared.mean(axis=1, keepdims=True) - self.column_mean + self.overall_mean)
        return inner @ self.projector

    def holdout_stress(self, observations):
        actual = distances(observations, self.landmarks)
        projected = distances(self.project(observations), self.coordinates)
        return float(np.linalg.norm(actual - projected) / np.linalg.norm(actual))
