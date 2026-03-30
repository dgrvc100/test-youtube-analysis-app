#!/usr/bin/env python3
"""
channel_videos_enriched.csv と channel_analysis_summary.md をもとに
AI向けの考察レポートを生成する。

使い方:
    python scripts/generate_insights.py
"""

import sys
from pathlib import Path

import pandas as pd

CSV_PATH = "data/processed/channel_videos_enriched.csv"
SUMMARY_PATH = "data/processed/channel_analysis_summary.md"
OUTPUT_PATH = "data/processed/channel_analysis_insights.md"

BUCKET_ORDER = ["short", "1-5min", "5-15min", "15-30min", "30min+"]

# タイトル型パターン
TITLE_PATTERNS = {
    "密着・大公開系": r"密着|大公開|全て公開|の様子|全公開|レポ",
    "暴露・警告系": r"暴露|警告|衝撃|ヤバ|禁断|真実|注意|嘘",
    "ランキング・N選系": r"TOP\d*|ランキング|\d+選",
    "解説・理由系": r"解説|理由|仕組み|なぜ|どうして|方法|コツ|ポイント",
    "ターゲット明示系": r"\d+代|女性|男性|学生|芸能人|患者|院長",
    "疑問・問いかけ系": r"[？?]",
    "比較・どっち系": r"比較|vs|VS|違い|どっち|メリット|デメリット",
}

# サムネイル型パターン（タイトルから代理推定）
THUMBNAIL_TYPES = {
    "人物顔出し系": r"女性|男性|学生|院長|芸能人|患者|スタッフ",
    "衝撃・感情系": r"暴露|衝撃|警告|驚愕|ヤバ|禁断|驚き",
    "治療・施術映像系": r"治療|施術|抜歯|矯正|ホワイトニング|セラミック|インプラント|入れ歯",
    "情報・テキスト系": r"解説|理由|コツ|方法|ポイント|仕組み|基礎",
    "ランキング・まとめ系": r"TOP|ランキング|\d+選|まとめ",
}

# ── ユーティリティ ────────────────────────────────────────


def pct(a: int, b: int) -> str:
    return f"{a / b * 100:.0f}%" if b else "N/A"


def top_titles(df: pd.DataFrame, col: str, n: int = 3) -> list[str]:
    return df.dropna(subset=[col]).nlargest(n, col)["title"].tolist()


def label(title: str, max_len: int = 38) -> str:
    return title[:max_len] + "…" if len(title) > max_len else title


def pattern_avg(df: pd.DataFrame, patterns: dict[str, str]) -> list[tuple]:
    """パターン別の (名前, 件数, 平均再生数, views_per_day) リストを返す（高い順）。"""
    rows = []
    for name, pat in patterns.items():
        mask = df["title"].str.contains(pat, regex=True, na=False)
        n = mask.sum()
        if n == 0:
            continue
        rows.append((name, int(n), df[mask]["view_count"].mean(), df[mask]["views_per_day"].mean()))
    return sorted(rows, key=lambda x: x[2], reverse=True)


# ── 分析ロジック ──────────────────────────────────────────


