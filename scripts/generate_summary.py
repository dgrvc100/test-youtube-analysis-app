#!/usr/bin/env python3
"""
channel_videos_enriched.csv から分析サマリーを Markdown で出力する。

使い方:
    python scripts/generate_summary.py
"""

import sys
from pathlib import Path

import pandas as pd

INPUT_PATH = "data/processed/channel_videos_enriched.csv"
OUTPUT_PATH = "data/processed/channel_analysis_summary.md"

BUCKET_ORDER = ["short", "1-5min", "5-15min", "15-30min", "30min+"]

# タイトル型の定義（正規表現パターン）
TITLE_PATTERNS = {
    "密着・大公開系": r"密着|大公開|全て公開|の様子|全公開|レポ",
    "暴露・警告系": r"暴露|警告|衝撃|ヤバ|禁断|真実|注意|嘘",
    "ランキング・N選系": r"TOP\d*|ランキング|\d+選",
    "解説・理由系": r"解説|理由|仕組み|なぜ|どうして|方法|コツ|ポイント",
    "ターゲット明示系": r"\d+代|女性|男性|学生|芸能人|患者|院長",
    "疑問・問いかけ系": r"[？?]",
    "比較・どっち系": r"比較|vs|VS|違い|どっち|メリット|デメリット",
}

# サムネイル型の代理分類（タイトルキーワードから推定）
THUMBNAIL_TYPES = {
    "人物顔出し系": r"女性|男性|学生|院長|芸能人|患者|スタッフ",
    "衝撃・感情系": r"暴露|衝撃|警告|驚愕|ヤバ|禁断|驚き",
    "治療・施術映像系": r"治療|施術|抜歯|矯正|ホワイトニング|セラミック|インプラント|入れ歯",
    "情報・テキスト系": r"解説|理由|コツ|方法|ポイント|仕組み|基礎",
    "ランキング・まとめ系": r"TOP|ランキング|\d+選|まとめ",
}


# ── ヘルパー ──────────────────────────────────────────────

def ranking_table(df: pd.DataFrame, col: str, n: int = 10) -> str:
    """指定列の上位N本を Markdown テーブルで返す。NaN行は除外。"""
    sub = df.dropna(subset=[col]).nlargest(n, col)[["title", col]].reset_index(drop=True)
    sub.index += 1
    col_label = col.replace("_", "\\_")
    lines = [f"| # | タイトル | {col_label} |", "|---|---------|------:|"]
    for rank, row in sub.iterrows():
        val = f"{row[col]:,.2f}" if isinstance(row[col], float) else f"{row[col]:,}"
        lines.append(f"| {rank} | {row['title'][:40]} | {val} |")
    return "\n".join(lines)


def pattern_table(df: pd.DataFrame, patterns: dict[str, str], label: str) -> str:
    """パターン別の動画数・平均再生数・平均views_per_day を Markdown テーブルで返す。"""
    rows = []
    for name, pat in patterns.items():
        mask = df["title"].str.contains(pat, regex=True, na=False)
        n = mask.sum()
        if n == 0:
            continue
        avg_views = df[mask]["view_count"].mean()
        avg_vpd = df[mask]["views_per_day"].mean()
        rows.append((name, n, avg_views, avg_vpd))

    rows.sort(key=lambda x: x[2], reverse=True)

    lines = [
        f"| {label} | 動画数 | 平均再生数 | 平均views\\_per\\_day |",
        "|---|---:|---:|---:|",
    ]
    for name, n, avg_views, avg_vpd in rows:
        lines.append(f"| {name} | {n} | {avg_views:,.0f} | {avg_vpd:,.1f} |")
    return "\n".join(lines)


