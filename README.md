# roulette-discord

配信用の「チーム対戦メンバー抽選ツール」([roulette-app-v2](https://github.com/mizuha-kusunoki-v/roulette-app-v2)) と同じ抽選を、Discord サーバー内で使うための bot です。

> 作成中です。起動手順と Discord bot の設定方法は、完成時にここへ書きます。

## 構成

| パス | 内容 |
|---|---|
| `src/roulette_core/` | 抽選と縛りルーレットのロジック。Web や Discord に依存しない |
| `src/roulette_bot/` | Discord bot。`python -m roulette_bot` で起動 (設定は `.env.example` を参照) |
| `src/roulette_bot/messages.py` | bot の文面。口調を変えるときはここを編集する |
| `tests/` | テスト。旧実装との一致を確かめるテストを含む |

`roulette_core` は roulette-app-v2 の `vtuber-roulette-api` から抽選ロジックを移したものです。選出の優先順位・理由コード・エラー文・乱数の使い方は旧実装と同じです。

## 開発

```bash
python -m venv .venv
.venv/bin/pip install -e ".[bot,dev]"   # Windows: .venv\Scripts\pip
.venv/bin/pytest
```

### 旧実装との一致テスト

`tests/test_legacy_parity.py` は、同じシードと同じ操作列を旧実装とコアの両方に与え、応答と状態が一致することを確かめます。旧実装のある場所を指定して実行します (見つからなければ skip されます)。

```bash
git clone https://github.com/mizuha-kusunoki-v/roulette-app-v2.git   # リポジトリ直下に置けば指定は不要
LEGACY_API_DIR=path/to/roulette-app-v2/vtuber-roulette-api PARITY_SCENARIOS=5000 .venv/bin/pytest tests/test_legacy_parity.py
```
