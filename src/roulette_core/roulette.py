"""チーム抽選のエンジン。

roulette-app-v2 の roulette/logic.py と roulette/router.py の処理を、
グローバル状態と FastAPI に依存しない形に移したもの。
乱数の呼び出し順・選出の優先順位・理由コード・エラー文は旧実装と同じ。
"""

from __future__ import annotations

import random
import statistics
import uuid
from datetime import datetime, timezone
from typing import Callable, Dict, Iterable, List, Mapping, Protocol, Tuple

from . import config
from .errors import NotFoundError, RouletteError
from .models import (
    DrawMode,
    DrawRecord,
    OrganizerMode,
    ResultTeam,
    RouletteResult,
    RouletteState,
)

# 選出理由コード
REASON_MANUAL = "manual_check"
REASON_MISS = "miss_3"
REASON_MEDIAN_GAP = "median_gap"
REASON_RANDOM = "random"
REASON_PREV_ROUND = "exception_prev_round"


class RandomLike(Protocol):
    """random.Random と random モジュールの両方が満たすインターフェース。"""

    def random(self) -> float: ...

    def shuffle(self, x: list) -> None: ...

    def choices(self, population, weights=None, *, cum_weights=None, k=1) -> list: ...


def sanitize_names(names: Iterable[str], limit: int) -> List[str]:
    """前後の空白を除き、空と重複を捨て、先頭から limit 件までに絞る。"""
    unique: List[str] = []
    for name in names:
        trimmed = name.strip()
        if trimmed and trimmed not in unique:
            unique.append(trimmed)
        if len(unique) >= limit:
            break
    return unique


def get_team_slots(mode: DrawMode) -> Tuple[int, int]:
    """抽選で埋めるチームA・チームBのスロット数を返す。"""
    if mode == "standard_3":
        return 1, 2
    if mode == "standard_4":
        return 2, 2
    if mode == "hosts_vs_duo":
        return 0, 2
    # hosts_split_pairs
    return 1, 1


def compute_team_pair_keys(result: RouletteResult) -> List[str]:
    """各チームの同チーム組み合わせキーを返す (2人以上のチームのみ、選手順不問)。

    主催がいるチームは、主催も含めた組み合わせになる (旧実装と同じ)。
    """
    return [
        "|".join(sorted(team.players))
        for team in result.teams
        if len(team.players) >= 2
    ]


def _is_legacy_pair_key(key: str) -> bool:
    """以前の形式 (対戦全体を1つにした "a|b||c|d") のキーか。"""
    return "||" in key


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


