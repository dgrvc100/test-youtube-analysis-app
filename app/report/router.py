from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.report.pdf_generator import REPORT_HTML, REPORT_PDF

router = APIRouter(prefix="/report", tags=["report"])


@router.get("/download")
def download_report():
    """
    生成済みレポートをダウンロードする。
    PDF があれば PDF を、なければ HTML を返す。
    """
    pdf_path = Path(REPORT_PDF)
    if pdf_path.exists():
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=pdf_path.name,
            headers={"Content-Disposition": f'attachment; filename="{pdf_path.name}"'},
        )

    html_path = Path(REPORT_HTML)
    if html_path.exists():
        return FileResponse(
            path=str(html_path),
            media_type="text/html; charset=utf-8",
            filename=html_path.name,
        )

    raise HTTPException(
        status_code=404,
        detail="レポートファイルがまだ生成されていません。先に分析を実行してください。",
    )
