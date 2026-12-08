"""起動: python -m roulette_bot"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

from .config import ConfigError, Settings


def load_dotenv(path: Path) -> None:
    """ローカルで動かすとき用に、.env の KEY=VALUE を読む。既にある環境変数は上書きしない。"""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> int:
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    load_dotenv(Path(".env"))
    try:
        settings = Settings.from_env()
    except ConfigError as exc:
        logging.error("設定エラー: %s", exc)
        return 2

    from .bot import RouletteBot

    bot = RouletteBot(settings)
    # discord.py 側のログ設定は使わず、上の basicConfig に任せる
    bot.run(settings.token, log_handler=None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