def analyze_thumbnail_patterns(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """伸びやすいサムネイルの型の傾向を分析する。"""
    lines = []
    lines.append("> サムネイルの実画像データはAPIで取得できないため、タイトルキーワードから構成型を代理推定しています。\n")

    rows = pattern_avg(df, THUMBNAIL_TYPES)
    if not rows:
        return lines + ["- 分類できるパターンが不足しています。"]

    best_type, best_n, best_avg, best_vpd = rows[0]
    worst_type, worst_n, worst_avg, _ = rows[-1]

    lines.append(f"**最も平均再生数が高い型: {best_type}**（{best_n}本、平均 {best_avg:,.0f}回 / {best_vpd:,.1f} views/day）")
    lines.append("")

    lines.append("| サムネイル推定型 | 本数 | 平均再生数 | 平均views/day |")
    lines.append("|---|---:|---:|---:|")
    for name, n, avg, vpd in rows:
        lines.append(f"| {name} | {n} | {avg:,.0f} | {vpd:,.1f} |")

    lines.append("")

    # 強い型の動画例
    best_mask = df["title"].str.contains(THUMBNAIL_TYPES[best_type], regex=True, na=False)
    lines.append(f"**{best_type} の上位例:**")
    for t in top_titles(df[best_mask], "view_count", 3):
        lines.append(f"- 「{label(t)}」")

    lines.append("")

    # 仮説
    if best_avg > worst_avg * 1.5:
        ratio = best_avg / max(worst_avg, 1)
        lines.append(
            f"**仮説**: {best_type} は {worst_type} の約 **{ratio:.1f}倍** の平均再生数。"
            f"サムネイルに{_thumbnail_hypothesis(best_type)}ことが、クリック率を押し上げている可能性が高い。"
        )
    else:
        lines.append("**仮説**: 型による再生数差は小さく、タイトル文言とサムネイルの一致度・テキスト可読性の改善が次の改善軸。")

    return lines


def _thumbnail_hypothesis(thumb_type: str) -> str:
    mapping = {
        "人物顔出し系": "人物の表情・感情が視覚的なフックになる",
        "衝撃・感情系": "強い感情訴求（驚き・不安）で好奇心を刺激する",
        "治療・施術映像系": "実際の治療映像がリアリティと信頼感を与える",
        "情報・テキスト系": "明快な情報提示でターゲット層に刺さる",
        "ランキング・まとめ系": "一覧性・比較欲求に訴えかける",
    }
    return mapping.get(thumb_type, "強い視覚的訴求がある")


def analyze_title_patterns(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """伸びやすいタイトルの型の傾向を分析する。"""
    lines = []

    rows = pattern_avg(df, TITLE_PATTERNS)

    lines.append("| タイトル型 | 本数 | 平均再生数 | 平均views/day |")
    lines.append("|---|---:|---:|---:|")
    for name, n, avg, vpd in rows:
        lines.append(f"| {name} | {n} | {avg:,.0f} | {vpd:,.1f} |")

    lines.append("")

    # 上位型の考察
    if rows:
        top_type, top_n, top_avg, _ = rows[0]
        lines.append(f"**最強型: {top_type}**（平均 {top_avg:,.0f}回）")
        lines.append("")

    # 構造的な分析
    has_brackets = df["title"].str.contains(r"【.*?】", regex=True, na=False)
    has_number = df["title"].str.contains(r"\d", regex=True, na=False)
    has_result = df["title"].str.contains(r"結果|判明|だった|でした|になった", regex=True, na=False)
    has_person = df["title"].str.contains(r"女性|男性|学生|芸能人|患者|院長|\d+代", regex=True, na=False)

    checks = [
        ("【】囲みあり", has_brackets),
        ("数字入り", has_number),
        ("結果先出し型", has_result),
        ("人物・属性明示", has_person),
    ]
    lines.append("**タイトル構造別 平均再生数:**")
    lines.append("")
    lines.append("| 構造 | 本数 | 平均再生数 |")
    lines.append("|---|---:|---:|")
    for name, mask in checks:
        n = mask.sum()
        avg = df[mask]["view_count"].mean() if n > 0 else 0
        avg_not = df[~mask]["view_count"].mean() if (~mask).sum() > 0 else 0
        diff = "↑" if avg > avg_not * 1.1 else ("↓" if avg < avg_not * 0.9 else "→")
        lines.append(f"| {name}（{n}本） | {diff} | {avg:,.0f}回 |")

    lines.append("")
    lines.append("**改善示唆:**")

    # 人物明示の効果
    avg_person = df[has_person]["view_count"].mean() if has_person.sum() > 0 else 0
    avg_noperson = df[~has_person]["view_count"].mean() if (~has_person).sum() > 0 else 0
    if avg_person > avg_noperson * 1.3:
        lines.append(
            f"- **人物・属性の明示**が最も効果的（あり: {avg_person:,.0f}回 vs なし: {avg_noperson:,.0f}回）。"
            "「誰の話か」をタイトル冒頭に入れるだけでクリック率が上がる可能性が高い。"
        )

    # 結果先出しの効果
    avg_result = df[has_result]["view_count"].mean() if has_result.sum() > 0 else 0
    avg_noresult = df[~has_result]["view_count"].mean() if (~has_result).sum() > 0 else 0
    if has_result.sum() >= 3 and avg_result > avg_noresult:
        lines.append(
            f"- **結果先出し型**（「〜した結果」「〜で判明」）は平均 {avg_result:,.0f}回。"
            "結末を先に示すことで視聴者の「気になる」を刺激できる。"
        )

    lines.append("- **「誰が・何をして・どうなったか」** を40字以内で完結させる設計を目指す。")
    lines.append("- 検索流入を狙う場合は症状・治療名を前半に、感情訴求は後半に配置するのが基本構成。")

    return lines


def winning_patterns(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """データから再現可能な勝ちパターンを抽出する。"""
    lines = []

    # パターン1: 人物 × 密着
    pat1 = df["title"].str.contains(r"女性|男性|学生|芸能人|患者", regex=True, na=False) & \
           df["title"].str.contains(r"密着|大公開|全て公開|の様子|治療", regex=True, na=False)
    if pat1.sum() >= 2:
        avg1 = df[pat1]["view_count"].mean()
        lines.append(f"### パターン1: 人物密着型 ✅ 最強")
        lines.append(f"**「〇〇（属性）の△△（治療名）密着・大公開」**")
        lines.append(f"- 平均再生数: **{avg1:,.0f}回**（{pat1.sum()}本）")
        lines.append("- なぜ強いか: 「誰が・何をしたか」が明確で検索意図と感情的関心を同時に満たす")
        lines.append("- 再現方法: 実際の患者（許諾済み）の治療を密着撮影 → 属性＋治療名＋驚きの結果をタイトルに入れる")
        lines.append("")
        lines.append("**実例:**")
        for t in top_titles(df[pat1], "view_count", 2):
            v = df[df["title"] == t]["view_count"].values[0]
            lines.append(f"- 「{label(t)}」（{v:,}回）")
        lines.append("")

    # パターン2: 暴露・警告 × 専門家権威
    pat2 = df["title"].str.contains(r"暴露|警告|衝撃|ヤバ|禁断|真実", regex=True, na=False)
    if pat2.sum() >= 2:
        avg2 = df[pat2]["view_count"].mean()
        overall_avg = df["view_count"].mean()
        emoji = "✅" if avg2 > overall_avg else "⚠️"
        lines.append(f"### パターン2: 専門家×暴露型 {emoji}")
        lines.append(f"**「歯科医師が暴露する○○の真実」「やってはいけない△△」**")
        lines.append(f"- 平均再生数: **{avg2:,.0f}回**（{pat2.sum()}本）/ 全体平均 {overall_avg:,.0f}回")
        lines.append("- なぜ強いか: 「専門家しか知らない情報」という希少性 × 不安・好奇心の刺激")
        lines.append("- 再現方法: 「〇〇をやってはいけない理由」「実は△△している人が多い」形式で、患者が知らない裏情報を開示する")
        lines.append("")

    # パターン3: ランキング × 数字
    pat3 = df["title"].str.contains(r"TOP\d*|ランキング|\d+選", regex=True, na=False)
    if pat3.sum() >= 2:
        avg3 = df[pat3]["view_count"].mean()
        lines.append(f"### パターン3: ランキング・N選型")
        lines.append(f"**「歯医者が選ぶ○○TOP5」「絶対に知っておくべき△△3選」**")
        lines.append(f"- 平均再生数: **{avg3:,.0f}回**（{pat3.sum()}本）")
        lines.append("- なぜ強いか: 情報の一覧性 × 「自分は知っているか？」という確認欲求")
        lines.append("- 再現方法: 再生数の高い解説テーマをランキング形式に再構成して再投稿する")
        lines.append("")

    if not lines:
        lines.append("- データ本数が少なく勝ちパターンの特定には追加サンプルが必要です。")

    return lines


def analyze_channel_issues(df: pd.DataFrame, high: pd.DataFrame, low: pd.DataFrame) -> list[str]:
    """現状の課題と解決策を整理する。"""
    lines = []

    person_mask = df["title"].str.contains(r"女性|男性|学生|芸能人|患者", regex=True, na=False)
    info_mask = df["title"].str.contains(r"解説|理由|方法|コツ|ポイント", regex=True, na=False)
    avg_person = df[person_mask]["view_count"].mean() if person_mask.sum() > 0 else 0
    avg_info = df[info_mask]["view_count"].mean() if info_mask.sum() > 0 else 0

    # 課題1: 解説系偏重
    if info_mask.sum() > person_mask.sum() and avg_person > avg_info * 1.2:
        lines.append("### 課題1: 解説・情報系に偏っているが、実績は人物密着系の方が圧倒的に強い")
        lines.append(f"- 現状: 解説系 {info_mask.sum()}本（平均 {avg_info:,.0f}回）vs 人物系 {person_mask.sum()}本（平均 {avg_person:,.0f}回）")
        lines.append("- 原因: 制作コストの低い解説系に流れやすい / 患者撮影の許諾・段取りが障壁")
        lines.append("- 解決策: 週1本の割合で人物密着コンテンツを確保する仕組みをつくる（通院患者への事前同意取得の定型化）")
        lines.append("")

    # 課題2: 再生数の中央値 vs 平均値の乖離
    median_views = df["view_count"].median()
    avg_views = df["view_count"].mean()
    if avg_views > median_views * 2:
        lines.append("### 課題2: 一部の動画が突出しており、残りの多くが低再生数")
        lines.append(f"- 現状: 平均 {avg_views:,.0f}回 / 中央値 {median_views:,.0f}回（乖離が大きい）")
        lines.append("- 原因: バズ動画に依存しており、安定的に伸びる「ベースライン動画」が少ない")
        lines.append("- 解決策: 検索流入型（症状名＋解決策）のストック動画を意識的に積み上げる。バズ狙いとSEO狙いを2:3程度で混在させる")
        lines.append("")

    # 課題3: like_rate と comment_rate の低さ
    if df["like_rate"].notna().any():
        avg_like = df["like_rate"].mean()
        if avg_like < 1.0:
            lines.append(f"### 課題3: エンゲージメント率が低い（平均高評価率 {avg_like:.2f}%）")
            lines.append("- 原因: 視聴者に「行動を促す」設計（CTA）が弱い可能性")
            lines.append("- 解決策: 動画中盤と終盤に「参考になったら高評価をお願いします」の自然なCTAを挿入。コメント欄を活性化する問いかけ（「あなたはどちら派？」）を毎回入れる")
            lines.append("")

    # 課題4: 尺の問題
    bucket_avg = df.groupby("duration_bucket")["view_count"].mean().reindex(BUCKET_ORDER).dropna()
    if len(bucket_avg) >= 2:
        worst_bucket = bucket_avg.idxmin()
        worst_cnt = df[df["duration_bucket"] == worst_bucket].shape[0]
        if worst_cnt >= 3:
            lines.append(f"### 課題4: {worst_bucket} の動画が多いが平均再生数は最低水準（{bucket_avg[worst_bucket]:,.0f}回）")
            lines.append(f"- 現状: {worst_bucket} 帯に {worst_cnt}本 が集中")
            lines.append("- 原因: 尺が長すぎて冒頭で離脱される、または視聴者の集中力の限界を超えている可能性")
            lines.append(f"- 解決策: この尺帯の動画を分割・再編集して短くするか、構成の最初30秒に「これだけで得られるもの」を明示する")
            lines.append("")

    if not lines:
        lines.append("- 明確な課題は特定できませんでした。動画本数を増やしてデータを蓄積してください。")

    return lines


def conversion_tactics(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """コンバージョンを発生・促進させるための本質施策を提案する。"""
    lines = []

    # チャンネル登録
    if df["subscribersGained"].notna().any():
        sub_corr_title = (df.dropna(subset=["subscribersGained"])
                          .groupby(df["title"].str.contains(r"女性|男性|学生|患者", regex=True, na=False))
                          ["subscribersGained"].mean())
        sub_top = df.dropna(subset=["subscribersGained"]).nlargest(3, "subscribersGained")[["title", "subscribersGained"]]

        lines.append("### チャンネル登録（subscribersGained）")
        lines.append("")
        lines.append("登録を最も獲得している動画 TOP3:")
        for _, row in sub_top.iterrows():
            lines.append(f"- 「{label(row['title'])}」 → +{int(row['subscribersGained'])}人")
        lines.append("")
        lines.append("**施策:**")
        lines.append("- 「この動画が良かった人はチャンネル登録で最新情報を受け取れます」を動画終盤（残り1分以内）に必ず入れる")
        lines.append("- 登録獲得数が多い動画を「入口動画」として位置づけ、概要欄とチャンネルトップにピン留めする")
        lines.append("- 初見視聴者が多いテーマ（ランキング・暴露系）の終盤に「関連動画へ誘導するエンドカード」を設置する")
        lines.append("")

    # 高評価
    if df["like_rate"].notna().any():
        avg_like = df["like_rate"].mean()
        high_like = df.dropna(subset=["like_rate"]).nlargest(3, "like_rate")[["title", "like_rate"]]
        lines.append(f"### 高評価率（平均 {avg_like:.2f}%）")
        lines.append("")
        lines.append("高評価率 TOP3:")
        for _, row in high_like.iterrows():
            lines.append(f"- 「{label(row['title'])}」 → {row['like_rate']:.2f}%")
        lines.append("")
        lines.append("**施策:**")
        lines.append("- 視聴者の「共感・納得・驚き」が最大化するタイミング（結論を提示した直後）でCTAを入れる")
        lines.append("- コメント欄への問いかけ（「あなたはどう思いますか？」）は高評価と同時に押させやすい")
        lines.append("")

    # コメント
    if df["comment_rate"].notna().any():
        avg_comment = df["comment_rate"].mean()
        lines.append(f"### コメント誘発（平均コメント率 {avg_comment:.3f}%）")
        lines.append("")
        lines.append("**施策:**")
        lines.append("- 動画の最後に「質問はコメント欄へ」「あなたはどちら？」など具体的な問いを投げかける")
        lines.append("- コメントへの返信を定期的に行いコミュニティ感を醸成する → 次回動画の「常連視聴者」へ転換させる")
        lines.append("")

    # 来院・問い合わせへの転換（歯科医院チャンネル特有）
    lines.append("### 来院・問い合わせへの転換（チャンネル特有の最終KPI）")
    lines.append("")
    lines.append("**施策:**")
    lines.append("- 概要欄に予約ページ・LINE登録のリンクを必ず記載し、「動画を見た」と伝えると割引などの特典をつけて誘導する")
    lines.append("- 治療密着動画の終盤に「このような治療は当院でも対応しています」のサラリとした告知を入れる")
    lines.append("- 「よくある質問」「〇〇が心配な方向け」動画は、不安解消 → 来院動機の流れを意識して構成する")
    lines.append("- ターゲット（地域名＋治療名）でSEO検索されやすいタイトルの動画を定期的に投稿し、検索流入からの来院を増やす")

    return lines


def infer_viewer_persona(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """伸びている動画から視聴者ペルソナを推測する。"""
    lines = []

    # 年代・属性の推定
    age_50up = df["title"].str.contains(r"40代|50代|60代|高齢", regex=True, na=False)
    age_young = df["title"].str.contains(r"20代|30代|学生", regex=True, na=False)
    gender_f = df["title"].str.contains(r"女性|主婦|ママ", regex=True, na=False)
    gender_m = df["title"].str.contains(r"男性", regex=True, na=False)

    # 治療関心テーマ
    whitening = df["title"].str.contains(r"ホワイトニング|白", regex=True, na=False)
    implant = df["title"].str.contains(r"インプラント|入れ歯", regex=True, na=False)
    orthodontics = df["title"].str.contains(r"矯正|歯並び", regex=True, na=False)
    cavity = df["title"].str.contains(r"虫歯|神経|被せ|詰め", regex=True, na=False)

    # 上位動画から傾向を読む
    top10 = df.nlargest(10, "view_count")

    lines.append("### 主要ペルソナ（上位10動画から推測）")
    lines.append("")

    # ペルソナ1: 治療密着・美容系関心層
    beauty_mask = top10["title"].str.contains(r"ホワイトニング|学生|女性|白|美", regex=True, na=False)
    if beauty_mask.sum() >= 2:
        lines.append("**ペルソナA: 美容・見た目改善に関心の高い層（20〜40代女性中心）**")
        lines.append("- 関心: 歯の白さ、見た目改善、治療費の透明性")
        lines.append("- 動機: 「自分もやってみたい」「どんな治療か知りたい」")
        lines.append("- コンテンツとの接点: 治療密着・ビフォーアフター動画でリアルな体験を代理体験")
        lines.append("- 来院転換策: 「まず一度相談だけ」という低ハードル行動を促す動画構成")
        lines.append("")

    # ペルソナ2: 情報収集・不安解消型
    info_mask = top10["title"].str.contains(r"暴露|知らない|警告|やってはいけない|注意|危険", regex=True, na=False)
    if info_mask.sum() >= 1:
        lines.append("**ペルソナB: 口腔ケアに不安・疑問を持つ情報収集層（30〜50代男女）**")
        lines.append("- 関心: 「自分の歯は大丈夫か」「何が正しいのか」「歯医者に騙されていないか」")
        lines.append("- 動機: 不安解消・知識習得・納得して治療を受けたい")
        lines.append("- コンテンツとの接点: 「歯医者が教えない本当のこと」系の暴露・警告動画")
        lines.append("- 来院転換策: 信頼感の醸成 → 「この先生に相談したい」という指名来院へ繋げる")
        lines.append("")

    # ペルソナ3: 高齢・入れ歯・インプラント層
    if implant.sum() >= 2:
        avg_implant = df[implant]["view_count"].mean()
        lines.append("**ペルソナC: 入れ歯・インプラント検討中の中高年層（50〜70代）**")
        lines.append("- 関心: 費用・見た目・咀嚼機能・治療期間")
        lines.append("- 動機: 「自分に合う治療を選びたい」「失敗したくない」")
        lines.append(f"- インプラント・入れ歯関連動画の平均再生数: {avg_implant:,.0f}回")
        lines.append("- 来院転換策: 費用感・治療期間の明示と「無料相談」の告知")
        lines.append("")

    lines.append("### ペルソナ共通の心理パターン")
    lines.append("")
    lines.append("- **「恥ずかしい」「怖い」という歯科受診への心理的ハードル**: 動画で事前情報を得ることで不安を軽減してから来院するタイプが多い")
    lines.append("- **「プロに任せたい」という信頼欲求**: 院長・スタッフが顔出しで解説することで信頼感が高まりやすい")
    lines.append("- **「自分ごと化」の欲求**: 自分の年代・性別・症状と近い事例に強く反応する → ターゲット明示型タイトルが有効な根拠")

    return lines


def analyze_strong_videos(df: pd.DataFrame, high: pd.DataFrame) -> list[str]:
    """強い動画の共通点を抽出する。"""
    lines = []
    total_high = len(high)
    if total_high == 0:
        return ["- 上位動画が特定できませんでした。"]

    # 尺
    top_bucket = (
        high["duration_bucket"].value_counts()
        .reindex(BUCKET_ORDER, fill_value=0).idxmax()
    )
    top_bucket_cnt = high["duration_bucket"].value_counts().get(top_bucket, 0)
    lines.append(f"- 動画時間は **{top_bucket}** が {top_bucket_cnt}本（{pct(top_bucket_cnt, total_high)}）と最多。")

    # 人物登場
    person_mask = high["title"].str.contains(r"女性|男性|学生|芸能人|院長|スタッフ|患者", regex=True, na=False)
    if person_mask.sum() >= 2:
        lines.append(f"- タイトルに **人物・属性ワード** を含む動画が {person_mask.sum()}本（{pct(person_mask.sum(), total_high)}）。")

    # 暴露・警告系の比率
    shock_mask = high["title"].str.contains(r"暴露|警告|衝撃|ヤバ|禁断|真実", regex=True, na=False)
    if shock_mask.sum() >= 2:
        lines.append(f"- **暴露・警告系**ワードを含む動画が {shock_mask.sum()}本（{pct(shock_mask.sum(), total_high)}）。")

    # 視聴継続率
    if high["averageViewPercentage"].notna().any():
        avg_pct = high["averageViewPercentage"].mean()
        lines.append(f"- 平均視聴率: **{avg_pct:.1f}%**。")

    lines.append("- 代表例:")
    for t in top_titles(high, "view_count", 3):
        v = high[high["title"] == t]["view_count"].values[0]
        lines.append(f"  - 「{label(t)}」（{v:,}回）")

    return lines


def analyze_weak_videos(df: pd.DataFrame, low: pd.DataFrame) -> list[str]:
    """弱い動画の共通点を抽出する。"""
    lines = []
    total_low = len(low)
    if total_low == 0:
        return ["- 下位動画が特定できませんでした。"]

    # 尺
    bot_bucket = (
        low["duration_bucket"].value_counts()
        .reindex(BUCKET_ORDER, fill_value=0).idxmax()
    )
    bot_bucket_cnt = low["duration_bucket"].value_counts().get(bot_bucket, 0)
    lines.append(f"- 動画時間は **{bot_bucket}** が {bot_bucket_cnt}本（{pct(bot_bucket_cnt, total_low)}）と最多。")

    # 人物なし
    person_mask = low["title"].str.contains(r"女性|男性|学生|芸能人|院長|スタッフ|患者", regex=True, na=False)
    no_person = total_low - person_mask.sum()
    if no_person >= total_low * 0.7:
        lines.append(f"- タイトルに人物ワードがない動画が {no_person}本（{pct(no_person, total_low)}）。「誰の話か」が不明確なことが多い。")

    # 解説偏重
    info_mask = low["title"].str.contains(r"解説|理由|方法|コツ|ポイント", regex=True, na=False)
    if info_mask.sum() >= 3:
        avg_info = low[info_mask]["view_count"].mean()
        lines.append(f"- 解説・情報系が {info_mask.sum()}本と多く（平均 {avg_info:,.0f}回）。テーマの差別化が課題。")

    lines.append("- 代表例:")
    for t in top_titles(low, "view_count", 3):
        lines.append(f"  - 「{label(t)}」")

    return lines


def suggest_duration(df: pd.DataFrame) -> list[str]:
    """尺の改善案を提案する。"""
    lines = []

    avg_by_bucket_s = (
        df.groupby("duration_bucket")["view_count"].mean()
        .reindex(BUCKET_ORDER).dropna()
    )
    best = avg_by_bucket_s.idxmax()
    worst = avg_by_bucket_s.idxmin()
    lines.append(f"- 平均再生数が最も高い尺帯: **{best}**（{avg_by_bucket_s[best]:,.0f}回）")
    lines.append(f"- 最も低い尺帯: **{worst}**（{avg_by_bucket_s[worst]:,.0f}回）→ この尺帯は構成見直しまたは本数削減を検討")

    if df["averageViewDuration"].notna().any():
        avg_dur = df["averageViewDuration"].mean()
        lines.append(
            f"- 平均視聴時間: **{avg_dur:.0f}秒**。序盤 {min(int(avg_dur), 60)}秒 以内に「なぜ見るべきか」を提示する構成が有効"
        )

    if df["averageViewPercentage"].notna().any():
        avg_pct = df["averageViewPercentage"].mean()
        if avg_pct < 40:
            lines.append(f"- 平均視聴率 {avg_pct:.1f}%: 改善余地あり → 冒頭の掴みと中盤の離脱ポイント対策を優先")
        else:
            lines.append(f"- 平均視聴率 {avg_pct:.1f}%: 良好 → 現在の構成テンポを維持する")

    return lines


# ── メイン ────────────────────────────────────────────────


def generate_insights(
    csv_path: str = CSV_PATH,
    summary_path: str = SUMMARY_PATH,
    output_path: str = OUTPUT_PATH,
):
    for p in [csv_path, summary_path]:
        if not Path(p).exists():
            print(f"エラー: {p} が見つかりません。")
            print("先に fetch_channel_data.py → enrich_channel_data.py → generate_summary.py を実行してください。")
            sys.exit(1)

    df = pd.read_csv(csv_path, encoding="utf-8-sig")
    channel_title = df["channel_title"].iloc[0] if "channel_title" in df.columns else "チャンネル"
    summary_text = Path(summary_path).read_text(encoding="utf-8")

    # 高評価群・低評価群（公開7日以上の動画で定義）
    old = df[df["days_since_publish"] > 7].copy()
    threshold = old["view_count"].median()
    high = old[old["view_count"] >= threshold]
    low = old[old["view_count"] < threshold]

    sections: list[str] = []
    ts = pd.Timestamp.now().strftime("%Y-%m-%d %H:%M")

    sections.append(f"# {channel_title} 考察レポート")
    sections.append(f"生成日: {ts}  |  分析対象: {len(df)}本（公開7日以上: {len(old)}本 / 中央値閾値: {threshold:,.0f}回）\n")
    sections.append("---\n")

    sections.append("## 1. 伸びやすいサムネイルの型の傾向\n")
    sections.extend(analyze_thumbnail_patterns(df, high))

    sections.append("\n## 2. 伸びやすいタイトルの型の傾向\n")
    sections.extend(analyze_title_patterns(df, high))

    sections.append("\n## 3. 強い動画の共通点\n")
    sections.append(f"> 定義: 公開7日以上かつ再生数 **{threshold:,.0f}回以上** の動画（{len(high)}本）\n")
    sections.extend(analyze_strong_videos(df, high))

    sections.append("\n## 4. 弱い動画の共通点\n")
    sections.append(f"> 定義: 公開7日以上かつ再生数 **{threshold:,.0f}回未満** の動画（{len(low)}本）\n")
    sections.extend(analyze_weak_videos(df, low))

    sections.append("\n## 5. 伸ばすための勝ちパターン\n")
    sections.extend(winning_patterns(df, high))

    sections.append("\n## 6. 今のチャンネルの課題と解決策\n")
    sections.extend(analyze_channel_issues(df, high, low))

    sections.append("\n## 7. 尺の改善案\n")
    sections.extend(suggest_duration(df))

    sections.append("\n## 8. コンバージョンを発生・促進させるための本質施策\n")
    sections.extend(conversion_tactics(df, high))

    sections.append("\n## 9. 伸びている動画から推測できる視聴者ペルソナ\n")
    sections.extend(infer_viewer_persona(df, high))

    sections.append("\n---\n")
    sections.append("## 参考: サマリー全文\n")
    sections.append("<details><summary>channel_analysis_summary.md（クリックで展開）</summary>\n")
    sections.append("```")
    sections.append(summary_text.strip())
    sections.append("```\n</details>\n")

    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("\n".join(sections) + "\n", encoding="utf-8")
    print(f"保存完了: {dst.resolve()}")


if __name__ == "__main__":
    generate_insights()
