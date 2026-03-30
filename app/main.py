import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

# ローカル開発: HTTP での OAuth を許可
os.environ.setdefault("OAUTHLIB_INSECURE_TRANSPORT", "1")

load_dotenv()

from app.auth.router import router as auth_router  # noqa: E402
from app.analyze.router import router as analyze_router  # noqa: E402
from app.report.router import router as report_router  # noqa: E402

app = FastAPI(title="YouTube Analysis App")

app.include_router(auth_router)
app.include_router(analyze_router)
app.include_router(report_router)

_INDEX_HTML = Path(__file__).parent / "static" / "index.html"


@app.get("/", response_class=HTMLResponse)
def index():
    return _INDEX_HTML.read_text(encoding="utf-8")
