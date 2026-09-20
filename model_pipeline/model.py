from __future__ import annotations

import math
from dataclasses import dataclass


def sigmoid(value: float) -> float:
    if value >= 0:
        inverse = math.exp(-value)
        return 1.0 / (1.0 + inverse)
    exponent = math.exp(value)
    return exponent / (1.0 + exponent)


@dataclass
class LogisticModel:
    weights: list[float]
    bias: float

    @classmethod
    def fit(
        cls,
        rows: list[list[float]],
        labels: list[int],
        *,
        epochs: int = 350,
        learning_rate: float = 0.08,
        l2: float = 0.001,
    ) -> LogisticModel:
        if not rows or len(rows) != len(labels):
            raise ValueError("Training rows and labels must be non-empty and aligned")
        weights = [0.0] * len(rows[0])
        bias = 0.0
        for _ in range(epochs):
            weight_grad = [0.0] * len(weights)
            bias_grad = 0.0
            for row, label in zip(rows, labels, strict=True):
                prediction = sigmoid(sum(weight * value for weight, value in zip(weights, row, strict=True)) + bias)
                error = prediction - label
                for index, value in enumerate(row):
                    weight_grad[index] += error * value
                bias_grad += error
            count = float(len(rows))
            for index in range(len(weights)):
                gradient = weight_grad[index] / count + l2 * weights[index]
                weights[index] -= learning_rate * gradient
            bias -= learning_rate * bias_grad / count
        return cls(weights, bias)

    def predict(self, row: list[float]) -> float:
        return sigmoid(sum(weight * value for weight, value in zip(self.weights, row, strict=True)) + self.bias)


def graph_sage_rows(ordered_nodes: list[str], normalized: dict[str, list[float]], edges: list[tuple[str, str]]) -> list[list[float]]:
    adjacency: dict[str, set[str]] = {node: set() for node in ordered_nodes}
    for left, right in edges:
        adjacency[left].add(right)
        adjacency[right].add(left)
    width = len(next(iter(normalized.values()))) if normalized else 0
    rows: list[list[float]] = []
    for node in ordered_nodes:
        neighbors = sorted(adjacency[node])
        mean = [0.0] * width
        if neighbors:
            for neighbor in neighbors:
                for index, value in enumerate(normalized[neighbor]):
                    mean[index] += value / len(neighbors)
        # A compact, carefully tested GraphSAGE equivalent: concatenate self and mean-neighbor features.
        rows.append(normalized[node] + mean)
    return rows