def avg_by_bucket(df: pd.DataFrame) -> str:
    """duration_bucket 別の平均再生数テーブルを返す。"""
    agg = (
        df.groupby("duration_bucket")
        .agg(動画数=("view_count", "count"), 平均再生数=("view_count", "mean"),
             平均views_per_day=("views_per_day", "mean"))
        .round(1)
    )
    agg = agg.reindex([o for o in BUCKET_ORDER if o in agg.index])
    lines = ["| 尺帯 | 動画数 | 平均再生数 | 平均views\\_per\\_day |", "|---|---:|---:|---:|"]
    for grp, row in agg.iterrows():
        lines.append(
            f"| {grp} | {int(row['動画数'])} | {row['平均再生数']:,.1f} | {row['平均views_per_day']:,.1f} |"
        )
    return "\n".join(lines)


def overall_summary(df: pd.DataFrame) -> str:
    """全体傾向の短い要約文を返す。"""
    total = len(df)
    avg_views = df["view_count"].mean()
    median_views = df["view_count"].median()
    top_video = df.loc[df["view_count"].idxmax(), "title"][:40]
    top_bucket = (
        df.groupby("duration_bucket")["view_count"].mean()
        .reindex(BUCKET_ORDER).dropna().idxmax()
    )
    analytics_note = ""
    if df["averageViewPercentage"].notna().any():
        avg_pct = df["averageViewPercentage"].mean()
        analytics_note = f"平均視聴率は **{avg_pct:.1f}%**。"

    return (
        f"対象動画数: **{total}本**。"
        f"平均再生数: **{avg_views:,.0f}回**（中央値: {median_views:,.0f}回）。"
        f"最多再生動画: 「{top_video}」。"
        f"動画時間帯では **{top_bucket}** が最も平均再生数が高い。"
        f"{analytics_note}"
    )


# ── メイン ────────────────────────────────────────────────

def generate_summary(input_path: str = INPUT_PATH, output_path: str = OUTPUT_PATH):
    src = Path(input_path)
    if not src.exists():
        print(f"エラー: {src} が見つかりません。")
        print("先に enrich_channel_data.py を実行してください。")
        sys.exit(1)

    df = pd.read_csv(src, encoding="utf-8-sig")
    channel_title = df["channel_title"].iloc[0] if "channel_title" in df.columns else "チャンネル"

    sections = []
    sections.append(f"# {channel_title} 分析サマリー")
    sections.append(f"生成日: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M')}")

    sections.append("\n## 全体の傾向\n")
    sections.append(overall_summary(df))

    # ランキング系
    sections.append("\n## 再生数 上位10本\n")
    sections.append(ranking_table(df, "view_count"))

    sections.append("\n## views\\_per\\_day 上位10本\n")
    sections.append(ranking_table(df, "views_per_day"))

    if df["averageViewPercentage"].notna().any():
        sections.append("\n## averageViewPercentage 上位10本\n")
        sections.append(ranking_table(df, "averageViewPercentage"))

    if df["like_rate"].notna().any():
        sections.append("\n## like\\_rate 上位10本\n")
        sections.append(ranking_table(df, "like_rate"))

    if df["subscribersGained"].notna().any():
        sections.append("\n## subscribersGained 上位10本\n")
        sections.append(ranking_table(df, "subscribersGained"))

    # 尺帯集計
    sections.append("\n## duration\\_bucket 別 平均再生数\n")
    sections.append(avg_by_bucket(df))

    # タイトル型別集計
    sections.append("\n## タイトル型別 平均再生数\n")
    sections.append("> タイトルキーワードによる分類（複数タイプに該当する場合は重複カウント）\n")
    sections.append(pattern_table(df, TITLE_PATTERNS, "タイトル型"))

    # サムネイル型別集計（タイトルから代理推定）
    sections.append("\n## サムネイル型別 平均再生数（タイトルから推定）\n")
    sections.append("> サムネイルと訴求軸はタイトルキーワードで代理分類\n")
    sections.append(pattern_table(df, THUMBNAIL_TYPES, "推定サムネイル型"))

    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(sections) + "\n", encoding="utf-8")
    print(f"保存完了: {dst.resolve()}")


if __name__ == "__main__":
    generate_summary()
