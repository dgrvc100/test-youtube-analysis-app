# YouTube Analysis App

## セットアップ

```bash
cd youtube-analysis-app
```

### 依存パッケージのインストール

```bash
.venv/bin/pip install fastapi uvicorn google-auth-oauthlib google-api-python-client python-dotenv pandas
```

PDF 出力を使う場合は追加でインストールしてください:

```bash
.venv/bin/pip install weasyprint
```

> WeasyPrint が未インストールの場合は HTML レポートのみ生成されます（PDF ボタンは HTML を返します）。

### 環境変数

`.env` を確認してください：

```
YOUTUBE_API_KEY=...
GOOGLE_OAUTH_CLIENT_SECRET=client_secret_web.json
GOOGLE_REDIRECT_URI=http://localhost:8000/auth/google/callback
```

## Google OAuth 認証

### 初回認証 / 別アカウントでログインし直す

```bash
# サーバー起動
.venv/bin/uvicorn app.main:app --reload

# ブラウザで開く
http://localhost:8000/auth/google/login
```

1. Google のアカウント選択画面でログインするアカウントを選ぶ
2. 権限を許可する
3. コールバック後、プロジェクト直下に `token.json` が生成される

> **ポイント**: `/auth/google/login` にアクセスするたびに既存の `token.json` が自動削除され、
> 毎回アカウント選択画面が表示されます。別アカウントへの切り替えは再度このURLを開くだけでOKです。

## チャンネルデータの取得・CSV出力

### 実行方法

```bash
# 基本（直近50本・すべての動画）
.venv/bin/python scripts/fetch_channel_data.py https://www.youtube.com/@channelname

# 通常動画（横動画）のみ50本
.venv/bin/python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --filter landscape_only

# Shorts（縦動画）のみ50本
.venv/bin/python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --filter vertical_only

# 取得件数を指定
.venv/bin/python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --max-videos 30 --filter landscape_only
```

`--filter` オプション:

| 値 | 取得対象 |
|---|---|
| `all` | すべての動画（デフォルト） |
| `landscape_only` | 通常動画（横動画）のみ |
| `vertical_only` | Shorts（縦動画）のみ |

> **判定ロジック**: duration ≤ 60秒 または タイトルに `#shorts` を含む → `vertical`、それ以外 → `landscape`
> フィルタ条件を満たす動画が `--max-videos` 件に達するまで自動的にページングします。

対応URLフォーマット:
- `https://www.youtube.com/@handle`
- `https://www.youtube.com/channel/UCxxxxxxxxx`
- `https://www.youtube.com/c/customname`
- `https://www.youtube.com/user/username`

### 出力ファイル

`data/raw/channel_videos_analytics.csv`

| 列名 | 内容 |
|------|------|
| `channel_id` | チャンネルID |
| `channel_title` | チャンネル名 |
| `video_id` | 動画ID |
| `title` | 動画タイトル |
| `published_at` | 公開日時 |
| `duration` | 動画時間（ISO 8601形式） |
| `view_count` | 再生数 |
| `like_count` | 高評価数 |
| `comment_count` | コメント数 |
| `thumbnail_url` | サムネイルURL |
| `analytics_views` | Analytics再生数（累計） |
| `estimatedMinutesWatched` | 総視聴時間（分） |
| `averageViewDuration` | 平均視聴時間（秒） |
| `averageViewPercentage` | 平均視聴率（%） |
| `subscribersGained` | チャンネル登録増加数 |
| `subscribersLost` | チャンネル登録解除数 |

## 派生指標の追加

`data/raw/channel_videos_analytics.csv` を読み込み、派生指標を追加した CSV を出力する。

```bash
.venv/bin/python scripts/enrich_channel_data.py

# 入力・出力パスを変更したい場合
.venv/bin/python scripts/enrich_channel_data.py --input data/raw/channel_videos_analytics.csv --output data/processed/channel_videos_enriched.csv
```

### 出力ファイル

`data/processed/channel_videos_enriched.csv`（元の列 + 以下を追加）

| 列名 | 内容 |
|------|------|
| `days_since_publish` | 公開日からの経過日数 |
| `views_per_day` | 1日あたり再生数 |
| `like_rate` | 高評価率（%） |
| `comment_rate` | コメント率（%） |
| `duration_seconds` | 動画時間（秒） |
| `duration_bucket` | 動画時間帯区分（`short` / `1-5min` / `5-15min` / `15-30min` / `30min+`） |
| `publish_weekday` | 公開曜日（月〜日、UTC基準） |
| `publish_hour` | 公開時刻（時、UTC基準） |

---

### Analytics が取得できない場合

`yt-analytics.readonly` スコープが `token.json` にない場合、Analytics列は空になります。
再認証することで解消されます（上記「再認証が必要な場合」を参照）。

## 分析サマリーの生成

`data/processed/channel_videos_enriched.csv` を読み込み、分析サマリーを Markdown で出力する。

```bash
.venv/bin/python scripts/generate_summary.py
```

### 出力ファイル

`data/processed/channel_analysis_summary.md`

