#!/usr/bin/env python3
"""
channel_videos_analytics.csv に派生指標を追加して
data/processed/channel_videos_enriched.csv に保存する。

使い方:
    python scripts/enrich_channel_data.py
    python scripts/enrich_channel_data.py --input data/raw/channel_videos_analytics.csv
"""

import argparse
import re
import sys
from pathlib import Path

import pandas as pd

INPUT_PATH = "data/raw/channel_videos_analytics.csv"
OUTPUT_PATH = "data/processed/channel_videos_enriched.csv"

WEEKDAY_JP = ["月", "火", "水", "木", "金", "土", "日"]


def parse_iso_duration(duration: str) -> int:
    """ISO 8601 duration (PT1H2M3S) を秒数に変換する。"""
    if pd.isna(duration) or not duration:
        return 0
    match = re.fullmatch(
        r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?",
        str(duration),
    )
    if not match:
        return 0
    days, hours, minutes, seconds = (int(v) if v else 0 for v in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def duration_bucket(seconds: int) -> str:
    """動画の長さをバケットに分類する。"""
    if seconds < 60:
        return "short"       # 1分未満（Shorts相当）
    elif seconds < 300:
        return "1-5min"
    elif seconds < 900:
        return "5-15min"
    elif seconds < 1800:
        return "15-30min"
    else:
        return "30min+"


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    today = pd.Timestamp.now(tz="UTC").normalize()

    # published_at を UTC datetime に変換
    pub = pd.to_datetime(df["published_at"], utc=True)

    # days_since_publish
    df["days_since_publish"] = (today - pub).dt.days.clip(lower=0)

    # views_per_day（公開当日は 1 日とみなす）
    days = df["days_since_publish"].clip(lower=1)
    df["views_per_day"] = (df["view_count"] / days).round(2)

    # like_rate / comment_rate（view_count が 0 の場合は NaN）
    views = df["view_count"].replace(0, float("nan"))
    df["like_rate"] = (df["like_count"] / views * 100).round(4)
    df["comment_rate"] = (df["comment_count"] / views * 100).round(4)

    # duration_seconds / duration_bucket
    df["duration_seconds"] = df["duration"].apply(parse_iso_duration)
    df["duration_bucket"] = df["duration_seconds"].apply(duration_bucket)

    # publish_weekday（月〜日）/ publish_hour（UTC）
    df["publish_weekday"] = pub.dt.weekday.map(lambda d: WEEKDAY_JP[d])
    df["publish_hour"] = pub.dt.hour

    return df


def main():
    parser = argparse.ArgumentParser(description="チャンネルデータに派生指標を追加する")
    parser.add_argument("--input", default=INPUT_PATH, help=f"入力CSVパス (デフォルト: {INPUT_PATH})")
    parser.add_argument("--output", default=OUTPUT_PATH, help=f"出力CSVパス (デフォルト: {OUTPUT_PATH})")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)

    if not input_path.exists():
        print(f"エラー: 入力ファイルが見つかりません: {input_path}")
        print("先に fetch_channel_data.py を実行してください。")
        sys.exit(1)

    print(f"読み込み中: {input_path}")
    df = pd.read_csv(input_path, encoding="utf-8-sig")
    print(f"  {len(df)} 件読み込みました")

    df = enrich(df)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False, encoding="utf-8-sig")
    print(f"保存完了: {output_path.resolve()}")
    print(f"  追加列: days_since_publish, views_per_day, like_rate, comment_rate, "
          f"duration_seconds, duration_bucket, publish_weekday, publish_hour")


if __name__ == "__main__":
    main()
