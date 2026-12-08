"""bot が出す文面をまとめたファイル。

口調を変えたいときは、Messages を継承したクラスを作り、変えたい文面だけを上書きして
TONES に登録する。環境変数 BOT_TONE でその名前を指定すると切り替わる。

{名前} の部分は、表示のときに値が入る。
"""

from __future__ import annotations


class Messages:
    # ── 共通 ───────────────────────────────────────────────────────────────────
    guild_only = "このコマンドはサーバー内でのみ使えます。"
    guild_not_allowed = "このサーバーでは使えない設定になっています。"
    not_operator = "この操作は、操作者だけが行えます。"
    unexpected_error = "エラーが発生しました。時間をおいてもう一度試してください。"
    busy = "ほかの操作を処理中です。少し待ってからもう一度試してください。"

    # ── コマンド一覧 ───────────────────────────────────────────────────────────
    help_title = "コマンド一覧"
    help_everyone = "**だれでも使えるコマンド**"
    help_operator = "**操作者が使えるコマンド**"
    help_operator_hidden = "このほかに、操作者だけが使えるコマンドがあります。"
    help_entry = "{command} — {description}"

    # ── マニュアル ─────────────────────────────────────────────────────────────
    # {/roulette 参加} のように書いたところは、押すと入力欄に入るコマンドのリンクになる。
    # 存在しないコマンドを書くとテストが失敗する。
    manual_title = "使い方マニュアル"
    manual_everyone_title = "参加する人へ"
    manual_everyone = (
        "**参加する**\n"
        "参加パネルの「参加する」ボタンを押すか、{/roulette 参加} を使います。"
        "抜けるときは「退出する」ボタンか {/roulette 退出} です。\n\n"
        "**抽選されたら**\n"
        "操作者が抽選すると、2対2 のチームが発表され、選ばれた4人にメンションが届きます。\n\n"
        "**選ばれやすさ**\n"
        "落選が続いた人や、参加回数が少ない人ほど、次に選ばれやすくなります。"
        "同じ組み合わせも、なるべく続かないようになっています。\n\n"
        "**操作者になりたいとき**\n"
        "{/roulette 操作者申請} で申請し、操作者かオーナーの承認を待ちます。"
        "今の操作者は {/roulette 操作者一覧} で確認できます。"
    )
    manual_operator_title = "操作者へ: 開催の流れ"
    manual_operator = (
        "**1. 開催の準備**\n"
        "{/roulette 新規開催} で前回の参加者と記録をリセットし、"
        "{/roulette 参加パネル} で参加受付のメッセージを出します。\n\n"
        "**2. 抽選する**\n"
        "{/roulette 抽選} で 2対2 のチームを決めます。試合のたびに繰り返します。"
        "参加者の状況は {/roulette 参加者一覧} で見られます。\n\n"
        "**3. 必要なら調整する**\n"
        "必ず入れたい人は {/roulette 強制}、今回は外したい人は {/roulette 除外}。"
        "選ばれやすさのルールは {/roulette 設定}、今の状態は {/roulette 状態} で確認します。\n\n"
        "**4. 抽選をやり直す**\n"
        "間違えた抽選は {/roulette 履歴削除} で消せます。参加回数なども元に戻ります。\n\n"
        "**5. 縛りルーレット**\n"
        "{/縛り 追加} で縛りを登録しておき、{/縛り 抽選} で1つ決めます。\n\n"
        "**6. 操作者の交代**\n"
        "{/roulette 操作者譲渡} で引き継ぐか、{/roulette 操作者追加} で仲間を増やします。"
    )
    manual_footer = "コマンドの一覧は {/roulette コマンド一覧} で見られます。"

    # ── 参加パネル ─────────────────────────────────────────────────────────────
    panel_title = "抽選の参加受付"
    panel_description = "下のボタンで、抽選への参加・退出ができます。"
    panel_count_label = "参加者"
    panel_count_value = "{count} / {limit} 人"
    panel_join_button = "参加する"
    panel_leave_button = "退出する"
    panel_posted = "参加パネルを出しました。"

    # ── 参加・退出 ─────────────────────────────────────────────────────────────
    joined = "抽選に参加しました。"
    already_joined = "すでに参加しています。"
    full = "参加者が上限 ({limit} 人) に達しているため、参加できません。"
    left = "抽選から退出しました。"
    not_joined = "まだ参加していません。"
    bots_cannot_join = "bot は参加者にできません。"

    # ── 参加者の管理 (操作者) ─────────────────────────────────────────────────
    participant_added = "{user} を参加者に追加しました。"
    participant_already = "{user} はすでに参加しています。"
    participant_removed = "{user} を参加者から外しました。"
    participant_not_found = "その参加者は見つかりません。"
    participants_title = "参加者一覧 ({count} 人)"
    participants_empty = "まだ参加者はいません。"

    # ── 操作者の管理 ───────────────────────────────────────────────────────────
    operator_added = "{user} を操作者に登録しました。"
    operator_already = "{user} はすでに操作者です。"
    operator_removed = "{user} を操作者から外しました。"
    operator_not_found = "{user} は操作者に登録されていません。"
    operator_is_owner = "{user} は bot のオーナーなので、登録しなくても操作できます。"
    operators_title = "操作者一覧"
    operators_owner_label = "オーナー"
    operators_registered_label = "登録された操作者"
    operators_none = "なし"

    # ── 操作者の申請 ───────────────────────────────────────────────────────────
    op_request_already = "すでに操作者です。"
    op_request_owner = "あなたは bot のオーナーなので、申請しなくても操作できます。"
    op_request_posted = "{user} が操作者になることを申請しています。操作者かオーナーが判断してください。"
    op_request_approve_button = "承認する"
    op_request_deny_button = "見送る"
    op_request_approved = "{user} を操作者にしました (承認: {by})。"
    op_request_denied = "{user} の申請を見送りました (判断: {by})。"

    # ── 操作者の譲渡 ───────────────────────────────────────────────────────────
    op_transfer_owner = (
        "オーナーは譲渡できません。相手を操作者にするときは `/roulette 操作者追加` を使ってください。"
    )
    op_transfer_self = "自分には譲渡できません。"
    op_transfer_offer = (
        "{to} さん、{from_} さんから操作者の引き継ぎの申し出です。\n"
        "引き受けると、{from_} さんは操作者から外れます。"
    )
    op_transfer_accept_button = "引き受ける"
    op_transfer_decline_button = "断る"
    op_transfer_done = "{to} さんが操作者を引き継ぎました。{from_} さんは操作者から外れました。"
    op_transfer_declined = "{to} さんが引き継ぎを断りました。"
    op_transfer_not_target = "この申し出に答えられるのは、指名された人だけです。"
    op_transfer_stale = "{from_} さんはもう操作者ではないため、この申し出は無効になりました。"

    # ── 新規開催 ───────────────────────────────────────────────────────────────
    new_session_confirm = (
        "新しい開催を始めますか？\n"
        "参加者・参加回数・ミスカウント・抽選履歴・強制・除外・縛りの履歴が消えます。\n"
        "操作者・抽選設定・縛りの項目は残ります。この操作は取り消せません。"
    )
    new_session_confirm_button = "新しく開催する"
    new_session_cancel_button = "やめる"
    new_session_done = "新しい開催を始めました。参加者は空になっています。"
    new_session_announce = "新しい開催が始まりました。参加し直してください。"
    new_session_cancelled = "新規開催をやめました。"
    confirm_timeout = "時間切れのため、操作を取り消しました。"
    confirm_not_yours = "この確認は、コマンドを実行した人だけが操作できます。"

    # ── 抽選 ───────────────────────────────────────────────────────────────────
    busy_drawing = "抽選の演出中です。終わってからもう一度試してください。"
    draw_title_spinning = "抽選中…"
    draw_title_result = "抽選結果"
    draw_pending_slot = "？？？"
    draw_footer = "第 {number} 回 ・ 参加者 {count} 人"
    draw_mention = "選ばれた人: {mentions}"
    # 選ばれた理由 (コアの理由コード → 表示)。空文字なら表示しない。
    reason_labels = {
        "manual_check": "指定",
        "miss_3": "連続落選",
        "median_gap": "参加回数が少ない",
        "random": "",
        "exception_prev_round": "前回から補充",
    }

    # ── 強制・除外 ─────────────────────────────────────────────────────────────
    team_a = "チームA"
    team_b = "チームB"
    team_none = "指定なし"
    forced_added = "{user} を次回以降の抽選で必ず選ぶようにしました ({team})。"
    forced_full = "強制できるのは {limit} 人までです。"
    forced_removed = "{user} の強制を解除しました。"
    forced_not_found = "その人は強制されていません。"
    excluded_added = "{user} を抽選の対象から外しました。"
    excluded_removed = "{user} の除外を解除しました。"
    excluded_not_found = "その人は除外されていません。"

    # ── 設定・状態 ─────────────────────────────────────────────────────────────
    settings_updated = "設定を変更しました。"
    status_title = "抽選の状態"
    status_participants = "参加者"
    status_participants_value = "{count} 人 ・ 抽選 {draws} 回"
    status_miss_threshold = "ミス閾値"
    status_miss_threshold_value = "{value} 回連続で落選したら、次は必ず選ぶ"
    status_auto_force = "自動強制"
    status_auto_force_value_on = "オン (参加回数が中央値より {gap} 回以上少ない人を優先)"
    status_auto_force_value_off = "オフ"
    status_forced = "強制"
    status_excluded = "除外"
    status_auto_candidates = "次回の自動強制の候補"
    status_none = "なし"
    participant_stats = "参加 {count} 回 ・ 連続落選 {miss} 回"

    # ── 履歴 ───────────────────────────────────────────────────────────────────
    history_title = "抽選履歴 (新しい順・最大 {limit} 件)"
    history_empty = "まだ抽選していません。"
    history_entry = "**第 {number} 回** {time}\n{teams}"
    history_choice = "第 {number} 回: {teams}"
    history_delete_confirm = (
        "次の抽選結果を履歴から削除しますか？\n{entry}\n\n"
        "削除すると、参加回数・ミスカウント・組み合わせの回数を、残りの履歴から計算し直します。"
    )
    history_delete_button = "削除する"
    history_delete_cancel_button = "やめる"
    history_deleted = "抽選結果を削除し、集計を計算し直しました。"
    history_delete_cancelled = "削除をやめました。"

    # ── 縛りルーレット ─────────────────────────────────────────────────────────
    restriction_added = "縛り「{name}」を追加しました (重み {weight})。"
    restriction_duplicate = "縛り「{name}」はすでにあります。"
    restriction_too_many = "縛りは {limit} 件まで登録できます。"
    restriction_removed = "縛り「{name}」を削除しました。"
    restriction_not_found = "その縛りは見つかりません。"
    restriction_list_title = "縛りの一覧 ({count} 件)"
    restriction_list_empty = "まだ縛りがありません。`/縛り 追加` で登録してください。"
    restriction_list_header = "直近 {exclude} 回に出た縛りは、抽選から外します。"
    restriction_list_header_none = "直近に出た縛りも、抽選から外しません。"
    restriction_list_entry = "{index}. **{name}** ・ 重み {weight} ・ {count} 回{disabled}"
    restriction_disabled_mark = " ・ 無効"
    restriction_exclude_set = "直近 {count} 回に出た縛りを、抽選から外すようにしました。"
    restriction_exclude_off = "直近に出た縛りも、抽選から外さないようにしました。"
    restriction_spinning_title = "縛りを抽選中…"
    restriction_result_title = "縛りが決まりました"
    restriction_target_label = "対象"
    restriction_description_label = "内容"
    restriction_footer = "この開催で {count} 回目"

    # ── コアのエラー文 → 利用者向けの文 ───────────────────────────────────────
    core_errors = {
        "not enough eligible participants": "抽選できる参加者が足りません。参加者を増やすか、除外を見直してください。",
        "single organizer mode supports only standard draws": "この抽選モードは使えません。",
        "double organizer mode supports only 2-player draws": "この抽選モードは使えません。",
        "two organizers are required": "この抽選モードは使えません。",
        "miss_threshold must be at least 1": "ミス閾値は 1 以上にしてください。",
        "no eligible items": "抽選できる縛りがありません。項目を追加するか、有効にしてください。",
        "already spinning": "縛りルーレットを抽選中です。",
        "name is required": "名前を入力してください。",
        "weight must be between 1 and 5": "重みは 1〜5 で指定してください。",
    }

    def core_error(self, message: str) -> str:
        # 日本語のエラー文 (強制人数の超過など) は、そのまま見せる
        return self.core_errors.get(message, message)


TONES: dict[str, type[Messages]] = {
    "default": Messages,
}


def get_messages(tone: str) -> Messages:
    try:
        return TONES[tone]()
    except KeyError:
        raise ValueError(
            f"BOT_TONE={tone!r} は未対応です。使えるのは {', '.join(TONES)} です"
        ) from None
