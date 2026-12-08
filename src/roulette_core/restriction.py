"""縛りルーレットのエンジン。

roulette-app-v2 の restriction/logic.py と restriction/router.py の処理を、
グローバル状態と FastAPI に依存しない形に移したもの。
"""

from __future__ import annotations

import random
import uuid
from typing import Callable, Iterable, List, Set

from .errors import RouletteError
from .models import RestrictionItem, RestrictionState
from .roulette import RandomLike

WEIGHT_MIN = 1
WEIGHT_MAX = 5


def pick_restriction_item(
    items: List[RestrictionItem],
    exclude_ids: Set[str],
    rng: RandomLike,
) -> RestrictionItem | None:
    """有効アイテムから重み付きランダム抽選。除外対象が全てを覆う場合はフォールバック。"""
    eligible = [i for i in items if i.enabled and i.id not in exclude_ids]
    if not eligible:
        # フォールバック：除外ルールを無視して有効アイテム全体から選ぶ
        eligible = [i for i in items if i.enabled]
    if not eligible:
        return None
    weights = [max(1, i.weight) for i in eligible]
    return rng.choices(eligible, weights=weights, k=1)[0]


def _new_id() -> str:
    return str(uuid.uuid4())


class RestrictionEngine:
    def __init__(
        self,
        state: RestrictionState | None = None,
        rng: RandomLike | None = None,
        *,
        id_factory: Callable[[], str] = _new_id,
    ):
        self.state = state if state is not None else RestrictionState()
        self.rng: RandomLike = rng if rng is not None else random.Random()
        self._new_id = id_factory

    # ── 項目 ───────────────────────────────────────────────────────────────────

    def set_items(self, items: Iterable[RestrictionItem]) -> None:
        """項目を丸ごと置き換える。既存の use_count は id ごとに引き継ぐ。"""
        items = list(items)
        existing_counts = {i.id: i.use_count for i in self.state.items}
        for item in items:
            item.use_count = existing_counts.get(item.id, item.use_count)
        self.state.items = items

    def find_item(self, item_id: str) -> RestrictionItem | None:
        return next((i for i in self.state.items if i.id == item_id), None)

    def add_item(
        self,
        name: str,
        description: str = "",
        weight: int = 1,
        enabled: bool = True,
    ) -> RestrictionItem:
        name = name.strip()
        if not name:
            raise RouletteError("name is required")
        if not WEIGHT_MIN <= weight <= WEIGHT_MAX:
            raise RouletteError(f"weight must be between {WEIGHT_MIN} and {WEIGHT_MAX}")
        item = RestrictionItem(
            id=self._new_id(),
            name=name,
            description=description.strip(),
            weight=weight,
            enabled=enabled,
        )
        self.state.items.append(item)
        return item

    def remove_item(self, item_id: str) -> RestrictionItem | None:
        item = self.find_item(item_id)
        if item is not None:
            self.state.items = [i for i in self.state.items if i.id != item_id]
        return item

    # ── 抽選 ───────────────────────────────────────────────────────────────────

    def recent_exclude_ids(self) -> Set[str]:
        n = self.state.exclude_recent_count
        return set(self.state.history[-n:]) if n > 0 else set()

    def spin(self, target: str = "") -> str:
        """抽選して演出待ちの状態にする (旧 API の POST /restriction/spin)。round_id を返す。

        use_count と history への記録は presentation_complete で行う。
        """
        s = self.state
        if s.phase == "spinning":
            raise RouletteError("already spinning")

        selected = pick_restriction_item(s.items, self.recent_exclude_ids(), self.rng)
        if not selected:
            raise RouletteError("no eligible items")

        # ルーレット盤に並べる名前リスト (有効アイテムのみ・シャッフル済み)
        eligible_names = [i.name for i in s.items if i.enabled]
        self.rng.shuffle(eligible_names)
        if selected.name not in eligible_names:
            eligible_names.append(selected.name)

        s.result = selected.model_copy()
        s.target = target
        s.spin_order = eligible_names
        s.round_id = self._new_id()
        s.phase = "spinning"
        return s.round_id

    def presentation_complete(self, round_id: str) -> bool:
        s = self.state
        if round_id != s.round_id:
            return False

        if s.result:
            s.history.append(s.result.id)
            for item in s.items:
                if item.id == s.result.id:
                    item.use_count += 1
                    break

        s.phase = "result"
        return True

    def spin_and_record(self, target: str = "") -> RestrictionItem:
        """抽選し、その場で結果を記録する (演出を挟まない呼び出し向け)。

        記録後の項目 (use_count が増えたもの) を返す。
        state.result は抽選時点の写しなので、use_count は記録前の値のまま。
        """
        round_id = self.spin(target)
        self.presentation_complete(round_id)
        result = self.state.result
        assert result is not None
        return self.find_item(result.id) or result

    # ── 設定 ───────────────────────────────────────────────────────────────────

    def set_exclude_recent(self, exclude_recent_count: int) -> None:
        self.state.exclude_recent_count = max(0, exclude_recent_count)

    def reset(self) -> None:
        """抽選中の状態だけを消す。項目・履歴・exclude_recent_count は残す。"""
        s = self.state
        self.state = RestrictionState(
            items=s.items,
            history=s.history,
            exclude_recent_count=s.exclude_recent_count,
        )
