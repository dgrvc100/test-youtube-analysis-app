"""
PDF レポート生成モジュール。
insights.md + summary.md から HTML レポートを組み立て、
WeasyPrint で PDF に変換して保存する。
WeasyPrint が未インストールの場合は HTML のみ保存する。
"""

import html as html_module
import re
from datetime import datetime
from pathlib import Path

try:
    from weasyprint import HTML as WeasyprintHTML
    _WEASYPRINT_AVAILABLE = True
except ImportError:
    _WEASYPRINT_AVAILABLE = False

REPORT_PDF  = "data/processed/channel_analysis_report.pdf"
REPORT_HTML = "data/processed/channel_analysis_report.html"

_FILTER_LABEL = {
    "all":            "すべての動画",
    "landscape_only": "通常動画（横動画）のみ",
    "vertical_only":  "Shorts（縦動画）のみ",
}

_REPORT_CSS = """
@page {
  margin: 20mm 18mm 22mm 18mm;
  @bottom-right {
    content: counter(page) " / " counter(pages);
    font-size: 8.5pt;
    color: #999;
  }
}

* { box-sizing: border-box; }

body {
  font-family: "Hiragino Sans", "Hiragino Kaku Gothic ProN", "Yu Gothic",
               "Noto Sans CJK JP", "Meiryo", sans-serif;
  font-size: 10.5pt;
  line-height: 1.85;
  color: #1a1a1a;
}

h1 {
  font-size: 19pt;
  color: #cc0000;
  border-bottom: 2.5px solid #cc0000;
  padding-bottom: 8px;
  margin-bottom: 4px;
  page-break-after: avoid;
}

.generated-at {
  color: #888;
  font-size: 9pt;
  margin-bottom: 24px;
}

h2 {
  font-size: 13pt;
  color: #1a1a1a;
  border-left: 4px solid #cc0000;
  padding: 2px 0 2px 10px;
  margin-top: 28px;
  margin-bottom: 10px;
  page-break-after: avoid;
}

h3 {
  font-size: 11pt;
  color: #1a1a1a;
  border-left: 3px solid #e08000;
  padding: 1px 0 1px 8px;
  margin-top: 16px;
  margin-bottom: 6px;
  page-break-after: avoid;
}

h4 {
  font-size: 10.5pt;
  font-weight: 600;
  color: #333;
  margin-top: 12px;
  margin-bottom: 4px;
  page-break-after: avoid;
}

.meta-table {
  border-collapse: collapse;
  width: 100%;
  margin-bottom: 20px;
  font-size: 10pt;
}

.meta-table td {
  padding: 7px 12px;
  border: 1px solid #ddd;
  vertical-align: top;
}

.meta-table td:first-child {
  background: #f5f5f5;
  font-weight: 600;
  width: 30%;
  white-space: nowrap;
}

.section-block {
  margin-bottom: 4px;
  page-break-inside: avoid;
}

.section-content {
  font-size: 10pt;
  line-height: 1.85;
}

.section-content p {
  margin: 4px 0;
}

.section-content ul {
  margin: 6px 0 6px 18px;
  padding: 0;
}

.section-content li {
  margin: 3px 0;
}

.section-content blockquote {
  border-left: 3px solid #ddd;
  padding-left: 10px;
  color: #555;
  margin: 8px 0;
}

.md-table {
  border-collapse: collapse;
  width: 100%;
  margin: 10px 0;
  font-size: 9.5pt;
}

.md-table th, .md-table td {
  border: 1px solid #ccc;
  padding: 5px 8px;
  text-align: left;
  vertical-align: top;
}

.md-table th {
  background: #f0f0f0;
  font-weight: 600;
}

.md-table tr:nth-child(even) td {
  background: #fafafa;
}

.page-break {
  page-break-before: always;
}

hr {
  border: none;
  border-top: 1px solid #e0e0e0;
  margin: 14px 0;
}

code {
  background: #f4f4f4;
  padding: 1px 4px;
  border-radius: 3px;
  font-size: 9.5pt;
}
"""


def _apply_inline(s: str) -> str:
    """インライン Markdown（太字・コード）を HTML に変換する。"""
    s = html_module.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    return s


