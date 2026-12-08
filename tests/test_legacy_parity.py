"""旧実装 (roulette-app-v2 の vtuber-roulette-api) とコアの挙動が一致することを確かめる。

同じシードと同じ操作列を両方に与え、各操作の応答 (成功/エラー文) と
操作後の状態全体を比べる。round_id (uuid4) と drawn_at (時刻) だけは
出現順の番号に置き換えて比べる。

旧実装の場所は環境変数 LEGACY_API_DIR で指定する。
未指定なら次の順に探し、どれもなければ skip する。
  1. <repo>/../roulette-app_new/vtuber-roulette-api  (配信用アプリの作業フォルダ)
  2. <repo>/roulette-app-v2/vtuber-roulette-api      (このリポジトリ内に置いた複製)

配信用アプリの抽選ルールを変えたら、ここでこのテストを流して食い違いがないか確かめる。
配信用アプリ側の主催の初期値 (draw_config.INITIAL_ORGANIZER) は、比べるときは無効にする。
"""

import importlib
import os
import random
import re
import sys
from pathlib import Path

import pytest

from roulette_core import (
    NotFoundError,
    RestrictionEngine,
    RestrictionItem,
    RouletteEngine,
    RouletteError,
)

REPO = Path(__file__).resolve().parents[1]


def _find_legacy_dir() -> Path:
    if os.environ.get("LEGACY_API_DIR"):
        return Path(os.environ["LEGACY_API_DIR"])
    candidates = [
        REPO.parent / "roulette-app_new" / "vtuber-roulette-api",
        REPO / "roulette-app-v2" / "vtuber-roulette-api",
    ]
    for path in candidates:
        if (path / "roulette" / "router.py").exists():
            return path
    return candidates[0]


LEGACY_DIR = _find_legacy_dir()

pytestmark = pytest.mark.skipif(
    not (LEGACY_DIR / "roulette" / "router.py").exists(),
    reason=f"legacy API not found at {LEGACY_DIR}",
)

SCENARIOS = int(os.environ.get("PARITY_SCENARIOS", "400"))
OPS_PER_SCENARIO = 80

NAMES = list("ABCDEFGHIJKL") + [" A ", "", "H1", "H2"]
MODES = ["standard_3", "standard_4", "hosts_vs_duo", "hosts_split_pairs"]
ITEM_IDS = ["i1", "i2", "i3", "i4", "i5", "i6"]


# ── 操作列の生成 ─────────────────────────────────────────────────────────────


def generate_ops(seed: int):
    g = random.Random(seed * 7919 + 1)
    ops = []
    for _ in range(OPS_PER_SCENARIO):
        kind = g.choices(
            ["participants", "organizer_config", "forced", "excluded", "draw_settings",
             "draw", "complete", "delete_history", "reset",
             "r_items", "r_spin", "r_complete", "r_exclude", "r_reset"],
            weights=[6, 3, 4, 3, 3, 14, 10, 4, 1, 2, 4, 3, 2, 1],
        )[0]
        if kind == "participants":
            ops.append((kind, [g.choice(NAMES) for _ in range(g.randint(0, 14))]))
        elif kind == "organizer_config":
            ops.append((
                kind,
                g.choice(["single", "double"]),
                [g.choice(NAMES) for _ in range(g.randint(0, 3))],
                [g.randint(-1, 3) for _ in range(g.randint(0, 3))],
            ))
        elif kind == "forced":
            players = [g.choice(NAMES) for _ in range(g.randint(0, 6))]
            teams = {p: g.choice(["A", "B", "none", "X"]) for p in players if g.random() < 0.7}
            ops.append((kind, players, teams))
        elif kind == "excluded":
            ops.append((kind, [g.choice(NAMES) for _ in range(g.randint(0, 4))]))
        elif kind == "draw_settings":
            ops.append((kind, g.randint(0, 4), g.random() < 0.6))
        elif kind == "draw":
            mode = g.choice(MODES) if g.random() < 0.3 else g.choice(MODES[:2])
            ops.append((kind, mode))
        elif kind in ("complete", "r_complete"):
            ops.append((kind, g.random() < 0.85))  # True: 現在の round_id、False: 不正な id
        elif kind == "delete_history":
            ops.append((kind, g.randint(-1, 6)))  # 履歴の位置。範囲外は存在しない id
        elif kind == "r_items":
            ids = g.sample(ITEM_IDS, g.randint(0, len(ITEM_IDS)))
            ops.append((kind, [
                dict(id=i, name=f"n-{i}", enabled=g.random() < 0.8,
                     weight=g.randint(0, 6), use_count=g.randint(0, 2))
                for i in ids
            ]))
        elif kind == "r_spin":
            ops.append((kind, g.choice(["", "チームA", "全員"])))
        elif kind == "r_exclude":
            ops.append((kind, g.randint(-1, 4)))
        else:
            ops.append((kind,))
    return ops


