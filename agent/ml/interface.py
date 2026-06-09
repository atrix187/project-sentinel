from abc import ABC, abstractmethod


class AnomalyDetector(ABC):
    @abstractmethod
    def train(self, feature_vectors: list[dict]) -> None:
        """Train the model on historical feature snapshots."""
        ...

    @abstractmethod
    def score(self, feature_vector: dict) -> float:
        """Return anomaly score between 0.0 (normal) and 1.0 (anomalous)."""
        ...

    @abstractmethod
    def save(self, path: str) -> None:
        """Persist model to disk."""
        ...

    @abstractmethod
    def load(self, path: str) -> None:
        """Load model from disk."""
        ...
