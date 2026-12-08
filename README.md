# roulette-discord

配信用の「チーム対戦メンバー抽選ツール」([roulette-app-v2](https://github.com/mizuha-kusunoki-v/roulette-app-v2)) と同じ抽選を、配信外でも Discord サーバー内で使うための bot です。

- サーバーのメンバーが、ボタンかコマンドで参加・退出できます。
- 操作者が、参加者の中から **2対2** のチームを抽選します。抽選のルール (連続落選の救済・参加回数の少ない人の優先・同じ組み合わせの抑制など) は配信版と同じです。
- 縛りルーレットも使えます。
- 開催ごとに、参加者と抽選の記録をリセットできます。
- データはサーバーごとに SQLite に保存するので、bot を再起動しても消えません。

配信版にある「主催」(抽選に出るが、抽選の対象にならない人) は、この bot では使いません。全員が同じ立場の参加者です。

---

## 1. Discord bot を作る

1. [Discord Developer Portal](https://discord.com/developers/applications) で **New Application** を押し、名前を付けて作ります。
2. **Bot** のページで **Reset Token** を押し、表示されたトークンを控えます。これが `DISCORD_TOKEN` です。**他人に見せたり、リポジトリに載せたりしないでください。** 漏れたら、すぐに Reset Token で作り直します。
3. 同じ **Bot** のページで、次のように設定します。
   - **Public Bot**: オフ (自分以外が bot を招待できないようにする)
   - **Privileged Gateway Intents** (Presence / Server Members / Message Content): **すべてオフ**。この bot は使いません。
4. **General Information** のページの **Application ID** を控えます。招待 URL に使います。

Discord アプリの所有者は、自動的にこの bot の「オーナー」になります (チームで作った場合は、チームのメンバー全員)。

## 2. サーバーに招待する

次の URL の `APPLICATION_ID` を、控えた Application ID に置き換えて、ブラウザで開きます。

```
https://discord.com/oauth2/authorize?client_id=APPLICATION_ID&scope=bot%20applications.commands&permissions=84992
```

- スコープ: `bot` と `applications.commands` (スラッシュコマンドに必要)
- 権限 (`84992`): チャンネルを見る / メッセージを送信 / 埋め込みリンク / メッセージ履歴を読む
  - 管理者権限や `@everyone` へのメンション権限は不要です。

### サーバー ID を調べる

Discord の **ユーザー設定 → 詳細設定 → 開発者モード** をオンにし、サーバーのアイコンを右クリックして **サーバー ID をコピー** を選びます。これが `GUILD_IDS` です。

## 3. ミニPC (Ubuntu + Docker) で動かす

Docker Engine と Docker Compose プラグインが入っている前提です。bot は Discord へ接続しに行くだけなので、ポートの公開やルーターの設定は不要です。

```bash
git clone https://github.com/mizuha-kusunoki-v/roulette-discord.git
cd roulette-discord

cp .env.example .env
chmod 600 .env
nano .env          # DISCORD_TOKEN と GUILD_IDS を書く

# データの置き場所。コンテナは UID 10001 で動くので、書き込めるようにする
mkdir -p data
sudo chown 10001:10001 data

docker compose up -d --build
docker compose logs -f     # "ready as ..." が出れば起動完了 (Ctrl+C で抜ける)
```

起動すると、`GUILD_IDS` のサーバーに `/roulette` と `/縛り` のコマンドが登録されます。

### 設定 (`.env`)

| 名前 | 必須 | 内容 |
|---|---|---|
| `DISCORD_TOKEN` | ○ | bot のトークン |
| `GUILD_IDS` | ○ | bot を使うサーバーの ID。カンマ区切りで複数指定できる。ここにないサーバーでは動かない |
| `OWNER_IDS` | | オーナーに加えるユーザーの ID (カンマ区切り) |
| `PARTICIPANT_LIMIT` | | 参加者の上限。既定は 200 |
| `MENTION_SELECTED` | | 抽選で選ばれた人にメンションするか。既定は `true` |
| `BOT_TONE` | | 文面の口調。既定は `default` (「8. 文面・口調を変える」を参照) |
| `LOG_LEVEL` | | ログの詳しさ。既定は `INFO` |

### よく使う操作

```bash
docker compose ps                  # 動いているか確認
docker compose logs --tail 100     # 直近のログ
docker compose restart             # 再起動 (.env を変えたとき)
docker compose down                # 停止

# 更新
git pull
docker compose up -d --build
```

### バックアップ

データは `data/roulette.db` の1ファイルです (動作中は `roulette.db-wal` なども一緒にできます)。止めてからコピーするのが確実です。

```bash
docker compose stop
cp data/roulette.db ~/roulette-backup-$(date +%Y%m%d).db
docker compose start
```

### コンテナの安全設定

`compose.yaml` で次のようにしています。

- root ではなく UID 10001 で実行
- ルートファイルシステムは読み取り専用 (`read_only`)。書き込めるのは `/data` と `/tmp` (tmpfs) だけ
- Linux のケーパビリティをすべて外す (`cap_drop: ALL`)、権限昇格を禁止 (`no-new-privileges`)
- ポートは公開しない
- ログは 10MB × 3 ファイルまで

---

## 4. 権限

| 立場 | できること |
|---|---|
| だれでも | 参加・退出 (ボタンまたはコマンド)、コマンド一覧・操作者一覧を見る、操作者になる申請 |
| 操作者 | 抽選、参加者・強制・除外・設定・履歴の管理、新規開催、縛りルーレット、操作者の登録・解除・申請の承認、自分の操作者の譲渡 |
| オーナー | 操作者と同じ (譲渡を除く)。登録しなくても常に操作できる |

- オーナーは、Discord アプリの所有者と `OWNER_IDS` の人です。
- 操作者は、サーバーごとに別です。操作者になるには、次の3つの方法があります。
  - オーナーか操作者が `/roulette 操作者追加` で登録する。
  - 本人が `/roulette 操作者申請` で申請し、オーナーか操作者が「承認する」を押す。
  - 操作者が `/roulette 操作者譲渡` で指名し、指名された人が「引き受ける」を押す (譲渡した人は操作者から外れる)。
- 申請と譲渡のボタンは、bot を再起動した後でも押せます。
- 今だれが操作者かは、だれでも `/roulette 操作者一覧` で確認できます。
- 権限は、コマンドを実行した人のユーザー ID で bot 自身が判定します。サーバー側のコマンド権限の設定を変えても、操作者以外は操作できません。

## 5. 使い方の流れ

1. 操作者が `/roulette 参加パネル` で、参加ボタン付きのメッセージを出す。
2. 参加したい人が **参加する** ボタンを押す。
3. 操作者が `/roulette 抽選` を実行する。数秒かけて1人ずつ名前が出て、選ばれた4人にメンションが届く。
4. 試合が終わったら、また `/roulette 抽選`。連続で落選した人や参加回数が少ない人が、優先して選ばれる。
5. 次の開催の前に `/roulette 新規開催` で、参加者と記録をリセットする。

## 6. コマンド一覧

### `/roulette` (チーム抽選)

| コマンド | 使える人 | 内容 |
|---|---|---|
| `マニュアル` | だれでも | 操作方法のマニュアル (操作者には開催の流れも出す) |
| `コマンド一覧` | だれでも | 使えるコマンドの一覧 (操作者には操作者向けのコマンドも出す) |
| `参加` / `退出` | だれでも | 抽選に参加する / 抜ける |
| `参加パネル` | 操作者 | 参加・退出ボタン付きのメッセージを出す (bot を再起動しても押せる) |
| `参加者追加` / `参加者削除` | 操作者 | 参加者を追加する / 外す |
| `参加者一覧` | 操作者 | 参加者と、それぞれの参加回数・連続落選回数 |
| `抽選` | 操作者 | 参加者から 2対2 のチームを抽選する |
| `強制` / `強制解除` | 操作者 | 次の抽選で必ず選ぶ人を指定する (チームA/B も指定できる。最大4人) |
| `除外` / `除外解除` | 操作者 | 抽選の対象から外す / 戻す |
| `設定` | 操作者 | ミス閾値 (この回数だけ連続で落選したら次は必ず選ぶ) と自動強制のオン/オフ |
| `状態` | 操作者 | 設定・強制・除外・自動強制の候補 |
| `履歴` | 操作者 | 今の開催の抽選履歴 |
| `履歴削除` | 操作者 | 抽選結果を1件消し、参加回数などを計算し直す |
| `新規開催` | 操作者 | 参加者・参加回数・履歴・強制・除外・縛りの履歴を消す。操作者・設定・縛りの項目は残る |
| `操作者一覧` | だれでも | 今 bot を操作できる人 (オーナーと操作者) |
| `操作者申請` | だれでも | 操作者になることを申請する。オーナーか操作者が承認するとなれる |
| `操作者譲渡` | 操作者 | 自分の操作者を、指名した人に引き継ぐ。相手が引き受けると移る |
| `操作者追加` / `操作者削除` | 操作者 | 操作者を直接登録する / 外す |

### `/縛り` (縛りルーレット)

| コマンド | 使える人 | 内容 |
|---|---|---|
| `抽選` | 操作者 | 縛りを1つ抽選する。対象 (例: チームA) を書き添えられる |
| `追加` | 操作者 | 縛りを登録する。重み 1〜5 (大きいほど出やすい) |
| `削除` | 操作者 | 縛りを削除する |
| `一覧` | 操作者 | 縛りの一覧と、それぞれが出た回数 |
| `除外回数` | 操作者 | 直近この回数に出た縛りを、抽選から外す (0 で外さない) |

### 抽選のルール

配信版と同じ順番で選びます。

1. 強制で指定した人
2. 指定した回数 (ミス閾値) だけ連続で落選している人
3. 自動強制がオンのとき、参加回数が中央値より 2 回以上少ない人 (1回の抽選で最大2人)
4. 残りからランダム
5. それでも足りないときだけ、前回選ばれた人から補充

同じチームの組み合わせ (同じ2人が同じチームになること。相手チームは問わない) が過去に出ていると、出た回数に応じて引き直します (最大10回)。強制とチーム指定ですべての枠が埋まっているときは、引き直しません。

## 7. メンションについて

- 抽選結果のあとに「選ばれた人: @…」を1通送り、**選ばれた4人だけ**に通知します。`.env` の `MENTION_SELECTED=false` で止められます。
- `@everyone`・`@here`・ロールは、どんな場合も鳴らしません。表示名にこれらの文字が入っていても無効化して表示します。

## 8. 文面・口調を変える

bot の文面は、すべて [`src/roulette_bot/messages.py`](src/roulette_bot/messages.py) にあります。

- 文面を少し直すだけなら、`Messages` クラスの文字列を書き換えます。
- `/roulette マニュアル` の中身は `manual_` で始まる文字列です。`{/roulette 参加}` のように書くと、押せるコマンドのリンクになります (存在しないコマンドを書くとテストが失敗します)。
- 口調を切り替えられるようにするには、`Messages` を継承したクラスを作って変えたい文だけを上書きし、`TONES` に名前を付けて登録します。`.env` の `BOT_TONE` にその名前を書くと切り替わります。

```python
class Familiar(Messages):
    joined = "主の命により、汝の参加を受け付けたぞ。"
    # ...

TONES = {"default": Messages, "familiar": Familiar}
```

変えたら `docker compose up -d --build` で反映します。

---

## 開発

```bash
python -m venv .venv
.venv/bin/pip install -e ".[bot,dev]"   # Windows: .venv\Scripts\pip
.venv/bin/pytest
```

ローカルで bot を動かすときは、`.env` を用意してから `python -m roulette_bot` を実行します (カレントディレクトリの `.env` を読みます)。

### 構成

| パス | 内容 |
|---|---|
| `src/roulette_core/` | 抽選と縛りルーレットのロジック。Web や Discord に依存しない |
| `src/roulette_bot/` | Discord bot |
| `src/roulette_bot/messages.py` | bot の文面 |
| `tests/` | テスト |

`roulette_core` は roulette-app-v2 の `vtuber-roulette-api` から抽選ロジックを移したものです。選出の優先順位・理由コード・エラー文・乱数の使い方は旧実装と同じです。

### 旧実装との一致テスト

`tests/test_legacy_parity.py` は、同じシードと同じ操作列を旧実装とコアの両方に与え、応答と状態が一致することを確かめます。旧実装がなければ skip されます。

**配信版の抽選ルールを変えたら、このテストを流してください。** 食い違いがあれば失敗するので、同じ変更を `roulette_core` にも入れます。
比べる相手は、`LEGACY_API_DIR` → `../roulette-app_new/vtuber-roulette-api` (配信版の作業フォルダ) → `./roulette-app-v2/vtuber-roulette-api` (このリポジトリ直下の複製) の順に探します。どれを使ったかは `-s` を付けると表示されます。
配信版の主催の初期値 (`draw_config.INITIAL_ORGANIZER`) は、比べるときは無効にします。

```bash
LEGACY_API_DIR=path/to/roulette-app-v2/vtuber-roulette-api PARITY_SCENARIOS=5000 .venv/bin/pytest -s tests/test_legacy_parity.py
```

直下の複製を使う場合は、配信版で実際に使っているブランチに合わせておいてください (`git -C roulette-app-v2 pull`)。

## 秘密情報について

このリポジトリは公開です。`.env` (トークン)・`data/` (データベース)・ログは `.gitignore` と `.dockerignore` で除外しています。コミットする前に `git status` で、これらが含まれていないことを確認してください。