# ── 旧実装と新実装の実行 ─────────────────────────────────────────────────────


def load_legacy():
    sys.path.insert(0, str(LEGACY_DIR))
    try:
        mods = {
            name: importlib.import_module(name)
            for name in ("roulette.logic", "roulette.router", "roulette.models",
                         "restriction.router", "restriction.models")
        }
    finally:
        sys.path.remove(str(LEGACY_DIR))
    # 主催の初期値 (配信用アプリだけの設定) は、比べるときは使わない
    mods["roulette.logic"].INITIAL_ORGANIZER = ""
    return mods


class LegacyRunner:
    def __init__(self, mods, seed):
        from fastapi import HTTPException

        self.HTTPException = HTTPException
        self.m = mods
        mods["roulette.logic"].reset_state()
        mods["restriction.router"].restriction_state = mods["restriction.models"].RestrictionState()
        random.seed(seed)

    @property
    def rs(self):
        return self.m["roulette.logic"].state

    @property
    def xs(self):
        return self.m["restriction.router"].restriction_state

    def run(self, op):
        rm, rr = self.m["roulette.models"], self.m["roulette.router"]
        xm, xr = self.m["restriction.models"], self.m["restriction.router"]
        kind = op[0]
        try:
            if kind == "participants":
                out = rr.set_participants(rm.ParticipantsRequest(participants=op[1]))
            elif kind == "organizer_config":
                out = rr.set_organizer_config(rm.OrganizerConfigRequest(
                    organizer_mode=op[1], organizers=op[2], selected_organizer_indices=op[3]))
            elif kind == "forced":
                out = rr.set_forced_players(rm.ForcedPlayersRequest(
                    forced_players=op[1], forced_player_teams=op[2]))
            elif kind == "excluded":
                out = rr.set_excluded_players(rm.ExcludedPlayersRequest(excluded_players=op[1]))
            elif kind == "draw_settings":
                out = rr.set_draw_settings(rm.DrawSettingsRequest(
                    miss_threshold=op[1], enable_auto_force=op[2]))
            elif kind == "draw":
                res = rr.draw(rm.DrawRequest(mode=op[1]))
                out = {"round_id": res["round_id"], "result": res["result"].model_dump()}
            elif kind == "complete":
                rid = self.rs.round_id if op[1] else "bogus"
                out = rr.presentation_complete(rm.PresentationCompleteRequest(round_id=rid or "none"))
            elif kind == "delete_history":
                hist = self.rs.history
                rid = hist[op[1]].round_id if 0 <= op[1] < len(hist) else "missing"
                out = rr.delete_history(rid)
            elif kind == "reset":
                out = rr.reset()
            elif kind == "r_items":
                out = xr.set_restriction_items(xm.RestrictionItemsRequest(
                    items=[xm.RestrictionItem(**d) for d in op[1]]))
            elif kind == "r_spin":
                out = xr.restriction_spin(xm.RestrictionSpinRequest(target=op[1]))
            elif kind == "r_complete":
                rid = self.xs.round_id if op[1] else "bogus"
                out = xr.restriction_presentation_complete(
                    xm.RestrictionPresentationCompleteRequest(round_id=rid or "none"))
            elif kind == "r_exclude":
                out = xr.set_restriction_exclude_recent(
                    xm.RestrictionExcludeRecentRequest(exclude_recent_count=op[1]))
            elif kind == "r_reset":
                out = xr.restriction_reset()
            else:
                raise AssertionError(kind)
        except self.HTTPException as exc:
            out = {"error": exc.status_code, "detail": exc.detail}
        return out, self.rs.model_dump(), self.xs.model_dump()


