import random
from typing import List


class ScriptedRng:
    """テスト用の乱数。shuffle は並びを変えず、random() は指定した値を順に返す。

    random() が呼ばれた回数を random_calls に記録する。
    choices は渡された重みを記録し、内部の random.Random で選ぶ。
    """

    def __init__(self, random_values: List[float] | None = None, seed: int = 0):
        self._values = list(random_values or [])
        self._inner = random.Random(seed)
        self.random_calls = 0
        self.choices_calls: list = []

    def random(self) -> float:
        self.random_calls += 1
        if self._values:
            return self._values.pop(0) if len(self._values) > 1 else self._values[0]
        return 0.0

    def shuffle(self, x: list) -> None:
        return None

    def choices(self, population, weights=None, *, cum_weights=None, k=1):
        self.choices_calls.append((list(population), list(weights or [])))
        return self._inner.choices(population, weights=weights, k=k)
