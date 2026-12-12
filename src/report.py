"""Generate a sleek, self-contained HTML visual audit report saved to Apify Key-Value Store."""

from __future__ import annotations

import html
from typing import Any


def _badge_class(verdict: str) -> str:
    if verdict == 'keep':
        return 'badge-keep'
    if verdict == 'review':
        return 'badge-review'
    return 'badge-reject'


def _score_color(score: float | None) -> str:
    if score is None:
        return '#64748b'
    if score >= 75:
        return '#10b981'
    if score >= 50:
        return '#f59e0b'
    return '#ef4444'


def build_html_report(items: list[dict[str, Any]], summary: dict[str, Any]) -> str:
    """Build a polished, interactive, self-contained HTML audit dashboard."""
    mode = html.escape(str(summary.get('mode', 'general')).upper())
    total = int(summary.get('totalRequested', len(items)))
    kept = int(summary.get('keptCount', 0))
    review = int(summary.get('reviewCount', 0))
    rejected = int(summary.get('rejectedCount', 0))
    dup_groups = int(summary.get('duplicateGroupsCount', 0))
    avg_score = summary.get('averageOverallScore')
    avg_score_txt = f'{avg_score:.1f}' if isinstance(avg_score, (int, float)) else '—'

    cards_html: list[str] = []
    for idx, item in enumerate(items, start=1):
        url = str(item.get('url', ''))
        safe_url = html.escape(url)
        verdict = str(item.get('verdict', 'error'))
        score = item.get('overallScore')
        sharpness = item.get('sharpnessScore')
        exposure = item.get('exposureScore')
        noise = item.get('noiseLevel')
        exp_status = html.escape(str(item.get('exposureStatus') or '—'))
        w = item.get('width')
        h = item.get('height')
        res_txt = f'{w} × {h} px ({item.get("megapixels")} MP)' if w and h else '—'

        swatches = ''.join(
            f'<span class="swatch" style="background:{html.escape(c["hex"])}" title="{html.escape(c["hex"])} ({c["percentage"]}%)"></span>'
            for c in (item.get('dominantColors') or [])
        )

        issues_html = ''.join(
            f'<span class="issue-tag">{html.escape(str(iss))}</span>'
            for iss in (item.get('issues') or [])
        ) or '<span class="ok-tag">No issues</span>'

        dup_badge = ''
        if item.get('duplicateGroupId'):
            gid = html.escape(str(item['duplicateGroupId']))
            if item.get('isBestInGroup'):
                dup_badge = f'<span class="dup-best">★ Best in {gid}</span>'
            else:
                dup_badge = f'<span class="dup-copy">Duplicate ({gid})</span>'

        exif_parts: list[str] = []
        if item.get('cameraModel'):
            exif_parts.append(html.escape(str(item['cameraModel'])))
        if item.get('lensModel'):
            exif_parts.append(html.escape(str(item['lensModel'])))
        if item.get('focalLengthMm'):
            exif_parts.append(f'{item["focalLengthMm"]}mm')
        if item.get('fNumber'):
            exif_parts.append(f'f/{item["fNumber"]}')
        if item.get('shutterSpeed'):
            exif_parts.append(html.escape(str(item['shutterSpeed'])))
        if item.get('iso'):
            exif_parts.append(f'ISO {item["iso"]}')
        exif_line = ' · '.join(exif_parts) if exif_parts else 'No EXIF metadata'

        score_val = f'{score:.1f}' if isinstance(score, (int, float)) else 'ERR'
        score_pct = max(0.0, min(100.0, float(score))) if isinstance(score, (int, float)) else 0.0
        bar_color = _score_color(score if isinstance(score, (int, float)) else None)

        error_block = ''
        if item.get('error'):
            error_block = f'<div class="err-box">{html.escape(str(item["error"]))}</div>'

        cards_html.append(
            f"""
            <article class="card" data-verdict="{html.escape(verdict)}">
              <div class="card-head">
                <div class="url-wrap">
                  <span class="idx">#{idx}</span>
                  <span class="url" title="{safe_url}">{safe_url}</span>
                </div>
                <div class="badges">
                  {dup_badge}
                  <span class="badge {_badge_class(verdict)}">{html.escape(verdict.upper())}</span>
                </div>
              </div>
              <div class="score-row">
                <div class="score-num" style="color:{bar_color}">{score_val}<span>/100</span></div>
                <div class="bar-track"><div class="bar-fill" style="width:{score_pct}%;background:{bar_color}"></div></div>
              </div>
              <div class="metrics">
                <div><label>Sharpness</label><strong>{sharpness if sharpness is not None else "—"}</strong></div>
                <div><label>Exposure</label><strong>{exposure if exposure is not None else "—"} ({exp_status})</strong></div>
                <div><label>Noise</label><strong>{noise if noise is not None else "—"}</strong></div>
                <div><label>Resolution</label><strong>{res_txt}</strong></div>
                <div><label>White BG</label><strong>{item.get("whiteBackgroundPct", "—")}%</strong></div>
                <div><label>Temp</label><strong>{html.escape(str(item.get("colorTemperature") or "—"))}</strong></div>
              </div>
              <div class="meta-row">
                <div class="swatches">{swatches}</div>
                <div class="exif">{exif_line}</div>
              </div>
              <div class="issues">{issues_html}</div>
              {error_block}
            </article>
            """
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Photo Quality &amp; Culling Audit Report</title>
  <style>
    :root {{
      --bg: #0b1120; --surface: #111827; --border: #1f2937;
      --text: #f3f4f6; --muted: #9ca3af; --accent: #10b981;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text); padding: 28px 20px 60px;
    }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: baseline; gap: 12px; margin-bottom: 24px; }}
    h1 {{ margin: 0; font-size: 24px; letter-spacing: -0.02em; }}
    .mode-pill {{ background: #1e293b; color: #38bdf8; border: 1px solid #334155; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 22px; }}
    .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 14px 16px; }}
    .kpi label {{ display: block; font-size: 12px; color: var(--muted); margin-bottom: 4px; }}
    .kpi strong {{ font-size: 24px; font-weight: 700; }}
    .filters {{ display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 18px; }}
    .filters button {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600;
    }}
    .filters button.active {{ background: var(--accent); color: #052e16; border-color: var(--accent); }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 16px; }}
    .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 16px; display: flex; flex-direction: column; gap: 12px; }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .url-wrap {{ display: flex; align-items: center; gap: 6px; min-width: 0; }}
    .idx {{ color: var(--muted); font-size: 12px; font-weight: 700; }}
    .url {{ font-size: 13px; color: #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .badges {{ display: flex; align-items: center; gap: 6px; flex-shrink: 0; }}
    .badge {{ padding: 3px 9px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
    .badge-keep {{ background: #064e3b; color: #34d399; }}
    .badge-review {{ background: #451a03; color: #fbbf24; }}
    .badge-reject {{ background: #450a0a; color: #f87171; }}
    .dup-best {{ background: #1e3a8a; color: #93c5fd; padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; }}
    .dup-copy {{ background: #334155; color: #cbd5e1; padding: 3px 8px; border-radius: 999px; font-size: 11px; }}
    .score-row {{ display: flex; align-items: center; gap: 12px; }}
    .score-num {{ font-size: 22px; font-weight: 800; min-width: 78px; }}
    .score-num span {{ font-size: 12px; color: var(--muted); font-weight: 500; }}
    .bar-track {{ flex: 1; height: 8px; background: #1f2937; border-radius: 999px; overflow: hidden; }}
    .bar-fill {{ height: 100%; border-radius: 999px; }}
    .metrics {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; background: #0f172a; padding: 10px; border-radius: 10px; }}
    .metrics label {{ display: block; font-size: 11px; color: var(--muted); }}
    .metrics strong {{ font-size: 12px; color: #f8fafc; }}
    .meta-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
    .swatches {{ display: flex; gap: 5px; }}
    .swatch {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid rgba(255,255,255,0.2); display: inline-block; }}
    .exif {{ font-size: 11px; color: var(--muted); }}
    .issues {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .issue-tag {{ background: #3f1d2e; color: #fda4af; font-size: 11px; padding: 3px 8px; border-radius: 6px; }}
    .ok-tag {{ background: #064e3b; color: #6ee7b7; font-size: 11px; padding: 3px 8px; border-radius: 6px; }}
    .err-box {{ background: #450a0a; color: #fecaca; font-size: 12px; padding: 8px; border-radius: 8px; }}
    .hidden {{ display: none !important; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>Photo Quality &amp; Culling Audit Report</h1>
      <span class="mode-pill">MODE: {mode}</span>
    </header>
    <section class="kpis">
      <div class="kpi"><label>Total Images</label><strong>{total}</strong></div>
      <div class="kpi"><label>Keep</label><strong style="color:#10b981">{kept}</strong></div>
      <div class="kpi"><label>Review</label><strong style="color:#f59e0b">{review}</strong></div>
      <div class="kpi"><label>Reject</label><strong style="color:#ef4444">{rejected}</strong></div>
      <div class="kpi"><label>Duplicate Bursts</label><strong style="color:#38bdf8">{dup_groups}</strong></div>
      <div class="kpi"><label>Avg Score</label><strong>{avg_score_txt}</strong></div>
    </section>
    <nav class="filters">
      <button class="active" data-filter="all">All ({len(items)})</button>
      <button data-filter="keep">Keep ({kept})</button>
      <button data-filter="review">Review ({review})</button>
      <button data-filter="reject">Reject ({rejected})</button>
    </nav>
    <main class="grid">
      {"".join(cards_html)}
    </main>
  </div>
  <script>
    document.querySelectorAll('.filters button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const f = btn.dataset.filter;
        document.querySelectorAll('.card').forEach(c => {{
          c.classList.toggle('hidden', f !== 'all' && c.dataset.verdict !== f);
        }});
      }});
    }});
  </script>
</body>
</html>
"""
