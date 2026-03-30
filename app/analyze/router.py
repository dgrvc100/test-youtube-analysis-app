from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, field_validator

from app.youtube.data_api import FILTER_CHOICES, FILTER_ALL
from app.analyze.pipeline import run_analysis

router = APIRouter(prefix="/analyze", tags=["analyze"])


class AnalyzeRequest(BaseModel):
    channel_url: str
    filter_mode: str = FILTER_ALL
    max_videos: int = 50

    @field_validator("filter_mode")
    @classmethod
    def validate_filter_mode(cls, v: str) -> str:
        if v not in FILTER_CHOICES:
            raise ValueError(f"filter_mode は {FILTER_CHOICES} のいずれかを指定してください。")
        return v

    @field_validator("max_videos")
    @classmethod
    def validate_max_videos(cls, v: int) -> int:
        if not (1 <= v <= 200):
            raise ValueError("max_videos は 1〜200 の範囲で指定してください。")
        return v


@router.post("")
def analyze(req: AnalyzeRequest):
    """
    YouTube チャンネルの動画データを取得・分析し、4つのファイルを生成してinsightsを返す。

    - **channel_url**: YouTubeチャンネルのURL
    - **filter_mode**: `all` / `landscape_only` / `vertical_only`
    - **max_videos**: 取得する動画数（デフォルト 50、最大 200）
    """
    try:
        return run_analysis(req.channel_url, req.filter_mode, req.max_videos)
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"分析中にエラーが発生しました: {e}")
