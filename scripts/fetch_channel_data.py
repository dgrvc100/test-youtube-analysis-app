#!/usr/bin/env python3
"""
YouTubeチャンネルの直近N本の動画データとAnalyticsを取得してCSVに保存する。

使い方:
    python scripts/fetch_channel_data.py https://www.youtube.com/@channelname
    python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --max-videos 30
    python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --filter landscape_only
    python scripts/fetch_channel_data.py https://www.youtube.com/@channelname --filter vertical_only

--filter オプション:
    all            - すべての動画（デフォルト）
    landscape_only - 通常動画（横動画）のみ
    vertical_only  - Shorts（縦動画）のみ

判定ロジック:
    vertical = 動画時間 ≤ 60秒 OR タイトルに #shorts を含む
    landscape = vertical 以外
"""

import argparse
import os
import sys
from pathlib import Path

# プロジェクトルートをパスに追加
sys.path.insert(0, str(Path(__file__).parent.parent))

from dotenv import load_dotenv
load_dotenv()

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
import pandas as pd

from app.youtube.data_api import (
    get_channel_info,
    get_videos_filtered,
    is_vertical,
    FILTER_ALL, FILTER_LANDSCAPE, FILTER_VERTICAL, FILTER_CHOICES,
)
from app.youtube.analytics_api import get_video_analytics, METRICS

TOKEN_PATH = "token.json"
OUTPUT_PATH = "data/raw/channel_videos_analytics.csv"

ANALYTICS_COLS = ["analytics_views"] + METRICS[1:]  # views → analytics_views にリネーム済み


def load_credentials() -> Credentials:
    """token.json からクレデンシャルを読み込み、期限切れなら自動更新する。"""
    if not os.path.exists(TOKEN_PATH):
        print(f"エラー: {TOKEN_PATH} が見つかりません。")
        print("先に認証を完了してください:")
        print("  1. サーバー起動: .venv/bin/uvicorn app.main:app --reload")
        print("  2. ブラウザで開く: http://localhost:8000/auth/google/login")
        sys.exit(1)

    creds = Credentials.from_authorized_user_file(TOKEN_PATH)

    if creds.expired and creds.refresh_token:
        print("トークンを更新しています...")
        creds.refresh(Request())
        with open(TOKEN_PATH, "w") as f:
            f.write(creds.to_json())
        print("トークンを更新しました。")

    return creds


def fetch_channel_data(
    channel_url: str,
    max_videos: int = 50,
    filter_mode: str = FILTER_ALL,
) -> pd.DataFrame:
    creds = load_credentials()

    filter_label = {"all": "すべて", "landscape_only": "通常動画（横）のみ", "vertical_only": "Shorts（縦）のみ"}
    print(f"\n対象チャンネル: {channel_url}")
    print(f"フィルタ: {filter_label[filter_mode]}  最大取得数: {max_videos}本")
    print("-" * 50)

    youtube = build("youtube", "v3", credentials=creds)

    # 1. チャンネル情報取得
    print("チャンネル情報を取得中...")
    channel_info = get_channel_info(youtube, channel_url)
    print(f"  チャンネル名: {channel_info['channel_title']}")
    print(f"  チャンネルID: {channel_info['channel_id']}")

    # 2. フィルタ付きで動画取得（ページングしながら条件に合う動画を集める）
    print(f"\n動画を取得中（{filter_label[filter_mode]}、最大{max_videos}本）...")
    videos = get_videos_filtered(
        youtube,
        channel_info["uploads_playlist_id"],
        filter_mode=filter_mode,
        max_results=max_videos,
    )
    print(f"  取得完了: {len(videos)} 件")

    # 3. orientation 列を付与
    video_ids = [v["video_id"] for v in videos]
    for v in videos:
        v["orientation"] = "vertical" if is_vertical(v) else "landscape"

    # 4. Analytics取得（スコープ不足時はスキップ）
    analytics: dict = {}
    try:
        youtube_analytics = build("youtubeAnalytics", "v2", credentials=creds)
        print("\nAnalyticsデータを取得中...")
        analytics = get_video_analytics(youtube_analytics, video_ids)
        print(f"  Analytics取得完了: {len(analytics)} 件")
    except PermissionError as e:
        print(f"\n[警告] {e}")
        print("Analyticsなしで続行します。\n")
    except Exception as e:
        print(f"\n[警告] Analytics取得中にエラーが発生しました: {e}")
        print("Analyticsなしで続行します。\n")

    # 5. Data API と Analytics を video_id で結合
    df = pd.DataFrame(videos)

    if analytics:
        analytics_df = (
            pd.DataFrame.from_dict(analytics, orient="index")
            .reset_index()
            .rename(columns={"index": "video_id"})
        )
        df = df.merge(analytics_df, on="video_id", how="left")
    else:
        for col in ["analytics_views", "estimatedMinutesWatched", "averageViewDuration",
                    "averageViewPercentage", "subscribersGained", "subscribersLost"]:
            df[col] = None

    # チャンネル情報を先頭列に追加
    df.insert(0, "channel_title", channel_info["channel_title"])
    df.insert(0, "channel_id", channel_info["channel_id"])

    # 列順を整理
    ordered_cols = [
        "channel_id", "channel_title",
        "video_id", "title", "published_at", "duration", "orientation",
        "view_count", "like_count", "comment_count", "thumbnail_url",
        "analytics_views", "estimatedMinutesWatched", "averageViewDuration",
        "averageViewPercentage", "subscribersGained", "subscribersLost",
    ]
    df = df[[c for c in ordered_cols if c in df.columns]]

    # 6. CSV保存
    output_path = Path(OUTPUT_PATH)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8-sig")

    print(f"\n完了: {len(df)} 件を保存しました")
    print(f"出力先: {output_path.resolve()}")

    return df


def main():
    parser = argparse.ArgumentParser(
        description="YouTubeチャンネルの動画データとAnalyticsをCSVに出力する"
    )
    parser.add_argument(
        "channel_url",
        help="YouTubeチャンネルURL (例: https://www.youtube.com/@channelname)",
    )
    parser.add_argument(
        "--max-videos",
        type=int,
        default=50,
        metavar="N",
        help="取得する動画数 (デフォルト: 50)",
    )
    parser.add_argument(
        "--filter",
        dest="filter_mode",
        choices=FILTER_CHOICES,
        default=FILTER_ALL,
        help="動画種別フィルタ: all / landscape_only / vertical_only (デフォルト: all)",
    )
    args = parser.parse_args()

    try:
        fetch_channel_data(args.channel_url, args.max_videos, args.filter_mode)
    except ValueError as e:
        print(f"\nエラー: {e}")
        sys.exit(1)
    except RuntimeError as e:
        print(f"\nAPIエラー: {e}")
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n中断されました。")
        sys.exit(0)


if __name__ == "__main__":
    main()
