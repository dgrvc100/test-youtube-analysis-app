"""
分析パイプライン。
fetch → enrich → summary → insights を順番に実行し、結果を dict で返す。
"""

import os
from pathlib import Path

import pandas as pd
from fastapi import HTTPException
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

from app.youtube.analytics_api import get_video_analytics
from app.youtube.data_api import (
    FILTER_ALL,
    get_channel_info,
    get_videos_filtered,
    is_vertical,
)

# scripts パッケージから純粋ロジック関数だけを再利用
from app.report.pdf_generator import generate_pdf_report
from scripts.enrich_channel_data import enrich
from scripts.generate_insights import generate_insights
from scripts.generate_summary import generate_summary

TOKEN_PATH = "token.json"
RAW_CSV = "data/raw/channel_videos_analytics.csv"
ENRICHED_CSV = "data/processed/channel_videos_enriched.csv"
SUMMARY_MD = "data/processed/channel_analysis_summary.md"
INSIGHTS_MD = "data/processed/channel_analysis_insights.md"


# ── 認証 ─────────────────────────────────────────────────


def _load_credentials() -> Credentials:
    if not os.path.exists(TOKEN_PATH):
        raise HTTPException(
            status_code=401,
            detail=(
                "token.json が見つかりません。"
                "先に /auth/google/login で認証してください。"
            ),
        )
    creds = Credentials.from_authorized_user_file(TOKEN_PATH)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        with open(TOKEN_PATH, "w") as f:
            f.write(creds.to_json())
    return creds


# ── Insights 要約抽出 ─────────────────────────────────────


def _extract_insights_sections(md_path: str, max_chars: int = 400) -> list[dict]:
    """
    insights Markdown の各セクション（## で始まる行）を
    {"section": str, "content": str} のリストで返す。
    参考セクション（---以降）は除外。
    """
    path = Path(md_path)
    if not path.exists():
        return []

    sections: list[dict] = []
    current_title = None
    current_lines: list[str] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        # 「参考:」セクション手前の区切り線で終了（冒頭の --- は無視）
        if line.startswith("## 参考"):
            break
        if line.startswith("## "):
            if current_title is not None:
                body = "\n".join(current_lines).strip()
                sections.append({
                    "section": current_title,
                    "content": body[:max_chars] + ("…" if len(body) > max_chars else ""),
                })
            current_title = line[3:].strip()
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)

    if current_title is not None:
        body = "\n".join(current_lines).strip()
        sections.append({
            "section": current_title,
            "content": body[:max_chars] + ("…" if len(body) > max_chars else ""),
        })

    return sections


# ── メインパイプライン ────────────────────────────────────


def run_analysis(
    channel_url: str,
    filter_mode: str = FILTER_ALL,
    max_videos: int = 50,
) -> dict:
    """
    分析パイプラインを実行し、結果を dict で返す。
    エラーは HTTPException として raise する。
    """

    # ── Step 1: 認証 ──────────────────────────────────────
    creds = _load_credentials()
    youtube = build("youtube", "v3", credentials=creds)

    # ── Step 2: チャンネル情報 ────────────────────────────
    try:
        channel_info = get_channel_info(youtube, channel_url)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    # ── Step 3: 動画取得（フィルタ付きページング）────────
    try:
        videos = get_videos_filtered(
            youtube,
            channel_info["uploads_playlist_id"],
            filter_mode=filter_mode,
            max_results=max_videos,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    if not videos:
        raise HTTPException(
            status_code=404,
            detail=f"filter_mode='{filter_mode}' に該当する動画が見つかりませんでした。",
        )

    video_ids = [v["video_id"] for v in videos]
    for v in videos:
        v["orientation"] = "vertical" if is_vertical(v) else "landscape"

    # ── Step 4: Analytics 取得（失敗時はスキップ）────────
    analytics: dict = {}
    analytics_error: str | None = None
    try:
        youtube_analytics = build("youtubeAnalytics", "v2", credentials=creds)
        analytics = get_video_analytics(youtube_analytics, video_ids)
    except PermissionError as e:
        analytics_error = str(e)
    except Exception as e:
        analytics_error = f"Analytics取得エラー: {e}"

    # ── Step 5: DataFrame 構築 ────────────────────────────
    df = pd.DataFrame(videos)

    analytics_cols = [
        "analytics_views", "estimatedMinutesWatched", "averageViewDuration",
        "averageViewPercentage", "subscribersGained", "subscribersLost",
    ]
    if analytics:
        analytics_df = (
            pd.DataFrame.from_dict(analytics, orient="index")
            .reset_index()
            .rename(columns={"index": "video_id"})
        )
        df = df.merge(analytics_df, on="video_id", how="left")
    else:
        for col in analytics_cols:
            df[col] = None

    df.insert(0, "channel_title", channel_info["channel_title"])
    df.insert(0, "channel_id", channel_info["channel_id"])

    ordered_cols = [
        "channel_id", "channel_title",
        "video_id", "title", "published_at", "duration", "orientation",
        "view_count", "like_count", "comment_count", "thumbnail_url",
        *analytics_cols,
    ]
    df = df[[c for c in ordered_cols if c in df.columns]]

    # ── Step 6: Raw CSV 保存 ──────────────────────────────
    raw_path = Path(RAW_CSV)
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(raw_path, index=False, encoding="utf-8-sig")

    # ── Step 7: Enrich ────────────────────────────────────
    df = enrich(df)
    enriched_path = Path(ENRICHED_CSV)
    enriched_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(enriched_path, index=False, encoding="utf-8-sig")

    # ── Step 8: Summary 生成 ──────────────────────────────
    generate_summary(str(enriched_path), SUMMARY_MD)

    # ── Step 9: Insights 生成 ─────────────────────────────
    generate_insights(str(enriched_path), SUMMARY_MD, INSIGHTS_MD)

    # ── Step 10: レスポンス組み立て ───────────────────────
    result: dict = {
        "status": "success",
        "channel_url": channel_url,
        "channel_id": channel_info["channel_id"],
        "channel_title": channel_info["channel_title"],
        "filter_mode": filter_mode,
        "videos_fetched": len(videos),
        "generated_files": {
            "raw_csv": str(raw_path.resolve()),
            "enriched_csv": str(enriched_path.resolve()),
            "summary_md": str(Path(SUMMARY_MD).resolve()),
            "insights_md": str(Path(INSIGHTS_MD).resolve()),
        },
        "insights_summary": _extract_insights_sections(INSIGHTS_MD),
    }

    if analytics_error:
        result["warnings"] = [analytics_error]

    # ── Step 11: PDF レポート生成 ─────────────────────────
    try:
        report_paths = generate_pdf_report(result, INSIGHTS_MD, SUMMARY_MD)
        result["generated_files"]["report_html"] = str(report_paths["html"].resolve())
        if report_paths["pdf"]:
            result["generated_files"]["report_pdf"] = str(report_paths["pdf"].resolve())
    except Exception as e:
        result.setdefault("warnings", []).append(f"PDF生成をスキップしました: {e}")

    return result
