"""状態モデル。roulette-app-v2 の roulette/models.py・restriction/models.py と同じ形。

JSON で保存・復元できる (model_dump_json / model_validate_json)。
"""

from typing import Dict, List, Literal

from pydantic import BaseModel

OrganizerMode = Literal["single", "double"]
DrawMode = Literal["standard_3", "standard_4", "hosts_vs_duo", "hosts_split_pairs"]
Phase = Literal["idle", "spinning", "result"]


# ── チーム抽選 ─────────────────────────────────────────────────────────────────

class ResultTeam(BaseModel):
    label: str
    players: List[str]


class RouletteResult(BaseModel):
    kind: DrawMode
    teams: List[ResultTeam]


class DrawRecord(BaseModel):
    round_id: str
    drawn_at: str  # ISO8601
    result: RouletteResult
    selected: List[str]  # 抽選で選ばれた参加者 (主催を除く)
    organizers: List[str]  # 抽選時点の有効な主催
    participants: List[str]  # 抽選時点の参加者
    reasons: Dict[str, str] = {}


class RouletteState(BaseModel):
    participants: List[str] = []
    organizer_mode: OrganizerMode = "single"
    organizers: List[str] = []
    selected_organizer_indices: List[int] = [0]
    forced_players: List[str] = []
    forced_player_teams: Dict[str, str] = {}
    miss_threshold: int = 3
    enable_auto_force: bool = False
    auto_forced_players: List[str] = []
    excluded_players: List[str] = []
    participation_counts: Dict[str, int] = {}
    pair_counts: Dict[str, int] = {}
    prev_players: List[str] = []
    last_players: List[str] = []
    spin_order: List[str] = []
    miss_counts: Dict[str, int] = {}
    last_selection_reasons: Dict[str, str] = {}
    result: RouletteResult | None = None
    round_id: str | None = None
    phase: Phase = "idle"
    history: List[DrawRecord] = []


# ── 縛りルーレット ─────────────────────────────────────────────────────────────

class RestrictionItem(BaseModel):
    id: str
    name: str
    description: str = ""
    enabled: bool = True
    weight: int = 1  # 出現重み 1〜5
    use_count: int = 0


class RestrictionState(BaseModel):
    items: List[RestrictionItem] = []
    result: RestrictionItem | None = None
    target: str = ""  # 適用対象テキスト (例: "チームA", "全員")
    phase: Phase = "idle"
    round_id: str | None = None
    history: List[str] = []  # 選択済み item.id の履歴
    exclude_recent_count: int = 0  # 直近 N 回を抽選除外 (0=除外なし)
    spin_order: List[str] = []  # 演出用 item.name リスト