含まれる内容:
- 全体の傾向（動画数・平均再生数・最多再生動画）
- 再生数 / views_per_day / averageViewPercentage / like_rate / subscribersGained 上位10本
- duration_bucket 別の平均再生数
- タイトル型別・サムネイル推定型別の平均再生数（密着系 / 暴露系 / ランキング系 等）

## 考察レポートの生成

`channel_videos_enriched.csv` と `channel_analysis_summary.md` をもとに、考察レポートを生成する。

```bash
.venv/bin/python scripts/generate_insights.py
```

### 出力ファイル

`data/processed/channel_analysis_insights.md`

含まれる内容:
1. 伸びやすいサムネイルの型の傾向（型別比較 + 仮説）
2. 伸びやすいタイトルの型の傾向（構造分析 + 改善示唆）
3. 強い動画の共通点
4. 弱い動画の共通点
5. 伸ばすための勝ちパターン（再現可能な型 + 実例 + 根拠）
6. 今のチャンネルの課題と解決策
7. 尺の改善案
8. コンバージョンを発生・促進させるための本質施策
9. 伸びている動画から推測できる視聴者ペルソナ

---

## Web サーバー起動

```bash
.venv/bin/uvicorn app.main:app --reload
```

### フロント画面の使い方

1. `http://localhost:8000` をブラウザで開く
2. チャンネルURL・取得対象（すべて／横動画のみ／縦動画のみ）・取得本数を入力
3. 「分析する」ボタンを押すと Google アカウント選択画面へ遷移する（毎回）
4. アカウントを選択・認証すると自動で分析が始まる（1〜2分）
5. 処理結果・チャンネル名・取得動画数が表示され、分析結果サマリーがセクションごとに展開表示される
6. 「PDF レポートをダウンロード」ボタンで分析レポートを PDF 保存できる

> 分析のたびに毎回 Google ログインが求められます（アカウント切り替えも可能）。

Swagger UI: `http://localhost:8000/docs`

## エンドポイント

| メソッド | パス | 説明 |
|------|------|------|
| `GET` | `/` | フロント画面（HTML） |
| `GET` | `/auth/google/login` | Google 認証画面へリダイレクト |
| `GET` | `/auth/google/callback` | 認可コード受取・トークン保存 |
| `POST` | `/analyze` | チャンネル分析を実行してinsightsを返す |
| `GET` | `/report/download` | 生成済みレポートをダウンロード（PDF or HTML） |

## PDF レポート

分析実行後に `data/processed/` に以下のファイルが生成されます:

| ファイル | 内容 |
|---|---|
| `channel_analysis_report.html` | スタイル付き HTML レポート（常に生成） |
| `channel_analysis_report.pdf` | PDF レポート（WeasyPrint インストール時のみ） |

レポートには以下のセクションが含まれます:
- 分析条件・全体サマリー
- サムネイルの型の傾向
- タイトルの型の傾向
- 強い動画・弱い動画の共通点
- 勝ちパターン
- 課題と解決策
- 尺の改善案
- コンバージョン施策
- 視聴者ペルソナ

`GET /report/download` にアクセスすると PDF（なければ HTML）をダウンロードできます。

## POST /analyze

チャンネルデータ取得 → enrich → summary → insights を一括実行するエンドポイント。

### リクエスト

```bash
curl -X POST http://localhost:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{
    "channel_url": "https://www.youtube.com/@channelname",
    "filter_mode": "landscape_only",
    "max_videos": 50
  }'
```

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `channel_url` | string | ✅ | YouTubeチャンネルURL |
| `filter_mode` | string | - | `all` / `landscape_only` / `vertical_only`（デフォルト: `all`） |
| `max_videos` | int | - | 取得本数 1〜200（デフォルト: 50） |

### レスポンス

```json
{
  "status": "success",
  "channel_url": "https://www.youtube.com/@channelname",
  "channel_id": "UCxxxxxxx",
  "channel_title": "チャンネル名",
  "filter_mode": "landscape_only",
  "videos_fetched": 50,
  "generated_files": {
    "raw_csv": "/path/to/data/raw/channel_videos_analytics.csv",
    "enriched_csv": "/path/to/data/processed/channel_videos_enriched.csv",
    "summary_md": "/path/to/data/processed/channel_analysis_summary.md",
    "insights_md": "/path/to/data/processed/channel_analysis_insights.md"
  },
  "insights_summary": [
    { "section": "1. 伸びやすいサムネイルの型の傾向", "content": "..." },
    { "section": "2. 伸びやすいタイトルの型の傾向", "content": "..." },
    ...
  ],
  "warnings": ["Analytics API へのアクセスが拒否されました（省略可）"]
}
```

### エラーレスポンス

| ステータス | 原因 |
|---|---|
| 401 | `token.json` が存在しない → `/auth/google/login` で再認証 |
| 404 | チャンネルが見つからない / 指定フィルタに該当動画なし |
| 422 | `filter_mode` の値が不正 / `max_videos` が範囲外 |
| 502 | YouTube API 呼び出し失敗 |