def _md_to_html(text: str) -> str:
    """Markdown テキストを HTML に変換する（report 内部用）。"""
    lines = text.split("\n")
    out: list[str] = []
    in_table = False
    in_list = False
    table_row_count = 0

    def flush_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    def flush_table() -> None:
        nonlocal in_table, table_row_count
        if in_table:
            out.append("</tbody></table>")
            in_table = False
            table_row_count = 0

    for line in lines:
        # テーブル行
        if "|" in line and line.strip().startswith("|"):
            if not in_table:
                flush_list()
                out.append('<table class="md-table"><tbody>')
                in_table = True
                table_row_count = 0

            cells = [c.strip() for c in line.split("|")[1:-1]]
            # 区切り行（|---|）はスキップ
            if all(re.match(r"^[-: ]+$", c) for c in cells if c.strip()):
                continue

            tag = "th" if table_row_count == 0 else "td"
            cells_html = "".join(f"<{tag}>{_apply_inline(c)}</{tag}>" for c in cells)
            out.append(f"<tr>{cells_html}</tr>")
            table_row_count += 1
            continue
        else:
            flush_table()

        # リスト項目
        if re.match(r"^[-*] ", line):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{_apply_inline(line[2:])}</li>")
            continue
        else:
            flush_list()

        stripped = line.strip()

        if line.startswith("### "):
            out.append(f"<h4>{_apply_inline(line[4:])}</h4>")
        elif line.startswith("## "):
            out.append(f"<h3>{_apply_inline(line[3:])}</h3>")
        elif line.startswith("# "):
            out.append(f"<h2>{_apply_inline(line[2:])}</h2>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{_apply_inline(line[2:])}</blockquote>")
        elif stripped == "---":
            out.append("<hr>")
        elif not stripped:
            out.append("")
        else:
            out.append(f"<p>{_apply_inline(line)}</p>")

    flush_table()
    flush_list()
    return "\n".join(out)


def _read_insights_sections(md_path: str) -> list[dict]:
    """insights.md の全セクションを文字数制限なしで読む。"""
    path = Path(md_path)
    if not path.exists():
        return []

    sections: list[dict] = []
    current_title: str | None = None
    current_lines: list[str] = []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## 参考"):
            break
        if line.startswith("## "):
            if current_title is not None:
                sections.append({
                    "section": current_title,
                    "content": "\n".join(current_lines).strip(),
                })
            current_title = line[3:].strip()
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)

    if current_title is not None:
        sections.append({
            "section": current_title,
            "content": "\n".join(current_lines).strip(),
        })

    return sections


def _read_full_summary(summary_md_path: str) -> str:
    """summary.md を全文読む。"""
    path = Path(summary_md_path)
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def generate_report_html(result: dict, insights_md_path: str, summary_md_path: str) -> str:
    """分析レポートの HTML 文字列を生成して返す。"""
    channel_title  = result.get("channel_title", "—")
    channel_url    = result.get("channel_url", "—")
    filter_mode    = result.get("filter_mode", "all")
    videos_fetched = result.get("videos_fetched", 0)

    filter_label  = _FILTER_LABEL.get(filter_mode, filter_mode)
    generated_at  = datetime.now().strftime("%Y年%m月%d日 %H:%M")
    title_esc     = html_module.escape(channel_title)
    url_esc       = html_module.escape(channel_url)

    # 全体サマリー
    summary_text = _read_full_summary(summary_md_path)
    summary_html = _md_to_html(summary_text) if summary_text else "<p>（データなし）</p>"

    # インサイトセクション（全セクション含める）
    sections = _read_insights_sections(insights_md_path)
    sections_html = ""
    for i, s in enumerate(sections):
        page_break = ' class="section-block page-break"' if i > 0 and i % 3 == 0 else ' class="section-block"'
        content_html = _md_to_html(s["content"])
        section_title_esc = html_module.escape(s["section"])
        sections_html += f"""
    <div{page_break}>
      <h2>{section_title_esc}</h2>
      <div class="section-content">{content_html}</div>
    </div>
"""

    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
  <meta charset="UTF-8">
  <title>{title_esc} 分析レポート</title>
  <style>{_REPORT_CSS}</style>
</head>
<body>

  <h1>{title_esc} 分析レポート</h1>
  <p class="generated-at">生成日時: {generated_at}</p>

  <h2>分析条件</h2>
  <table class="meta-table">
    <tr><td>チャンネル名</td><td>{title_esc}</td></tr>
    <tr><td>チャンネルURL</td><td>{url_esc}</td></tr>
    <tr><td>取得対象</td><td>{html_module.escape(filter_label)}</td></tr>
    <tr><td>取得動画数</td><td>{videos_fetched} 本</td></tr>
    <tr><td>生成日時</td><td>{generated_at}</td></tr>
  </table>

  <div class="section-block page-break">
    <h2>全体サマリー</h2>
    <div class="section-content">{summary_html}</div>
  </div>

{sections_html}
</body>
</html>"""


def generate_pdf_report(
    result: dict,
    insights_md_path: str,
    summary_md_path: str,
    pdf_path: str = REPORT_PDF,
    html_path: str = REPORT_HTML,
) -> dict:
    """
    HTML レポートを生成し PDF に変換して保存する。

    戻り値: {"html": Path, "pdf": Path | None}
    WeasyPrint が利用できない場合は pdf が None になる。
    """
    html_str = generate_report_html(result, insights_md_path, summary_md_path)

    html_out = Path(html_path)
    html_out.parent.mkdir(parents=True, exist_ok=True)
    html_out.write_text(html_str, encoding="utf-8")

    pdf_out: Path | None = None
    if _WEASYPRINT_AVAILABLE:
        pdf_out = Path(pdf_path)
        WeasyprintHTML(
            string=html_str,
            base_url=str(html_out.parent.resolve()),
        ).write_pdf(str(pdf_out))

    return {"html": html_out, "pdf": pdf_out}
