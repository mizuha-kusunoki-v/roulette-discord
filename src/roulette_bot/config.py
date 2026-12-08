"""環境変数から読む設定。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping


class ConfigError(Exception):
    pass


def _int_list(raw: str, name: str) -> tuple[int, ...]:
    values = []
    for part in raw.replace(" ", "").split(","):
        if not part:
            continue
        if not part.isdigit():
            raise ConfigError(f"{name} には数字の ID をカンマ区切りで書いてください: {part!r}")
        values.append(int(part))
    return tuple(values)


def _bool(raw: str, name: str) -> bool:
    v = raw.strip().lower()
    if v in ("1", "true", "yes", "on"):
        return True
    if v in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} は true か false で指定してください: {raw!r}")


@dataclass(frozen=True)
class Settings:
    token: str = field(repr=False)
    guild_ids: tuple[int, ...]
    owner_ids: frozenset[int] = frozenset()
    data_dir: Path = Path("data")
    participant_limit: int = 200
    mention_selected: bool = True
    tone: str = "default"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        token = env.get("DISCORD_TOKEN", "").strip()
        if not token:
            raise ConfigError("DISCORD_TOKEN が設定されていません")

        guild_ids = _int_list(env.get("GUILD_IDS", ""), "GUILD_IDS")
        if not guild_ids:
            raise ConfigError("GUILD_IDS (bot を使うサーバーの ID) が設定されていません")

        limit_raw = env.get("PARTICIPANT_LIMIT", "200").strip()
        if not limit_raw.isdigit() or not 4 <= int(limit_raw) <= 1000:
            raise ConfigError("PARTICIPANT_LIMIT は 4〜1000 の整数で指定してください")

        return cls(
            token=token,
            guild_ids=guild_ids,
            owner_ids=frozenset(_int_list(env.get("OWNER_IDS", ""), "OWNER_IDS")),
            data_dir=Path(env.get("DATA_DIR", "data")),
            participant_limit=int(limit_raw),
            mention_selected=_bool(env.get("MENTION_SELECTED", "true"), "MENTION_SELECTED"),
            tone=env.get("BOT_TONE", "default").strip() or "default",
        )
