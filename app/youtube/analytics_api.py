from datetime import date

from googleapiclient.errors import HttpError


METRICS = [
    "views",
    "estimatedMinutesWatched",
    "averageViewDuration",
    "averageViewPercentage",
    "subscribersGained",
    "subscribersLost",
]


def get_video_analytics(youtube_analytics, video_ids: list[str]) -> dict[str, dict]:
    """
    動画IDリストごとのAnalyticsデータを取得する。
    戻り値: { video_id: { metric: value, ... }, ... }
    """
    if not video_ids:
        return {}

    start_date = "2005-01-01"
    end_date = date.today().isoformat()
    analytics: dict[str, dict] = {}

    # Analytics API のフィルタは200件ずつ分割
    for i in range(0, len(video_ids), 200):
        batch = video_ids[i : i + 200]
        filters = "video==" + ",".join(batch)

        try:
            response = youtube_analytics.reports().query(
                ids="channel==MINE",
                startDate=start_date,
                endDate=end_date,
                metrics=",".join(METRICS),
                dimensions="video",
                filters=filters,
                maxResults=len(batch),
            ).execute()
        except HttpError as e:
            if e.resp.status == 403:
                raise PermissionError(
                    "Analytics API へのアクセスが拒否されました (403)。\n"
                    "token.json に 'yt-analytics.readonly' スコープが含まれていない可能性があります。\n"
                    "対処法: token.json を削除 → サーバー起動 → /auth/google/login で再認証してください。"
                ) from e
            raise RuntimeError(f"Analytics API エラー: {e}") from e

        headers = [col["name"] for col in response.get("columnHeaders", [])]

        for row in response.get("rows", []):
            row_dict = dict(zip(headers, row))
            vid = row_dict.get("video")
            if vid:
                analytics[vid] = {
                    "analytics_views": row_dict.get("views", 0),
                    "estimatedMinutesWatched": row_dict.get("estimatedMinutesWatched", 0),
                    "averageViewDuration": row_dict.get("averageViewDuration", 0),
                    "averageViewPercentage": row_dict.get("averageViewPercentage", 0),
                    "subscribersGained": row_dict.get("subscribersGained", 0),
                    "subscribersLost": row_dict.get("subscribersLost", 0),
                }

    return analytics
