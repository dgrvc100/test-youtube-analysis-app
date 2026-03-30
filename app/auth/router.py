import json
import os
from urllib.parse import urlencode

from fastapi import APIRouter
from fastapi.responses import JSONResponse, RedirectResponse
from google_auth_oauthlib.flow import Flow

router = APIRouter(prefix="/auth/google", tags=["auth"])

CLIENT_SECRETS_FILE = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "client_secret_web.json")
SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")
TOKEN_FILE = "token.json"

# state → {flow, params} の一時ストア（シングルプロセス前提）
_pending_flows: dict[str, dict] = {}


@router.get("/login")
def login(channel_url: str = "", filter_mode: str = "all", max_videos: int = 50):
    """
    Google 認証画面へリダイレクトする。
    channel_url / filter_mode / max_videos を渡すと、
    認証完了後に自動で分析が始まる（autorun）。
    """
    # 再認証前に既存トークンを削除（毎回アカウント選択を強制）
    if os.path.exists(TOKEN_FILE):
        os.remove(TOKEN_FILE)

    flow = Flow.from_client_secrets_file(
        CLIENT_SECRETS_FILE,
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="select_account consent",  # 毎回アカウント選択＋同意画面
    )

    # 分析パラメータを state と紐付けて保存
    params: dict = {}
    if channel_url:
        params = {
            "channel_url": channel_url,
            "filter_mode": filter_mode,
            "max_videos": str(max_videos),
        }

    _pending_flows[state] = {"flow": flow, "params": params}
    return RedirectResponse(auth_url)


@router.get("/callback")
def callback(code: str, state: str):
    entry = _pending_flows.pop(state, None)
    if entry is None:
        return JSONResponse({"error": "invalid or expired state"}, status_code=400)

    flow: Flow = entry["flow"]
    params: dict = entry.get("params", {})

    flow.fetch_token(code=code)
    creds = flow.credentials

    token_data = {
        "token": creds.token,
        "refresh_token": creds.refresh_token,
        "token_uri": creds.token_uri,
        "client_id": creds.client_id,
        "client_secret": creds.client_secret,
        "scopes": list(creds.scopes) if creds.scopes else [],
    }

    with open(TOKEN_FILE, "w") as f:
        json.dump(token_data, f, indent=2, ensure_ascii=False)

    # 分析パラメータがあれば autorun フラグ付きでフロントへリダイレクト
    if params:
        query = urlencode({"autorun": "1", **params})
        return RedirectResponse(f"/?{query}")

    return RedirectResponse("/")