class RouletteEngine:
    """チーム抽選の状態と操作をまとめたもの。

    状態 (RouletteState) は pydantic モデルなので、
    ``engine.state.model_dump_json()`` で保存し、
    ``RouletteEngine(RouletteState.model_validate_json(...))`` で復元できる。
    """

    def __init__(
        self,
        state: RouletteState | None = None,
        rng: RandomLike | None = None,
        *,
        auto_force_median_gap: float = config.AUTO_FORCE_MEDIAN_GAP,
        auto_force_max_per_draw: int = config.AUTO_FORCE_MAX_PER_DRAW,
        pair_retry_max: int = config.PAIR_RETRY_MAX,
        participant_limit: int = config.PARTICIPANT_LIMIT,
        clock: Callable[[], str] = _now_iso,
        id_factory: Callable[[], str] = _new_id,
    ):
        self.state = state if state is not None else RouletteState()
        self.rng: RandomLike = rng if rng is not None else random.Random()
        self.auto_force_median_gap = auto_force_median_gap
        self.auto_force_max_per_draw = auto_force_max_per_draw
        self.pair_retry_max = pair_retry_max
        self.participant_limit = participant_limit
        self._clock = clock
        self._new_id = id_factory

        # 以前の形式のペア回数で保存された状態は、履歴から数え直す
        if any(_is_legacy_pair_key(k) for k in self.state.pair_counts):
            self._recompute_pair_counts()

    def _recompute_pair_counts(self) -> None:
        counts: Dict[str, int] = {}
        for rec in self.state.history:
            for k in compute_team_pair_keys(rec.result):
                counts[k] = counts.get(k, 0) + 1
        self.state.pair_counts = counts

    # ── 状態のリセット ─────────────────────────────────────────────────────────

    def reset(self) -> None:
        """すべてを初期状態に戻す (旧 API の POST /reset)。"""
        self.state = RouletteState()

    def new_session(self) -> None:
        """開催データだけを消す。

        消す: 参加者・参加回数・ミスカウント・ペア回数・履歴・強制・除外・前回参加者・結果
        残す: 主催の設定・miss_threshold・enable_auto_force
        """
        old = self.state
        self.state = RouletteState(
            organizer_mode=old.organizer_mode,
            organizers=list(old.organizers),
            selected_organizer_indices=list(old.selected_organizer_indices),
            miss_threshold=old.miss_threshold,
            enable_auto_force=old.enable_auto_force,
        )

    # ── 主催 ───────────────────────────────────────────────────────────────────

    def active_organizers(self) -> List[str]:
        s = self.state
        result = [
            s.organizers[i]
            for i in s.selected_organizer_indices
            if 0 <= i < len(s.organizers)
        ]
        limit = 2 if s.organizer_mode == "double" else 1
        return result[:limit]

    def organizer_set(self) -> set[str]:
        return set(self.active_organizers())

    def forced_players_limit(self) -> int:
        return 2 if self.state.organizer_mode == "double" else 4

    # ── 設定の変更 (旧 API の各 POST) ─────────────────────────────────────────

    def _clean_forced_player_teams(self) -> None:
        """forced_players に含まれないプレイヤーの team 情報を削除する。"""
        s = self.state
        s.forced_player_teams = {
            p: s.forced_player_teams.get(p, "none") for p in s.forced_players
        }

    def _refresh_auto_forced(self) -> None:
        self.state.auto_forced_players = self.compute_auto_forced_players(
            self.state.forced_players
        )

    def set_participants(self, participants: Iterable[str]) -> None:
        s = self.state
        s.participants = sanitize_names(participants, limit=self.participant_limit)
        organizers = self.organizer_set()

        def keep(p: str) -> bool:
            return p in s.participants and p not in organizers

        s.forced_players = [p for p in s.forced_players if keep(p)][
            : self.forced_players_limit()
        ]
        self._clean_forced_player_teams()
        s.excluded_players = [p for p in s.excluded_players if keep(p)]
        s.last_players = [p for p in s.last_players if keep(p)]
        s.prev_players = [p for p in s.prev_players if keep(p)]
        s.spin_order = [p for p in s.spin_order if keep(p)]
        s.miss_counts = {p: s.miss_counts.get(p, 0) for p in s.participants}
        s.participation_counts = {
            p: s.participation_counts.get(p, 0) for p in s.participants
        }
        self._refresh_auto_forced()

    def add_participants(self, names: Iterable[str]) -> List[str]:
        """参加者を末尾に追加する。実際に追加された名前を返す。"""
        before = set(self.state.participants)
        self.set_participants([*self.state.participants, *names])
        return [p for p in self.state.participants if p not in before]

    def remove_participants(self, names: Iterable[str]) -> List[str]:
        """参加者を削除する。実際に削除された名前を返す。"""
        drop = {n.strip() for n in names}
        removed = [p for p in self.state.participants if p in drop]
        if removed:
            self.set_participants([p for p in self.state.participants if p not in drop])
        return removed

    def set_organizer_config(
        self,
        organizer_mode: OrganizerMode,
        organizers: Iterable[str],
        selected_organizer_indices: Iterable[int] = (0,),
    ) -> None:
        s = self.state
        s.organizer_mode = organizer_mode
        s.organizers = sanitize_names(organizers, limit=config.ORGANIZER_LIMIT)

        valid = [i for i in selected_organizer_indices if 0 <= i < len(s.organizers)]
        limit = 2 if organizer_mode == "double" else 1
        s.selected_organizer_indices = valid[:limit]

        organizers_now = self.organizer_set()
        s.forced_players = [p for p in s.forced_players if p not in organizers_now][
            : self.forced_players_limit()
        ]
        self._clean_forced_player_teams()
        s.excluded_players = [p for p in s.excluded_players if p not in organizers_now]
        self._refresh_auto_forced()

    def set_forced_players(
        self,
        forced_players: Iterable[str],
        forced_player_teams: Mapping[str, str] | None = None,
    ) -> None:
        s = self.state
        teams = forced_player_teams or {}
        organizers = self.organizer_set()
        unique: List[str] = []
        for player in forced_players:
            if player in s.participants and player not in organizers and player not in unique:
                unique.append(player)

        s.forced_players = unique[: self.forced_players_limit()]
        s.forced_player_teams = {p: teams.get(p, "none") for p in s.forced_players}
        self._refresh_auto_forced()

    def set_excluded_players(self, excluded_players: Iterable[str]) -> None:
        s = self.state
        organizers = self.organizer_set()
        unique: List[str] = []
        for player in excluded_players:
            if player in s.participants and player not in organizers and player not in unique:
                unique.append(player)

        s.excluded_players = unique
        self._refresh_auto_forced()

    def set_draw_settings(self, miss_threshold: int, enable_auto_force: bool) -> None:
        if miss_threshold < 1:
            raise RouletteError("miss_threshold must be at least 1")
        self.state.miss_threshold = miss_threshold
        self.state.enable_auto_force = enable_auto_force
        self._refresh_auto_forced()

    # ── 抽選ロジック ───────────────────────────────────────────────────────────

    def compute_auto_forced_players(
        self,
        manual_forced: List[str],
        excluded_players: List[str] | None = None,
    ) -> List[str]:
        s = self.state
        if not s.enable_auto_force or not s.participants:
            return []

        excluded_set = set(excluded_players or [])
        organizers = self.organizer_set()
        participant_counts = [
            s.participation_counts.get(p, 0)
            for p in s.participants
            if p not in organizers
        ]
        if not participant_counts:
            return []

        median_count = statistics.median(participant_counts)
        threshold = median_count - self.auto_force_median_gap

        auto_forced = [
            p
            for p in s.participants
            if p not in organizers
            and p not in manual_forced
            and p not in s.last_players
            and p not in excluded_set
            and s.miss_counts.get(p, 0) < s.miss_threshold
            and s.participation_counts.get(p, 0) <= threshold
        ]
        auto_forced.sort(key=lambda p: (s.participation_counts.get(p, 0), p))
        if self.auto_force_max_per_draw > 0:
            auto_forced = auto_forced[: self.auto_force_max_per_draw]
        return auto_forced

    def validate_draw_mode(self, mode: DrawMode) -> None:
        s = self.state
        if s.organizer_mode == "single" and mode not in ("standard_3", "standard_4"):
            raise RouletteError("single organizer mode supports only standard draws")

        if s.organizer_mode == "double" and mode not in ("hosts_vs_duo", "hosts_split_pairs"):
            raise RouletteError("double organizer mode supports only 2-player draws")

        if s.organizer_mode == "double" and len(self.active_organizers()) < 2:
            raise RouletteError("two organizers are required")

    def _forced_team_counts(self) -> Tuple[List[str], int, int]:
        """有効な手動強制プレイヤーと、チームA・B指定の人数を返す。"""
        s = self.state
        organizers = self.organizer_set()
        effective_forced = [
            p for p in s.forced_players if p in s.participants and p not in organizers
        ]
        team_a_forced_count = sum(
            1 for p in effective_forced if s.forced_player_teams.get(p) == "A"
        )
        team_b_forced_count = sum(
            1 for p in effective_forced if s.forced_player_teams.get(p) == "B"
        )
        return effective_forced, team_a_forced_count, team_b_forced_count

    def validate_forced_counts(self, mode: DrawMode) -> None:
        """手動強制の人数が、チームごとの枠と全体の枠に収まっているか確かめる。"""
        team_a_slots, team_b_slots = get_team_slots(mode)
        total_slots = team_a_slots + team_b_slots
        effective_forced, team_a_forced_count, team_b_forced_count = self._forced_team_counts()

        if team_a_forced_count > team_a_slots:
            raise RouletteError(
                f"チームAの強制人数（{team_a_forced_count}人）が抽選枠（{team_a_slots}人）を超えています"
            )
        if team_b_forced_count > team_b_slots:
            raise RouletteError(
                f"チームBの強制人数（{team_b_forced_count}人）が抽選枠（{team_b_slots}人）を超えています"
            )
        if len(effective_forced) > total_slots:
            raise RouletteError(
                f"{total_slots}人抽選では手動強制は{total_slots}人以内にしてください（現在{len(effective_forced)}人選択中）"
            )

    def select_players(self, mode: DrawMode):
        """
        チームA・チームBのスロットを埋めて返す。
        戻り値: (selected_ordered, spin_order, selection_reasons)
        selected_ordered は [チームA選手..., チームB選手...] の順。
        """
        s = self.state
        rng = self.rng
        selection_reasons: Dict[str, str] = {}
        team_a_slots, team_b_slots = get_team_slots(mode)

        organizers = self.organizer_set()

        # 有効な手動強制プレイヤー一覧
        all_manual_forced = [
            p for p in s.forced_players if p in s.participants and p not in organizers
        ]

        # チーム指定別に分離
        team_a_forced = [
            p for p in all_manual_forced if s.forced_player_teams.get(p) == "A"
        ][:team_a_slots]
        team_b_forced = [
            p for p in all_manual_forced if s.forced_player_teams.get(p) == "B"
        ][:team_b_slots]

        assigned_set = set(team_a_forced + team_b_forced)

        no_team_forced = [
            p
            for p in all_manual_forced
            if s.forced_player_teams.get(p, "none") == "none" and p not in assigned_set
        ]

        team_a: List[str] = list(team_a_forced)
        team_b: List[str] = list(team_b_forced)
        selected_set: set[str] = set(team_a + team_b)

        for p in team_a + team_b:
            selection_reasons[p] = REASON_MANUAL

        # チーム指定なし強制プレイヤーを空きスロットに割り当て
        for p in no_team_forced:
            if len(team_a) < team_a_slots:
                team_a.append(p)
            elif len(team_b) < team_b_slots:
                team_b.append(p)
            else:
                break
            selected_set.add(p)
            selection_reasons[p] = REASON_MANUAL

        def fill_slots(candidates: List[str], reason: str) -> None:
            for p in candidates:
                if p in selected_set:
                    continue
                if len(team_a) < team_a_slots:
                    team_a.append(p)
                    selected_set.add(p)
                    selection_reasons[p] = reason
                elif len(team_b) < team_b_slots:
                    team_b.append(p)
                    selected_set.add(p)
                    selection_reasons[p] = reason
                if len(team_a) >= team_a_slots and len(team_b) >= team_b_slots:
                    break

        # 前回参加者を除いた候補
        non_prev_pool = [
            p
            for p in s.participants
            if p not in organizers
            and p not in s.last_players
            and p not in selected_set
            and p not in s.excluded_players
        ]

        guaranteed = [p for p in non_prev_pool if s.miss_counts.get(p, 0) >= s.miss_threshold]
        fill_slots(guaranteed, REASON_MISS)

        auto_forced = self.compute_auto_forced_players(all_manual_forced, list(selected_set))
        fill_slots(auto_forced, REASON_MEDIAN_GAP)

        pool = [p for p in non_prev_pool if p not in selected_set]
        rng.shuffle(pool)
        fill_slots(pool, REASON_RANDOM)

        if len(team_a) < team_a_slots or len(team_b) < team_b_slots:
            prev_pool = [
                p
                for p in s.last_players
                if p not in organizers
                and p not in selected_set
                and p not in s.excluded_players
            ]
            rng.shuffle(prev_pool)
            fill_slots(prev_pool, REASON_PREV_ROUND)

        if len(team_a) < team_a_slots or len(team_b) < team_b_slots:
            raise RouletteError("not enough eligible participants")

        selected_ordered = team_a + team_b
        spin_order = selected_ordered.copy()
        rng.shuffle(spin_order)
        return selected_ordered, spin_order, selection_reasons

    def build_result(self, mode: DrawMode, selected: List[str]) -> RouletteResult:
        """selected は [チームA選手..., チームB選手...] の順で受け取る。"""
        current_organizers = self.active_organizers()

        if mode == "standard_3":
            team_a_players = [selected[0]]
            if current_organizers:
                team_a_players = [current_organizers[0], selected[0]]
            return RouletteResult(
                kind=mode,
                teams=[
                    ResultTeam(label="チームA", players=team_a_players),
                    ResultTeam(label="チームB", players=[selected[1], selected[2]]),
                ],
            )

        if mode == "standard_4":
            return RouletteResult(
                kind=mode,
                teams=[
                    ResultTeam(label="チームA", players=[selected[0], selected[1]]),
                    ResultTeam(label="チームB", players=[selected[2], selected[3]]),
                ],
            )

        if mode == "hosts_vs_duo":
            return RouletteResult(
                kind=mode,
                teams=[
                    ResultTeam(label="主催チーム", players=current_organizers[:2]),
                    ResultTeam(label="挑戦者チーム", players=selected[:2]),
                ],
            )

        # hosts_split_pairs
        return RouletteResult(
            kind=mode,
            teams=[
                ResultTeam(
                    label=f"{current_organizers[0]}チーム",
                    players=[current_organizers[0], selected[0]],
                ),
                ResultTeam(
                    label=f"{current_organizers[1]}チーム",
                    players=[current_organizers[1], selected[1]],
                ),
            ],
        )

    def apply_draw_result(
        self,
        selected: List[str],
        spin_order: List[str],
        selection_reasons: Dict[str, str],
        result: RouletteResult,
    ) -> None:
        s = self.state
        organizers = self.organizer_set()
        new_miss: Dict[str, int] = {}
        new_participation_counts: Dict[str, int] = {}

        for player in s.participants:
            if player in organizers:
                new_miss[player] = s.miss_counts.get(player, 0)
                new_participation_counts[player] = s.participation_counts.get(player, 0)
                continue

            new_miss[player] = 0 if player in selected else s.miss_counts.get(player, 0) + 1
            new_participation_counts[player] = s.participation_counts.get(player, 0) + (
                1 if player in selected else 0
            )

        s.prev_players = s.last_players
        s.last_players = selected
        s.spin_order = spin_order
        s.miss_counts = new_miss
        s.participation_counts = new_participation_counts
        s.auto_forced_players = self.compute_auto_forced_players(s.forced_players)
        s.last_selection_reasons = {
            player: selection_reasons[player]
            for player in selected
            if player in selection_reasons
        }
        for key in compute_team_pair_keys(result):
            s.pair_counts[key] = s.pair_counts.get(key, 0) + 1
        s.result = result
        s.round_id = self._new_id()
        s.phase = "spinning"
        s.history.append(
            DrawRecord(
                round_id=s.round_id,
                drawn_at=self._clock(),
                result=result,
                selected=list(selected),
                organizers=self.active_organizers(),
                participants=list(s.participants),
                reasons=dict(s.last_selection_reasons),
            )
        )

    def draw(self, mode: DrawMode) -> RouletteResult:
        """抽選して結果を記録する (旧 API の POST /draw)。

        記録後の phase は "spinning"。演出を終えたら presentation_complete を呼ぶ。
        round_id は self.state.round_id で得られる。
        """
        self.validate_draw_mode(mode)
        self.validate_forced_counts(mode)

        s = self.state
        team_a_slots, team_b_slots = get_team_slots(mode)
        _, team_a_forced_count, team_b_forced_count = self._forced_team_counts()
        # 全スロットが強制チーム固定で埋まっている場合のみ、やり直しをしない
        all_slots_fixed = (
            team_a_forced_count >= team_a_slots and team_b_forced_count >= team_b_slots
        )
        for attempt in range(self.pair_retry_max + 1):
            selected, spin_order, selection_reasons = self.select_players(mode)
            result = self.build_result(mode, selected)
            if all_slots_fixed:
                break
            # 各チームの同チーム組み合わせの出現回数の最大値で判定する。
            # 確率 1/(count+1) で採用、最終試行は強制採用
            count = max(
                (s.pair_counts.get(k, 0) for k in compute_team_pair_keys(result)),
                default=0,
            )
            if (
                count == 0
                or attempt == self.pair_retry_max
                or self.rng.random() < 1 / (count + 1)
            ):
                break
        self.apply_draw_result(selected, spin_order, selection_reasons, result)
        return result

    def presentation_complete(self, round_id: str) -> bool:
        if round_id != self.state.round_id:
            return False
        self.state.phase = "result"
        return True

    # ── 履歴 ───────────────────────────────────────────────────────────────────

    def delete_history_record(self, round_id: str) -> bool:
        """履歴から1件削除し、残りの履歴から集計値を再計算する。"""
        s = self.state
        remaining = [r for r in s.history if r.round_id != round_id]
        if len(remaining) == len(s.history):
            return False
        s.history = remaining

        current = set(s.participants)
        miss = {p: 0 for p in s.participants}
        counts = {p: 0 for p in s.participants}
        for rec in remaining:
            skip = set(rec.organizers)
            picked = set(rec.selected)
            for p in rec.participants:
                if p not in current or p in skip:
                    continue
                if p in picked:
                    miss[p] = 0
                    counts[p] += 1
                else:
                    miss[p] += 1
        s.miss_counts = miss
        s.participation_counts = counts

        self._recompute_pair_counts()

        def alive(names: List[str]) -> List[str]:
            return [p for p in names if p in current]

        s.last_players = alive(remaining[-1].selected) if remaining else []
        s.prev_players = alive(remaining[-2].selected) if len(remaining) > 1 else []
        s.last_selection_reasons = dict(remaining[-1].reasons) if remaining else {}
        s.spin_order = []
        s.result = remaining[-1].result if remaining else None
        s.round_id = remaining[-1].round_id if remaining else None
        s.phase = "result" if remaining else "idle"
        s.auto_forced_players = self.compute_auto_forced_players(s.forced_players)
        return True

    def delete_history(self, round_id: str) -> None:
        """旧 API の DELETE /history/{round_id} と同じ検査つきで削除する。"""
        if self.state.phase == "spinning":
            raise RouletteError("抽選演出中は削除できません")
        if not self.delete_history_record(round_id):
            raise NotFoundError("指定した抽選結果が見つかりません")
