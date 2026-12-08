class RouletteError(Exception):
    """抽選・設定の操作が受け付けられないときの例外 (旧 API の HTTP 400 に相当)。

    message は旧実装 (roulette-app-v2) のエラー文をそのまま保持する。
    利用者向けの表示文は、呼び出し側 (Discord bot など) で置き換える。
    """

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class NotFoundError(RouletteError):
    """指定した対象が見つからないときの例外 (旧 API の HTTP 404 に相当)。"""
