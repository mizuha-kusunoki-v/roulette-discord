"""チーム対戦メンバー抽選と縛りルーレットの、Web/Discord に依存しないコア。"""

from .errors import NotFoundError, RouletteError
from .models import (
    DrawMode,
    DrawRecord,
    OrganizerMode,
    RestrictionItem,
    RestrictionState,
    ResultTeam,
    RouletteResult,
    RouletteState,
)
from .restriction import RestrictionEngine, pick_restriction_item
from .roulette import (
    REASON_MANUAL,
    REASON_MEDIAN_GAP,
    REASON_MISS,
    REASON_PREV_ROUND,
    REASON_RANDOM,
    RouletteEngine,
    compute_team_pair_keys,
    get_team_slots,
    sanitize_names,
)

__all__ = [
    "DrawMode",
    "DrawRecord",
    "NotFoundError",
    "OrganizerMode",
    "REASON_MANUAL",
    "REASON_MEDIAN_GAP",
    "REASON_MISS",
    "REASON_PREV_ROUND",
    "REASON_RANDOM",
    "RestrictionEngine",
    "RestrictionItem",
    "RestrictionState",
    "ResultTeam",
    "RouletteEngine",
    "RouletteError",
    "RouletteResult",
    "RouletteState",
    "compute_team_pair_keys",
    "get_team_slots",
    "pick_restriction_item",
    "sanitize_names",
]
