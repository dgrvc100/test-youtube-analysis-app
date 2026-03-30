import re

from googleapiclient.errors import HttpError

# フィルタモードの定数
FILTER_ALL = "all"
FILTER_LANDSCAPE = "landscape_only"
FILTER_VERTICAL = "vertical_only"
FILTER_CHOICES = [FILTER_ALL, FILTER_LANDSCAPE, FILTER_VERTICAL]


def _duration_seconds(iso_duration: str) -> int:
    """ISO 8601 duration (PT1H2M3S) を秒数に変換する。"""
    if not iso_duration:
        return 0
    m = re.fullmatch(r"P(?:(\d+)D)?T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso_duration)
    if not m:
        return 0
    d, h, mi, s = (int(v) if v else 0 for v in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def is_vertical(video: dict) -> bool:
    """
    Shorts（縦動画）かどうかを判定する。
    - 動画時間が 60 秒以下、または
    - タイトルに #shorts / #short を含む場合に True
    """
    if _duration_seconds(video.get("duration", "")) <= 60:
        return True
    title_lower = video.get("title", "").lower()
    return "#shorts" in title_lower or "#short" in title_lower


def parse_channel_identifier(channel_url: str) -> dict:
    """チャンネルURLを解析して、channels.list API に渡すパラメータを返す。"""
    url = channel_url.strip().rstrip("/")

    # @handle 形式: youtube.com/@channelname
    match = re.search(r"/@([^/?&#]+)", url)
    if match:
        return {"forHandle": f"@{match.group(1)}"}

    # /channel/UCxxxxxx 形式
    match = re.search(r"/channel/(UC[^/?&#]+)", url)
    if match:
        return {"id": match.group(1)}

    # /c/customname または /user/username 形式
    match = re.search(r"/(?:c|user)/([^/?&#]+)", url)
    if match:
        return {"forUsername": match.group(1)}

    # チャンネルID直接入力
    if re.match(r"^UC[A-Za-z0-9_\-]{22}$", url):
        return {"id": url}

    raise ValueError(f"未対応のチャンネルURL形式です: {channel_url}")


def get_channel_info(youtube, channel_url: str) -> dict:
    """チャンネルURLからチャンネルIDとアップロードプレイリストIDを取得する。"""
    params = parse_channel_identifier(channel_url)
    params["part"] = "id,contentDetails,snippet"

    try:
        response = youtube.channels().list(**params).execute()
    except HttpError as e:
        raise RuntimeError(f"YouTube Data API エラー: {e}") from e

    if not response.get("items"):
        raise ValueError(f"チャンネルが見つかりません: {channel_url}")

    channel = response["items"][0]
    return {
        "channel_id": channel["id"],
        "channel_title": channel["snippet"]["title"],
        "uploads_playlist_id": channel["contentDetails"]["relatedPlaylists"]["uploads"],
    }


def get_video_ids(youtube, uploads_playlist_id: str, max_results: int = 50) -> list[str]:
    """アップロードプレイリストから最新の動画IDリストを取得する。"""
    video_ids: list[str] = []
    next_page_token = None

    while len(video_ids) < max_results:
        fetch_count = min(50, max_results - len(video_ids))
        try:
            response = youtube.playlistItems().list(
                part="contentDetails",
                playlistId=uploads_playlist_id,
                maxResults=fetch_count,
                pageToken=next_page_token,
            ).execute()
        except HttpError as e:
            raise RuntimeError(f"動画リストの取得に失敗しました: {e}") from e

        for item in response.get("items", []):
            video_ids.append(item["contentDetails"]["videoId"])

        next_page_token = response.get("nextPageToken")
        if not next_page_token:
            break

    return video_ids


def get_videos_filtered(
    youtube,
    uploads_playlist_id: str,
    filter_mode: str = FILTER_ALL,
    max_results: int = 50,
) -> list[dict]:
    """
    フィルタ条件を満たす動画を max_results 件になるまでページングして取得する。

    filter_mode:
        "all"            - すべての動画
        "landscape_only" - 通常動画（横動画）のみ
        "vertical_only"  - Shorts（縦動画）のみ
    """
    collected: list[dict] = []
    next_page_token = None

    while len(collected) < max_results:
        try:
            playlist_resp = youtube.playlistItems().list(
                part="contentDetails",
                playlistId=uploads_playlist_id,
                maxResults=50,
                pageToken=next_page_token,
            ).execute()
        except HttpError as e:
            raise RuntimeError(f"動画リストの取得に失敗しました: {e}") from e

        batch_ids = [
            item["contentDetails"]["videoId"]
            for item in playlist_resp.get("items", [])
        ]
        if not batch_ids:
            break

        details = get_video_details(youtube, batch_ids)

        for video in details:
            vertical = is_vertical(video)
            if filter_mode == FILTER_ALL:
                collected.append(video)
            elif filter_mode == FILTER_LANDSCAPE and not vertical:
                collected.append(video)
            elif filter_mode == FILTER_VERTICAL and vertical:
                collected.append(video)

            if len(collected) >= max_results:
                break

        next_page_token = playlist_resp.get("nextPageToken")
        if not next_page_token:
            break

    return collected[:max_results]


def get_video_details(youtube, video_ids: list[str]) -> list[dict]:
    """動画IDリストから動画の詳細情報を取得する（50件ずつバッチ処理）。"""
    videos: list[dict] = []

    for i in range(0, len(video_ids), 50):
        batch = video_ids[i : i + 50]
        try:
            response = youtube.videos().list(
                part="snippet,contentDetails,statistics",
                id=",".join(batch),
            ).execute()
        except HttpError as e:
            raise RuntimeError(f"動画詳細の取得に失敗しました: {e}") from e

        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})
            content = item.get("contentDetails", {})

            # サムネイルは最高解像度を優先
            thumbnails = snippet.get("thumbnails", {})
            thumb = (
                thumbnails.get("maxres")
                or thumbnails.get("high")
                or thumbnails.get("medium")
                or thumbnails.get("default")
                or {}
            )

            videos.append({
                "video_id": item["id"],
                "title": snippet.get("title", ""),
                "published_at": snippet.get("publishedAt", ""),
                "duration": content.get("duration", ""),
                "view_count": int(stats.get("viewCount", 0)),
                "like_count": int(stats.get("likeCount", 0)),
                "comment_count": int(stats.get("commentCount", 0)),
                "thumbnail_url": thumb.get("url", ""),
            })

    return videos
