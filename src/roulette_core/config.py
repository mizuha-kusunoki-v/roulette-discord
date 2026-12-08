"""抽選ポリシーの既定値 (roulette-app-v2 の draw_config.py と同じ値)。

RouletteEngine の引数で上書きできる。
自動強制の有効/無効は RouletteState.enable_auto_force で切り替える。
"""

# 参加回数が「中央値 - AUTO_FORCE_MEDIAN_GAP」以下の人が自動強制の対象。
AUTO_FORCE_MEDIAN_GAP = 2

# 1回の抽選で自動強制する最大人数。0 は無制限。
AUTO_FORCE_MAX_PER_DRAW = 2

# 同じ対戦組み合わせが出たときの、引き直しの最大回数。
PAIR_RETRY_MAX = 10

# 参加者数の上限 (コア側)。
PARTICIPANT_LIMIT = 1000

# 主催の登録数の上限。
ORGANIZER_LIMIT = 10