class CoreRunner:
    def __init__(self, seed):
        rng = random.Random(seed)  # 旧実装と同じく、2つのエンジンで乱数列を共有する
        self.r = RouletteEngine(rng=rng)
        self.x = RestrictionEngine(rng=rng)

    def run(self, op):
        r, x = self.r, self.x
        kind = op[0]
        try:
            if kind == "participants":
                r.set_participants(op[1])
                out = {"ok": True}
            elif kind == "organizer_config":
                r.set_organizer_config(op[1], op[2], op[3])
                out = {"ok": True}
            elif kind == "forced":
                r.set_forced_players(op[1], op[2])
                out = {"ok": True}
            elif kind == "excluded":
                r.set_excluded_players(op[1])
                out = {"ok": True}
            elif kind == "draw_settings":
                r.set_draw_settings(op[1], op[2])
                out = {"ok": True}
            elif kind == "draw":
                res = r.draw(op[1])
                out = {"round_id": r.state.round_id, "result": res.model_dump()}
            elif kind == "complete":
                rid = r.state.round_id if op[1] else "bogus"
                ok = r.presentation_complete(rid or "none")
                out = {"ok": True} if ok else {"ok": False, "reason": "round_id_mismatch"}
            elif kind == "delete_history":
                hist = r.state.history
                rid = hist[op[1]].round_id if 0 <= op[1] < len(hist) else "missing"
                r.delete_history(rid)
                out = {"ok": True}
            elif kind == "reset":
                r.reset()
                out = {"ok": True}
            elif kind == "r_items":
                x.set_items([RestrictionItem(**d) for d in op[1]])
                out = {"ok": True}
            elif kind == "r_spin":
                out = {"round_id": x.spin(op[1])}
            elif kind == "r_complete":
                rid = x.state.round_id if op[1] else "bogus"
                ok = x.presentation_complete(rid or "none")
                out = {"ok": True} if ok else {"ok": False, "reason": "round_id_mismatch"}
            elif kind == "r_exclude":
                x.set_exclude_recent(op[1])
                out = {"ok": True}
            elif kind == "r_reset":
                x.reset()
                out = {"ok": True}
            else:
                raise AssertionError(kind)
        except NotFoundError as exc:
            out = {"error": 404, "detail": exc.message}
        except RouletteError as exc:
            out = {"error": 400, "detail": exc.message}
        return out, r.state.model_dump(), x.state.model_dump()


# ── 比較 ─────────────────────────────────────────────────────────────────────

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class Normalizer:
    """uuid を出現順の番号に、drawn_at を固定値に置き換える。"""

    def __init__(self):
        self.ids: dict[str, str] = {}

    def __call__(self, obj):
        if isinstance(obj, dict):
            return {k: ("<time>" if k == "drawn_at" else self(v)) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self(v) for v in obj]
        if isinstance(obj, str) and UUID_RE.match(obj):
            return self.ids.setdefault(obj, f"<id{len(self.ids)}>")
        return obj


@pytest.fixture(scope="module")
def legacy_mods():
    print(f"\nlegacy API: {LEGACY_DIR}")
    return load_legacy()


def test_legacy_parity(legacy_mods):
    draws = errors = 0
    for seed in range(SCENARIOS):
        ops = generate_ops(seed)
        legacy, core = LegacyRunner(legacy_mods, seed), CoreRunner(seed)
        norm_l, norm_c = Normalizer(), Normalizer()
        for step, op in enumerate(ops):
            got_l = norm_l(legacy.run(op))
            got_c = norm_c(core.run(op))
            assert got_c == got_l, f"seed={seed} step={step} op={op}"
            if op[0] == "draw":
                draws += 1
                errors += "error" in got_l[0]
    # 抽選が十分な回数、成功と失敗の両方で比べられていること
    assert draws - errors > SCENARIOS * 5
    assert errors > 0
