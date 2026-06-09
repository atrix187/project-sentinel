import logging
from .interface import AnomalyDetector

logger = logging.getLogger(__name__)


class StubDetector(AnomalyDetector):
    def __init__(self):
        logger.info("ML model: StubDetector loaded (Phase 1 — no detection)")

    def train(self, feature_vectors: list[dict]) -> None:
        pass

    def score(self, feature_vector: dict) -> float:
        return 0.0

    def save(self, path: str) -> None:
        pass

    def load(self, path: str) -> None:
        pass
