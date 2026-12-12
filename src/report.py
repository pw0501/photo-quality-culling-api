"""Generate a studio-grade, interactive HTML visual audit report saved to Apify Key-Value Store."""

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


def _score_bar(label: str, val: float | None) -> str:
    if isinstance(val, (int, float)):
        pct = max(0.0, min(100.0, float(val)))
        color = _score_color(pct)
        txt = f'{pct:.0f}'
    else:
        pct = 0.0
        color = '#475569'
        txt = '—'
    return (
        f'<div class="subbar">'
        f'<div class="subbar-head"><span>{html.escape(label)}</span><strong style="color:{color}">{txt}</strong></div>'
        f'<div class="subbar-track"><div class="subbar-fill" style="width:{pct}%;background:{color}"></div></div>'
        f'</div>'
    )


def build_html_report(
    items: list[dict[str, Any]],
    summary: dict[str, Any],
    thumbnails: dict[str, str] | None = None,
) -> str:
    """Build a polished, interactive, self-contained HTML audit dashboard with previews & advice."""
    thumbs = thumbnails or {}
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
        noise_score = item.get('noiseScore')
        color_score = item.get('colorScore')
        comp_score = item.get('compositionScore')
        res_score = item.get('resolutionScore')

        w = item.get('width')
        h = item.get('height')
        res_txt = f'{w}×{h} ({item.get("megapixels")} MP)' if w and h else '—'
        exp_status = html.escape(str(item.get('exposureStatus') or '—').replace('_', ' '))

        thumb_uri = thumbs.get(url)
        if thumb_uri:
            preview_html = (
                f'<div class="preview-wrap" data-full="{html.escape(thumb_uri)}" data-caption="{safe_url}">'
                f'<img class="preview-img" src="{html.escape(thumb_uri)}" alt="{safe_url}" loading="lazy" />'
                f'<div class="preview-overlay">'
                f'<span class="badge {_badge_class(verdict)}">{html.escape(verdict.upper())}</span>'
                f'<span class="score-pill" style="border-color:{_score_color(score)};color:{_score_color(score)}">'
                f'{f"{score:.1f}" if isinstance(score, (int, float)) else "ERR"} / 100</span>'
                f'</div>'
                f'<span class="zoom-hint">Click to preview</span>'
                f'</div>'
            )
        else:
            preview_html = (
                f'<div class="preview-wrap preview-empty">'
                f'<span>No preview available</span>'
                f'<div class="preview-overlay">'
                f'<span class="badge {_badge_class(verdict)}">{html.escape(verdict.upper())}</span>'
                f'</div>'
                f'</div>'
            )

        dup_badge = ''
        if item.get('duplicateGroupId'):
            gid = html.escape(str(item['duplicateGroupId']))
            if item.get('isBestInGroup'):
                dup_badge = f'<span class="dup-best">★ Best in {gid}</span>'
            else:
                dup_badge = f'<span class="dup-copy">Duplicate ({gid})</span>'

        swatches = ''.join(
            f'<span class="swatch" style="background:{html.escape(c["hex"])}" title="{html.escape(c["hex"])} ({c["percentage"]}%)"></span>'
            for c in (item.get('dominantColors') or [])
        )

        issues_html = ''.join(
            f'<span class="issue-tag">{html.escape(str(iss).replace("_", " "))}</span>'
            for iss in (item.get('issues') or [])
        ) or '<span class="ok-tag">✓ Passed all checks</span>'

        recs = item.get('recommendations') or []
        if recs:
            recs_items = ''.join(f'<li>{html.escape(str(r))}</li>' for r in recs)
            recs_html = (
                f'<div class="advice-box">'
                f'<div class="advice-title">Improvement Recommendations</div>'
                f'<ul>{recs_items}</ul>'
                f'</div>'
            )
        else:
            recs_html = ''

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

        subbars_html = (
            _score_bar('Sharpness', sharpness)
            + _score_bar('Exposure', exposure)
            + _score_bar('Noise Clean', noise_score)
            + _score_bar('Color', color_score)
            + _score_bar('Composition', comp_score)
            + _score_bar('Resolution', res_score)
        )

        error_block = ''
        if item.get('error'):
            error_block = f'<div class="err-box">{html.escape(str(item["error"]))}</div>'

        sort_score = float(score) if isinstance(score, (int, float)) else -1.0
        sort_sharp = float(sharpness) if isinstance(sharpness, (int, float)) else -1.0

        cards_html.append(
            f"""
            <article class="card" data-verdict="{html.escape(verdict)}" data-index="{idx}" data-score="{sort_score}" data-sharpness="{sort_sharp}">
              {preview_html}
              <div class="card-body">
                <div class="card-head">
                  <div class="url-wrap">
                    <span class="idx">#{idx}</span>
                    <span class="url" title="{safe_url}">{safe_url}</span>
                  </div>
                  {dup_badge}
                </div>
                <div class="subbars">{subbars_html}</div>
                <div class="specs">
                  <span><strong>Res:</strong> {res_txt}</span>
                  <span><strong>Exp:</strong> {exp_status}</span>
                  <span><strong>White BG:</strong> {item.get("whiteBackgroundPct", "—")}%</span>
                  <span><strong>Tone:</strong> {html.escape(str(item.get("colorTemperature") or "—"))}</span>
                </div>
                <div class="meta-row">
                  <div class="swatches">{swatches}</div>
                  <div class="exif">{exif_line}</div>
                </div>
                <div class="issues">{issues_html}</div>
                {recs_html}
                {error_block}
              </div>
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
      --bg: #070c18; --surface: #0f172a; --surface2: #111c33; --border: #1e293b;
      --text: #f1f5f9; --muted: #94a3b8; --accent: #10b981;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg); color: var(--text); padding: 28px 20px 72px;
    }}
    .wrap {{ max-width: 1220px; margin: 0 auto; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 22px; }}
    .brand h1 {{ margin: 0; font-size: 24px; letter-spacing: -0.02em; }}
    .brand p {{ margin: 4px 0 0; font-size: 13px; color: var(--muted); }}
    .mode-pill {{ background: #0f2942; color: #38bdf8; border: 1px solid #1d4ed8; padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 700; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-bottom: 20px; }}
    .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 14px 16px; }}
    .kpi label {{ display: block; font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted); margin-bottom: 4px; }}
    .kpi strong {{ font-size: 26px; font-weight: 800; }}
    .toolbar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }}
    .filters {{ display: flex; gap: 8px; flex-wrap: wrap; }}
    .filters button {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 14px; border-radius: 9px; cursor: pointer; font-size: 13px; font-weight: 600;
      transition: background 0.15s ease;
    }}
    .filters button.active {{ background: var(--accent); color: #052e16; border-color: var(--accent); }}
    .sort-select {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 12px; border-radius: 9px; font-size: 13px; font-weight: 600;
    }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(360px, 1fr)); gap: 18px; }}
    .card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 16px;
      overflow: hidden; display: flex; flex-direction: column;
      box-shadow: 0 10px 25px rgba(0, 0, 0, 0.25);
    }}
    .preview-wrap {{
      position: relative; width: 100%; aspect-ratio: 16 / 10; background: #020617;
      overflow: hidden; cursor: zoom-in;
    }}
    .preview-empty {{ display: flex; align-items: center; justify-content: center; color: var(--muted); font-size: 13px; cursor: default; }}
    .preview-img {{ width: 100%; height: 100%; object-fit: cover; display: block; transition: transform 0.25s ease; }}
    .preview-wrap:hover .preview-img {{ transform: scale(1.03); }}
    .preview-overlay {{
      position: absolute; top: 10px; left: 10px; right: 10px;
      display: flex; justify-content: space-between; align-items: center; pointer-events: none;
    }}
    .zoom-hint {{
      position: absolute; bottom: 8px; right: 10px; font-size: 11px; color: #e2e8f0;
      background: rgba(2, 6, 23, 0.72); padding: 3px 8px; border-radius: 6px; opacity: 0; transition: opacity 0.2s;
    }}
    .preview-wrap:hover .zoom-hint {{ opacity: 1; }}
    .score-pill {{
      background: rgba(7, 12, 24, 0.85); border: 1.5px solid #10b981;
      padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 800; backdrop-filter: blur(4px);
    }}
    .badge {{ padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 800; letter-spacing: 0.04em; }}
    .badge-keep {{ background: rgba(6, 78, 59, 0.92); color: #34d399; }}
    .badge-review {{ background: rgba(69, 26, 3, 0.92); color: #fbbf24; }}
    .badge-reject {{ background: rgba(69, 10, 10, 0.92); color: #f87171; }}
    .card-body {{ padding: 16px; display: flex; flex-direction: column; gap: 12px; flex: 1; }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .url-wrap {{ display: flex; align-items: center; gap: 6px; min-width: 0; }}
    .idx {{ color: var(--muted); font-size: 12px; font-weight: 700; }}
    .url {{ font-size: 13px; font-weight: 600; color: #e2e8f0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .dup-best {{ background: #1e3a8a; color: #93c5fd; padding: 3px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; flex-shrink: 0; }}
    .dup-copy {{ background: #334155; color: #cbd5e1; padding: 3px 8px; border-radius: 999px; font-size: 11px; flex-shrink: 0; }}
    .subbars {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 8px 12px; background: var(--surface2); padding: 11px 12px; border-radius: 10px; border: 1px solid var(--border); }}
    .subbar-head {{ display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 4px; color: var(--muted); }}
    .subbar-track {{ height: 6px; background: #1e293b; border-radius: 999px; overflow: hidden; }}
    .subbar-fill {{ height: 100%; border-radius: 999px; }}
    .specs {{ display: flex; flex-wrap: wrap; gap: 8px 14px; font-size: 12px; color: var(--muted); }}
    .specs strong {{ color: #cbd5e1; }}
    .meta-row {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }}
    .swatches {{ display: flex; gap: 5px; }}
    .swatch {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid rgba(255,255,255,0.22); display: inline-block; }}
    .exif {{ font-size: 11px; color: var(--muted); }}
    .issues {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .issue-tag {{ background: #3f1d2e; color: #fda4af; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; }}
    .ok-tag {{ background: #064e3b; color: #6ee7b7; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; }}
    .advice-box {{
      background: rgba(15, 23, 42, 0.9); border: 1px solid #1e293b; border-left: 3px solid #38bdf8;
      border-radius: 8px; padding: 10px 12px; margin-top: auto;
    }}
    .advice-title {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #38bdf8; font-weight: 700; margin-bottom: 6px; }}
    .advice-box ul {{ margin: 0; padding-left: 16px; display: flex; flex-direction: column; gap: 4px; font-size: 12px; line-height: 1.45; color: #cbd5e1; }}
    .err-box {{ background: #450a0a; color: #fecaca; font-size: 12px; padding: 8px 10px; border-radius: 8px; }}
    .hidden {{ display: none !important; }}
    .modal {{
      position: fixed; inset: 0; background: rgba(2, 6, 23, 0.88);
      display: none; align-items: center; justify-content: center; flex-direction: column;
      gap: 12px; padding: 24px; z-index: 1000; cursor: zoom-out;
    }}
    .modal.open {{ display: flex; }}
    .modal img {{ max-width: 92vw; max-height: 82vh; border-radius: 12px; box-shadow: 0 20px 50px rgba(0,0,0,0.6); }}
    .modal p {{ margin: 0; font-size: 13px; color: #cbd5e1; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="brand">
        <h1>Photo Quality &amp; Culling Audit Report</h1>
        <p>Automated sharpness, exposure, noise, color, composition, resolution &amp; burst duplicate audit</p>
      </div>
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
    <div class="toolbar">
      <nav class="filters">
        <button class="active" data-filter="all">All ({len(items)})</button>
        <button data-filter="keep">Keep ({kept})</button>
        <button data-filter="review">Review ({review})</button>
        <button data-filter="reject">Reject ({rejected})</button>
      </nav>
      <select class="sort-select" id="sortSelect">
        <option value="index">Sort: Original Order</option>
        <option value="score-desc">Sort: Highest Score</option>
        <option value="score-asc">Sort: Lowest Score</option>
        <option value="sharp-desc">Sort: Sharpest First</option>
      </select>
    </div>
    <main class="grid" id="cardGrid">
      {"".join(cards_html)}
    </main>
  </div>
  <div class="modal" id="lightbox">
    <img id="lightboxImg" src="" alt="" />
    <p id="lightboxCaption"></p>
  </div>
  <script>
    const grid = document.getElementById('cardGrid');
    const cards = Array.from(grid.querySelectorAll('.card'));

    document.querySelectorAll('.filters button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const f = btn.dataset.filter;
        cards.forEach(c => {{
          c.classList.toggle('hidden', f !== 'all' && c.dataset.verdict !== f);
        }});
      }});
    }});

    document.getElementById('sortSelect').addEventListener('change', (e) => {{
      const mode = e.target.value;
      const sorted = [...cards].sort((a, b) => {{
        if (mode === 'score-desc') return parseFloat(b.dataset.score) - parseFloat(a.dataset.score);
        if (mode === 'score-asc') return parseFloat(a.dataset.score) - parseFloat(b.dataset.score);
        if (mode === 'sharp-desc') return parseFloat(b.dataset.sharpness) - parseFloat(a.dataset.sharpness);
        return parseInt(a.dataset.index, 10) - parseInt(b.dataset.index, 10);
      }});
      sorted.forEach(c => grid.appendChild(c));
    }});

    const modal = document.getElementById('lightbox');
    const modalImg = document.getElementById('lightboxImg');
    const modalCap = document.getElementById('lightboxCaption');
    document.querySelectorAll('.preview-wrap[data-full]').forEach(el => {{
      el.addEventListener('click', () => {{
        modalImg.src = el.dataset.full;
        modalCap.textContent = el.dataset.caption || '';
        modal.classList.add('open');
      }});
    }});
    modal.addEventListener('click', () => modal.classList.remove('open'));
  </script>
</body>
</html>
"""
