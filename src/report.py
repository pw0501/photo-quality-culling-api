"""Generate a studio-grade, interactive, multi-language HTML visual audit report with color wheel."""

from __future__ import annotations

import html
import json
import math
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


def _score_bar(key: str, label: str, val: float | None) -> str:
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
        f'<div class="subbar-head"><span data-i18n="{key}">{html.escape(label)}</span><strong style="color:{color}">{txt}</strong></div>'
        f'<div class="subbar-track"><div class="subbar-fill" style="width:{pct}%;background:{color}"></div></div>'
        f'</div>'
    )


def _polar_xy(hue_deg: float, sat_pct: float, cx: float = 50.0, cy: float = 50.0, max_r: float = 38.0) -> tuple[float, float]:
    """Convert (hue 0=top clockwise, sat 0-100) to SVG (x, y) on a 100x100 wheel."""
    rad = math.radians(hue_deg - 90.0)
    r = max(6.0, min(max_r, (sat_pct / 100.0) * max_r))
    return round(cx + r * math.cos(rad), 1), round(cy + r * math.sin(rad), 1)


def _render_color_wheel_panel(item: dict[str, Any], card_idx: int) -> str:
    """Render a compact Color Wheel + multi-line Overall/Subject/Background color breakdown."""
    overall = item.get('overallColor')
    subject = item.get('subjectColor')
    bg = item.get('backgroundColor')
    wheel = item.get('colorWheel')
    if not overall or not wheel:
        return ''

    cur_x, cur_y = _polar_xy(float(wheel.get('currentHue', 0.0)), float(wheel.get('currentSaturation', 35.0)))
    tgt_x, tgt_y = _polar_xy(float(wheel.get('gradingTargetHue', 180.0)), 78.0)
    tgt_hex = html.escape(str(wheel.get('gradingTargetHex', '#38BDF8')))

    def _color_row(i18n_key: str, default_label: str, cdict: dict[str, Any] | None) -> str:
        if not cdict:
            return ''
        hx = html.escape(str(cdict.get('hex', '#808080')))
        cname = html.escape(str(cdict.get('name', 'gray')))
        return (
            f'<div class="c-row">'
            f'<span class="c-label" data-i18n="{i18n_key}">{default_label}</span>'
            f'<span class="c-val">'
            f'<span class="c-dot" style="background:{hx}"></span>'
            f'<span class="c-name" data-cname="{cname}">{cname}</span>'
            f'<code>{hx}</code>'
            f'</span>'
            f'</div>'
        )

    swatches = ''.join(
        f'<span class="swatch" style="background:{html.escape(c["hex"])}" title="{html.escape(c["hex"])} ({c["percentage"]}%)"></span>'
        for c in (item.get('dominantColors') or [])
    )

    return f"""
    <div class="color-panel">
      <div class="wheel-box">
        <div class="wheel-ring" title="Color Wheel: Solid dot = current color bias, Dashed ring = suggested grading direction">
          <svg viewBox="0 0 100 100" class="wheel-svg">
            <circle cx="50" cy="50" r="18" fill="#0b1222" opacity="0.72" />
            <line x1="{cur_x}" y1="{cur_y}" x2="{tgt_x}" y2="{tgt_y}" stroke="#f8fafc" stroke-width="1.8" stroke-dasharray="3,2.5" opacity="0.9" />
            <circle cx="{cur_x}" cy="{cur_y}" r="5.2" fill="{html.escape(str(subject.get('hex', overall.get('hex', '#fff')) if subject else overall.get('hex', '#fff')))}" stroke="#ffffff" stroke-width="2" />
            <circle cx="{tgt_x}" cy="{tgt_y}" r="5.8" fill="{tgt_hex}" stroke="#f8fafc" stroke-width="1.8" stroke-dasharray="2.5,1.5" />
          </svg>
        </div>
        <div class="wheel-legend">
          <span><i class="leg-cur"></i><span data-i18n="wheelCur">Current</span></span>
          <span><i class="leg-tgt" style="border-color:{tgt_hex}"></i><span data-i18n="wheelTgt">Target</span></span>
        </div>
      </div>
      <div class="color-lines">
        {_color_row('colOverall', 'Overall', overall)}
        {_color_row('colSubject', 'Subject', subject)}
        {_color_row('colBackground', 'Background', bg)}
        <div class="c-row">
          <span class="c-label" data-i18n="colPalette">Palette</span>
          <span class="swatches">{swatches}</span>
        </div>
        <div class="grading-tip" data-grading-idx="{card_idx}"></div>
      </div>
    </div>
    """


def build_html_report(
    items: list[dict[str, Any]],
    summary: dict[str, Any],
    thumbnails: dict[str, str] | None = None,
    default_lang: str = 'en',
) -> str:
    """Build a polished, interactive, multi-language HTML audit dashboard (EN / 繁中 / 简中 / 日本語)."""
    thumbs = thumbnails or {}
    if default_lang not in {'en', 'zh-TW', 'zh-CN', 'ja'}:
        default_lang = 'en'

    mode = html.escape(str(summary.get('mode', 'general')).upper())
    total = int(summary.get('totalRequested', len(items)))
    kept = int(summary.get('keptCount', 0))
    review = int(summary.get('reviewCount', 0))
    rejected = int(summary.get('rejectedCount', 0))
    dup_groups = int(summary.get('duplicateGroupsCount', 0))
    avg_score = summary.get('averageOverallScore')
    avg_score_txt = f'{avg_score:.1f}' if isinstance(avg_score, (int, float)) else '—'

    cards_html: list[str] = []
    client_items: list[dict[str, Any]] = []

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
        exp_status = str(item.get('exposureStatus') or '')
        tone = str(item.get('colorTemperature') or '')

        thumb_uri = thumbs.get(url)
        if thumb_uri:
            preview_html = (
                f'<div class="preview-wrap" data-full="{html.escape(thumb_uri)}" data-caption="{safe_url}">'
                f'<img class="preview-img" src="{html.escape(thumb_uri)}" alt="{safe_url}" loading="lazy" />'
                f'<div class="preview-overlay">'
                f'<span class="badge {_badge_class(verdict)}" data-verdict-badge="{html.escape(verdict)}">{html.escape(verdict.upper())}</span>'
                f'<span class="score-pill" style="border-color:{_score_color(score)};color:{_score_color(score)}">'
                f'{f"{score:.1f}" if isinstance(score, (int, float)) else "ERR"} / 100</span>'
                f'</div>'
                f'<span class="zoom-hint" data-i18n="zoomHint">Click to preview</span>'
                f'</div>'
            )
        else:
            preview_html = (
                f'<div class="preview-wrap preview-empty">'
                f'<span data-i18n="noPreview">No preview available</span>'
                f'<div class="preview-overlay">'
                f'<span class="badge {_badge_class(verdict)}" data-verdict-badge="{html.escape(verdict)}">{html.escape(verdict.upper())}</span>'
                f'</div>'
                f'</div>'
            )

        dup_badge = ''
        if item.get('duplicateGroupId'):
            gid = html.escape(str(item['duplicateGroupId']))
            if item.get('isBestInGroup'):
                dup_badge = f'<span class="dup-best" data-dup-best="{gid}">★ Best in {gid}</span>'
            else:
                dup_badge = f'<span class="dup-copy" data-dup-copy="{gid}">Duplicate ({gid})</span>'

        issues_list = [str(iss) for iss in (item.get('issues') or [])]
        issues_html = ''.join(
            f'<span class="issue-tag" data-issue="{html.escape(iss)}">{html.escape(iss.replace("_", " "))}</span>'
            for iss in issues_list
        ) or '<span class="ok-tag" data-i18n="passedAll">✓ Passed all checks</span>'

        recs = item.get('recommendations') or []
        recs_items = ''.join(f'<li>{html.escape(str(r))}</li>' for r in recs)
        recs_html = (
            f'<div class="advice-box">'
            f'<div class="advice-title" data-i18n="adviceTitle">Improvement Recommendations</div>'
            f'<ul class="advice-list" data-card-idx="{idx - 1}">{recs_items}</ul>'
            f'</div>'
        )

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
        exif_html = ' · '.join(exif_parts) if exif_parts else '<span data-i18n="noExif">No EXIF metadata</span>'

        subbars_html = (
            _score_bar('scoreSharpness', 'Sharpness', sharpness)
            + _score_bar('scoreExposure', 'Exposure', exposure)
            + _score_bar('scoreNoise', 'Noise Clean', noise_score)
            + _score_bar('scoreColor', 'Color', color_score)
            + _score_bar('scoreComposition', 'Composition', comp_score)
            + _score_bar('scoreResolution', 'Resolution', res_score)
        )

        color_panel_html = _render_color_wheel_panel(item, idx - 1)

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
                  <span><strong data-i18n="specRes">Res:</strong> {res_txt}</span>
                  <span><strong data-i18n="specExp">Exp:</strong> <span data-exp-status="{html.escape(exp_status)}">{html.escape(exp_status.replace("_", " ") or "—")}</span></span>
                  <span><strong data-i18n="specWhiteBg">White BG:</strong> {item.get("whiteBackgroundPct", "—")}%</span>
                  <span><strong data-i18n="specTone">Tone:</strong> <span data-tone="{html.escape(tone)}">{html.escape(tone or "—")}</span></span>
                </div>
                {color_panel_html}
                <div class="exif-line">{exif_html}</div>
                <div class="issues">{issues_html}</div>
                {recs_html}
                {error_block}
              </div>
            </article>
            """
        )

        client_items.append(
            {
                'status': item.get('status'),
                'issues': issues_list,
                'sharpnessScore': sharpness,
                'exposureStatus': exp_status,
                'brightnessMean': item.get('brightnessMean'),
                'highlightClipPct': item.get('highlightClipPct'),
                'shadowClipPct': item.get('shadowClipPct'),
                'contrastStd': item.get('contrastStd'),
                'noiseLevel': item.get('noiseLevel'),
                'width': w,
                'height': h,
                'whiteBackgroundPct': item.get('whiteBackgroundPct'),
                'colorScore': color_score,
                'colorTemperature': tone,
                'subjectColor': item.get('subjectColor'),
                'colorWheel': item.get('colorWheel'),
                'duplicateGroupId': item.get('duplicateGroupId'),
                'isBestInGroup': item.get('isBestInGroup'),
            }
        )

    client_payload = json.dumps(
        {
            'defaultLang': default_lang,
            'counts': {'all': len(items), 'keep': kept, 'review': review, 'reject': rejected},
            'items': client_items,
        },
        ensure_ascii=False,
    ).replace('</', '<\\/')

    return f"""<!DOCTYPE html>
<html lang="{html.escape(default_lang)}">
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
      margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang HK", "Microsoft JhengHei", "Hiragino Sans", Roboto, sans-serif;
      background: var(--bg); color: var(--text); padding: 28px 20px 72px;
    }}
    .wrap {{ max-width: 1240px; margin: 0 auto; }}
    header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; margin-bottom: 22px; }}
    .brand h1 {{ margin: 0; font-size: 24px; letter-spacing: -0.02em; }}
    .brand p {{ margin: 4px 0 0; font-size: 13px; color: var(--muted); }}
    .header-controls {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .lang-bar {{ display: inline-flex; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 3px; gap: 2px; }}
    .lang-bar button {{
      background: transparent; color: var(--muted); border: none; padding: 5px 10px;
      border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 700; transition: all 0.15s ease;
    }}
    .lang-bar button.active {{ background: #1e293b; color: #f8fafc; }}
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
    }}
    .filters button.active {{ background: var(--accent); color: #052e16; border-color: var(--accent); }}
    .sort-select {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 12px; border-radius: 9px; font-size: 13px; font-weight: 600;
    }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(380px, 1fr)); gap: 18px; }}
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
    .card-body {{ padding: 16px; display: flex; flex-direction: column; gap: 11px; flex: 1; }}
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
    .specs {{ display: flex; flex-wrap: wrap; gap: 6px 12px; font-size: 12px; color: var(--muted); }}
    .specs strong {{ color: #cbd5e1; }}
    .color-panel {{
      display: flex; gap: 12px; align-items: center; background: #0b1326;
      border: 1px solid var(--border); border-radius: 11px; padding: 10px 12px;
    }}
    .wheel-box {{ display: flex; flex-direction: column; align-items: center; gap: 5px; flex-shrink: 0; }}
    .wheel-ring {{
      width: 92px; height: 92px; border-radius: 50%; position: relative;
      background: conic-gradient(from 0deg, #ef4444, #f59e0b, #eab308, #22c55e, #06b6d4, #3b82f6, #a855f7, #ec4899, #ef4444);
      box-shadow: inset 0 0 18px rgba(0,0,0,0.45), 0 0 0 2px #1e293b;
    }}
    .wheel-svg {{ width: 100%; height: 100%; display: block; }}
    .wheel-legend {{ display: flex; gap: 8px; font-size: 10px; color: var(--muted); }}
    .wheel-legend span {{ display: inline-flex; align-items: center; gap: 3px; }}
    .leg-cur {{ width: 7px; height: 7px; border-radius: 50%; background: #fff; display: inline-block; }}
    .leg-tgt {{ width: 8px; height: 8px; border-radius: 50%; border: 1.5px dashed #38bdf8; display: inline-block; }}
    .color-lines {{ flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 5px; }}
    .c-row {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 11px; }}
    .c-label {{ color: var(--muted); font-weight: 600; }}
    .c-val {{ display: inline-flex; align-items: center; gap: 5px; color: #e2e8f0; }}
    .c-dot {{ width: 11px; height: 11px; border-radius: 3px; border: 1px solid rgba(255,255,255,0.28); display: inline-block; }}
    .c-val code {{ font-size: 10px; color: #94a3b8; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }}
    .swatches {{ display: inline-flex; gap: 4px; }}
    .swatch {{ width: 15px; height: 15px; border-radius: 4px; border: 1px solid rgba(255,255,255,0.22); display: inline-block; }}
    .grading-tip {{
      margin-top: 3px; padding-top: 5px; border-top: 1px dashed #1e293b;
      font-size: 11px; line-height: 1.4; color: #7dd3fc;
    }}
    .exif-line {{ font-size: 11px; color: var(--muted); }}
    .issues {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .issue-tag {{ background: #3f1d2e; color: #fda4af; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; }}
    .ok-tag {{ background: #064e3b; color: #6ee7b7; font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; }}
    .advice-box {{
      background: rgba(15, 23, 42, 0.9); border: 1px solid #1e293b; border-left: 3px solid #38bdf8;
      border-radius: 8px; padding: 10px 12px; margin-top: auto;
    }}
    .advice-title {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #38bdf8; font-weight: 700; margin-bottom: 6px; }}
    .advice-box ul {{ margin: 0; padding-left: 16px; display: flex; flex-direction: column; gap: 4px; font-size: 12px; line-height: 1.5; color: #cbd5e1; }}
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
        <h1 data-i18n="title">Photo Quality &amp; Culling Audit Report</h1>
        <p data-i18n="subtitle">Automated sharpness, exposure, noise, color wheel grading, composition, resolution &amp; burst duplicate audit</p>
      </div>
      <div class="header-controls">
        <div class="lang-bar" id="langBar" role="group" aria-label="Language">
          <button data-lang="en">EN</button>
          <button data-lang="zh-TW">繁中</button>
          <button data-lang="zh-CN">简中</button>
          <button data-lang="ja">日本語</button>
        </div>
        <span class="mode-pill"><span data-i18n="modeLabel">MODE</span>: {mode}</span>
      </div>
    </header>
    <section class="kpis">
      <div class="kpi"><label data-i18n="kpiTotal">Total Images</label><strong>{total}</strong></div>
      <div class="kpi"><label data-i18n="kpiKeep">Keep</label><strong style="color:#10b981">{kept}</strong></div>
      <div class="kpi"><label data-i18n="kpiReview">Review</label><strong style="color:#f59e0b">{review}</strong></div>
      <div class="kpi"><label data-i18n="kpiReject">Reject</label><strong style="color:#ef4444">{rejected}</strong></div>
      <div class="kpi"><label data-i18n="kpiDup">Duplicate Bursts</label><strong style="color:#38bdf8">{dup_groups}</strong></div>
      <div class="kpi"><label data-i18n="kpiAvg">Avg Score</label><strong>{avg_score_txt}</strong></div>
    </section>
    <div class="toolbar">
      <nav class="filters">
        <button class="active" data-filter="all">All ({len(items)})</button>
        <button data-filter="keep">Keep ({kept})</button>
        <button data-filter="review">Review ({review})</button>
        <button data-filter="reject">Reject ({rejected})</button>
      </nav>
      <select class="sort-select" id="sortSelect">
        <option value="index" data-i18n="sortOrig">Sort: Original Order</option>
        <option value="score-desc" data-i18n="sortHigh">Sort: Highest Score</option>
        <option value="score-asc" data-i18n="sortLow">Sort: Lowest Score</option>
        <option value="sharp-desc" data-i18n="sortSharp">Sort: Sharpest First</option>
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
    const REPORT_DATA = {client_payload};

    const I18N = {{
      'en': {{
        title: 'Photo Quality & Culling Audit Report',
        subtitle: 'Automated sharpness, exposure, noise, color wheel grading, composition, resolution & burst duplicate audit',
        modeLabel: 'MODE',
        kpiTotal: 'Total Images', kpiKeep: 'Keep', kpiReview: 'Review', kpiReject: 'Reject',
        kpiDup: 'Duplicate Bursts', kpiAvg: 'Avg Score',
        filterAll: 'All', filterKeep: 'Keep', filterReview: 'Review', filterReject: 'Reject',
        sortOrig: 'Sort: Original Order', sortHigh: 'Sort: Highest Score', sortLow: 'Sort: Lowest Score', sortSharp: 'Sort: Sharpest First',
        zoomHint: 'Click to preview', noPreview: 'No preview available',
        scoreSharpness: 'Sharpness', scoreExposure: 'Exposure', scoreNoise: 'Noise Clean',
        scoreColor: 'Color', scoreComposition: 'Composition', scoreResolution: 'Resolution',
        specRes: 'Res:', specExp: 'Exp:', specWhiteBg: 'White BG:', specTone: 'Tone:',
        colOverall: 'Overall', colSubject: 'Subject', colBackground: 'Background', colPalette: 'Palette',
        wheelCur: 'Current', wheelTgt: 'Target',
        noExif: 'No EXIF metadata', passedAll: '✓ Passed all checks', adviceTitle: 'Improvement Recommendations',
        verdicts: {{ keep: 'KEEP', review: 'REVIEW', reject: 'REJECT', error: 'ERROR' }},
        expMap: {{ well_exposed: 'well exposed', overexposed: 'overexposed', underexposed: 'underexposed', low_contrast: 'low contrast' }},
        toneMap: {{ warm: 'warm', neutral: 'neutral', cool: 'cool' }},
        colors: {{ red: 'Red', orange: 'Orange', yellow: 'Yellow', green: 'Green', cyan: 'Cyan', blue: 'Blue', purple: 'Purple', magenta: 'Magenta', white: 'White', gray: 'Gray', black: 'Black' }},
        issues: {{
          blurry: 'blurry', overexposed: 'overexposed', underexposed: 'underexposed', low_contrast: 'low contrast',
          high_noise: 'high noise', low_resolution: 'low resolution', non_white_background: 'non-white background',
          near_duplicate: 'near duplicate', download_or_decode_error: 'download/decode error'
        }},
        dupBest: (g) => `★ Best in ${{g}}`,
        dupCopy: (g) => `Duplicate (${{g}})`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'cool_shadows_balance') return `Grading: Warm cast — shift shadows toward ${{tgt}} (${{deg}}°) to neutralize & add depth.`;
          if (w.gradingStyle === 'warm_highlights_balance') return `Grading: Cool cast — warm highlights toward ${{tgt}} (${{deg}}°) for natural skin/product tone.`;
          if (w.gradingStyle === 'boost_vibrance') return `Grading: Muted tones — boost vibrance slightly toward ${{tgt}} (${{deg}}°) to enrich color.`;
          return `Grading: Push shadows/accents toward complementary ${{tgt}} (${{deg}}°) so the subject pops.`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['Verify the image URL is publicly accessible and points to a valid JPEG/PNG/WebP/TIFF file.'];
          const tips = [];
          if (it.issues.includes('blurry')) tips.push(`Focus is soft/blurry (sharpness ${{it.sharpnessScore}}/100). Use a faster shutter speed (>= 1/250s), tighten focus lock, or pick a sharper frame.`);
          if (it.exposureStatus === 'overexposed') tips.push(`Overexposed highlights (brightness ${{it.brightnessMean}}/255, ${{it.highlightClipPct}}% clipped white). Lower exposure by -1.0 to -1.5 EV or recover highlights in RAW.`);
          else if (it.exposureStatus === 'underexposed') tips.push(`Underexposed frame (brightness ${{it.brightnessMean}}/255, ${{it.shadowClipPct}}% crushed shadows). Lift exposure by +1.0 EV or add fill light.`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`Flat tonal contrast (std ${{it.contrastStd}}). Boost contrast/clarity or adjust black & white points in post.`);
          if (it.issues.includes('high_noise')) tips.push(`Visible sensor noise (${{it.noiseLevel}}/100). Apply denoise in post or shoot at lower ISO.`);
          if (it.issues.includes('low_resolution')) tips.push(`Resolution (${{it.width}}×${{it.height}} px) is below target. Re-export from original master or avoid heavy cropping.`);
          if (it.issues.includes('non_white_background')) tips.push(`Border is only ${{it.whiteBackgroundPct}}% pure white (target >= 85%). Shoot on a white sweep or remove background before listing.`);
          if (it.issues.includes('near_duplicate')) tips.push(`Near-duplicate in burst ${{it.duplicateGroupId}} — safe to cull and keep the ★ Best in Group shot instead.`);
          if (!tips.length) tips.push('Ready to publish — crisp focus, balanced exposure, clean noise floor, and solid framing.');
          return tips;
        }}
      }},
      'zh-TW': {{
        title: '相片質素與自動篩選審核報告',
        subtitle: '自動檢測銳利度、曝光、噪點、色輪盤調色建議、構圖、解像度及連拍重複篩選',
        modeLabel: '模式',
        kpiTotal: '總圖片數', kpiKeep: '保留', kpiReview: '待覆核', kpiReject: '淘汰',
        kpiDup: '連拍重複組', kpiAvg: '平均分',
        filterAll: '全部', filterKeep: '保留', filterReview: '待覆核', filterReject: '淘汰',
        sortOrig: '排序：原始順序', sortHigh: '排序：由高分至低分', sortLow: '排序：由低分至高分', sortSharp: '排序：最清晰優先',
        zoomHint: '點擊放大預覽', noPreview: '無預覽圖',
        scoreSharpness: '銳利度', scoreExposure: '曝光準確', scoreNoise: '噪點純淨',
        scoreColor: '色彩表現', scoreComposition: '構圖平衡', scoreResolution: '解像度',
        specRes: '解像度：', specExp: '曝光：', specWhiteBg: '白底率：', specTone: '色溫：',
        colOverall: '整體顏色', colSubject: '主體顏色', colBackground: '背景顏色', colPalette: '主要色盤',
        wheelCur: '現時偏向', wheelTgt: '建議調色',
        noExif: '無 EXIF 拍攝資訊', passedAll: '✓ 通過全部檢測', adviceTitle: '改善與篩選建議',
        verdicts: {{ keep: '保留', review: '待覆核', reject: '淘汰', error: '錯誤' }},
        expMap: {{ well_exposed: '曝光正常', overexposed: '過曝', underexposed: '欠曝', low_contrast: '低對比' }},
        toneMap: {{ warm: '偏暖', neutral: '自然', cool: '偏冷' }},
        colors: {{ red: '紅色', orange: '橙色', yellow: '黃色', green: '綠色', cyan: '青色', blue: '藍色', purple: '紫色', magenta: '洋紅', white: '白色', gray: '中性灰', black: '深黑' }},
        issues: {{
          blurry: '模糊失焦', overexposed: '高光過曝', underexposed: '畫面過暗', low_contrast: '對比偏低',
          high_noise: '噪點偏高', low_resolution: '解像度不足', non_white_background: '非純白背景',
          near_duplicate: '連拍重複', download_or_decode_error: '下載或解碼失敗'
        }},
        dupBest: (g) => `★ 同組最佳 (${{g}})`,
        dupCopy: (g) => `重複連拍 (${{g}})`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'cool_shadows_balance') return `調色建議：畫面偏暖，可將暗部微調向「${{tgt}} (${{deg}}°)」平衡色偏並增加層次。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `調色建議：畫面偏冷，可將高光微調向「${{tgt}} (${{deg}}°)」令膚色／主體更自然。`;
          if (w.gradingStyle === 'boost_vibrance') return `調色建議：色彩偏淡，可適度提升「${{tgt}} (${{deg}}°)」方向鮮豔度增強質感。`;
          return `調色建議：可將背景／陰影推向互補色「${{tgt}} (${{deg}}°)」方向，令主體更突出。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['請檢查圖片連結是否公開可讀取，並確認為有效的 JPEG/PNG/WebP/TIFF 檔案。'];
          const tips = [];
          if (it.issues.includes('blurry')) tips.push(`畫面失焦或手震模糊（銳利度 ${{it.sharpnessScore}}/100）。建議提高快門速度（>= 1/250s）、重新確認對焦點，或改選同組較清晰相片。`);
          if (it.exposureStatus === 'overexposed') tips.push(`高光過曝（平均亮度 ${{it.brightnessMean}}/255，高光溢位 ${{it.highlightClipPct}}%）。建議調低曝光補償 -1.0 至 -1.5 EV，或於 RAW 檔拉回高光。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`畫面欠曝偏暗（平均亮度 ${{it.brightnessMean}}/255，暗部死黑 ${{it.shadowClipPct}}%）。建議增加 +1.0 EV 曝光或補光。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`畫面灰平、對比度偏低（標準差 ${{it.contrastStd}}）。建議於後期調整黑白場或加強對比與清晰度。`);
          if (it.issues.includes('high_noise')) tips.push(`感測器噪點較明顯（噪點值 ${{it.noiseLevel}}/100）。建議後期降噪，或拍攝時降低 ISO 並增加進光量。`);
          if (it.issues.includes('low_resolution')) tips.push(`解像度（${{it.width}}×${{it.height}} px）低於建議標準，建議從原圖重新匯出或避免過度裁切。`);
          if (it.issues.includes('non_white_background')) tips.push(`邊緣純白比例僅 ${{it.whiteBackgroundPct}}%（電商標準 >= 85%）。建議改用白底棚拍或先做自動去背。`);
          if (it.issues.includes('near_duplicate')) tips.push(`屬於 ${{it.duplicateGroupId}} 連拍重複相片，建議直接篩走並保留標記為「★ 同組最佳」的一張。`);
          if (!tips.length) tips.push('質素優良，可直接發佈——對焦清晰、曝光均衡、噪點低且構圖穩妥。');
          return tips;
        }}
      }},
      'zh-CN': {{
        title: '照片质量与自动筛片审核报告',
        subtitle: '自动检测清晰度、曝光、噪点、色轮盘调色建议、构图、分辨率及连拍重复分组',
        modeLabel: '模式',
        kpiTotal: '总图片数', kpiKeep: '保留', kpiReview: '待复核', kpiReject: '淘汰',
        kpiDup: '连拍重复组', kpiAvg: '平均分',
        filterAll: '全部', filterKeep: '保留', filterReview: '待复核', filterReject: '淘汰',
        sortOrig: '排序：原始顺序', sortHigh: '排序：由高分到低分', sortLow: '排序：由低分到高分', sortSharp: '排序：最清晰优先',
        zoomHint: '点击放大预览', noPreview: '无预览图',
        scoreSharpness: '清晰度', scoreExposure: '曝光准确', scoreNoise: '噪点纯净',
        scoreColor: '色彩表现', scoreComposition: '构图平衡', scoreResolution: '分辨率',
        specRes: '分辨率：', specExp: '曝光：', specWhiteBg: '白底率：', specTone: '色温：',
        colOverall: '整体颜色', colSubject: '主体颜色', colBackground: '背景颜色', colPalette: '主要色盘',
        wheelCur: '当前偏向', wheelTgt: '建议调色',
        noExif: '无 EXIF 拍摄信息', passedAll: '✓ 通过全部检测', adviceTitle: '优化与筛片建议',
        verdicts: {{ keep: '保留', review: '待复核', reject: '淘汰', error: '错误' }},
        expMap: {{ well_exposed: '曝光正常', overexposed: '过曝', underexposed: '欠曝', low_contrast: '低对比' }},
        toneMap: {{ warm: '偏暖', neutral: '自然', cool: '偏冷' }},
        colors: {{ red: '红色', orange: '橙色', yellow: '黄色', green: '绿色', cyan: '青色', blue: '蓝色', purple: '紫色', magenta: '洋红', white: '白色', gray: '中性灰', black: '深黑' }},
        issues: {{
          blurry: '模糊失焦', overexposed: '高光过曝', underexposed: '画面过暗', low_contrast: '对比偏低',
          high_noise: '噪点偏高', low_resolution: '分辨率不足', non_white_background: '非纯白背景',
          near_duplicate: '连拍重复', download_or_decode_error: '下载或解码失败'
        }},
        dupBest: (g) => `★ 同组最佳 (${{g}})`,
        dupCopy: (g) => `重复连拍 (${{g}})`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'cool_shadows_balance') return `调色建议：画面偏暖，可将暗部微调向「${{tgt}} (${{deg}}°)」平衡色偏并增加层次。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `调色建议：画面偏冷，可将高光微调向「${{tgt}} (${{deg}}°)」令肤色/主体更自然。`;
          if (w.gradingStyle === 'boost_vibrance') return `调色建议：色彩偏淡，可适度提升「${{tgt}} (${{deg}}°)」方向鲜艳度增强质感。`;
          return `调色建议：可将背景/阴影推向互补色「${{tgt}} (${{deg}}°)」方向，让主体更突出。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['请检查图片链接是否公开可访问，并确认为有效的 JPEG/PNG/WebP/TIFF 文件。'];
          const tips = [];
          if (it.issues.includes('blurry')) tips.push(`画面失焦或手抖模糊（清晰度 ${{it.sharpnessScore}}/100）。建议提高快门速度（>= 1/250s）或改选同组更清晰照片。`);
          if (it.exposureStatus === 'overexposed') tips.push(`高光过曝（平均亮度 ${{it.brightnessMean}}/255，高光溢出 ${{it.highlightClipPct}}%）。建议降低曝光补偿 -1.0 至 -1.5 EV 或后期拉回高光。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`画面欠曝偏暗（平均亮度 ${{it.brightnessMean}}/255，暗部死黑 ${{it.shadowClipPct}}%）。建议增加 +1.0 EV 曝光或补光。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`画面偏灰、对比度较低（标准差 ${{it.contrastStd}}）。建议后期调整黑白场并适当增强对比度。`);
          if (it.issues.includes('high_noise')) tips.push(`噪点较明显（噪点值 ${{it.noiseLevel}}/100）。建议后期降噪，或拍摄时降低 ISO。`);
          if (it.issues.includes('low_resolution')) tips.push(`分辨率（${{it.width}}×${{it.height}} px）低于建议标准，请从原图重新导出。`);
          if (it.issues.includes('non_white_background')) tips.push(`边缘纯白比例仅 ${{it.whiteBackgroundPct}}%（电商标准 >= 85%）。建议白底棚拍或先执行自动抠图。`);
          if (it.issues.includes('near_duplicate')) tips.push(`属于 ${{it.duplicateGroupId}} 连拍重复照片，建议直接剔除并保留“★ 同组最佳”的一张。`);
          if (!tips.length) tips.push('画质优秀，可直接发布——对焦清晰、曝光均衡、噪点低且构图稳定。');
          return tips;
        }}
      }},
      'ja': {{
        title: '写真品質・自動セレクト監査レポート',
        subtitle: 'シャープネス・露出・ノイズ・カラーホイール調色提案・構図・解像度・連写重複を自動判定',
        modeLabel: 'モード',
        kpiTotal: '総枚数', kpiKeep: '採用', kpiReview: '要確認', kpiReject: '不採用',
        kpiDup: '重複グループ', kpiAvg: '平均スコア',
        filterAll: 'すべて', filterKeep: '採用', filterReview: '要確認', filterReject: '不採用',
        sortOrig: '並び替え：元の順', sortHigh: '並び替え：スコア高い順', sortLow: '並び替え：スコア低い順', sortSharp: '並び替え：シャープ順',
        zoomHint: 'クリックで拡大', noPreview: 'プレビューなし',
        scoreSharpness: 'シャープネス', scoreExposure: '露出バランス', scoreNoise: 'ノイズ耐性',
        scoreColor: '色彩', scoreComposition: '構図', scoreResolution: '解像度',
        specRes: '解像度:', specExp: '露出:', specWhiteBg: '白背景率:', specTone: '色温度:',
        colOverall: '全体の色', colSubject: '被写体の色', colBackground: '背景の色', colPalette: '主要パレット',
        wheelCur: '現在の傾向', wheelTgt: '推奨方向',
        noExif: 'EXIF情報なし', passedAll: '✓ 全チェック合格', adviceTitle: '改善アドバイス',
        verdicts: {{ keep: '採用', review: '要確認', reject: '不採用', error: 'エラー' }},
        expMap: {{ well_exposed: '適正露出', overexposed: '露出オーバー', underexposed: '露出アンダー', low_contrast: '低コントラスト' }},
        toneMap: {{ warm: '暖色系', neutral: 'ニュートラル', cool: '寒色系' }},
        colors: {{ red: '赤', orange: 'オレンジ', yellow: '黄', green: '緑', cyan: 'シアン', blue: '青', purple: '紫', magenta: 'マゼンタ', white: '白', gray: 'グレー', black: '黒' }},
        issues: {{
          blurry: 'ピンボケ・ブレ', overexposed: '白飛び', underexposed: '露出不足', low_contrast: 'コントラスト不足',
          high_noise: 'ノイズ多め', low_resolution: '解像度不足', non_white_background: '非白背景',
          near_duplicate: '連写重複', download_or_decode_error: '取得/読込エラー'
        }},
        dupBest: (g) => `★ ベストショット (${{g}})`,
        dupCopy: (g) => `重複 (${{g}})`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'cool_shadows_balance') return `調色提案：暖色寄りです。シャドウを「${{tgt}} (${{deg}}°)」方向へ少し寄せると引き締まります。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `調色提案：寒色寄りです。ハイライトを「${{tgt}} (${{deg}}°)」方向へ温めると自然になります。`;
          if (w.gradingStyle === 'boost_vibrance') return `調色提案：彩度が控えめです。「${{tgt}} (${{deg}}°)」方向へ自然な彩度を足すと映えます。`;
          return `調色提案：背景やシャドウを補色の「${{tgt}} (${{deg}}°)」方向へ寄せると被写体が際立ちます。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['画像URLが公開アクセス可能で、有効なJPEG/PNG/WebP/TIFFであることを確認してください。'];
          const tips = [];
          if (it.issues.includes('blurry')) tips.push(`ピントが甘い／ブレています（シャープネス ${{it.sharpnessScore}}/100）。シャッター速度を1/250秒以上に上げるか、より鮮明なカットを選んでください。`);
          if (it.exposureStatus === 'overexposed') tips.push(`露出オーバーです（平均輝度 ${{it.brightnessMean}}/255、白飛び ${{it.highlightClipPct}}%）。露出補正を -1.0〜-1.5 EV 下げるかRAWでハイライトを復元してください。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`露出アンダーです（平均輝度 ${{it.brightnessMean}}/255、黒潰れ ${{it.shadowClipPct}}%）。露出を +1.0 EV 上げるか補助光を追加してください。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`コントラストが低めです（標準偏差 ${{it.contrastStd}}）。現像時に白黒レベルや明瞭度を調整してください。`);
          if (it.issues.includes('high_noise')) tips.push(`ノイズが目立ちます（ノイズ値 ${{it.noiseLevel}}/100）。ノイズ除去を適用するか低ISOで撮影してください。`);
          if (it.issues.includes('low_resolution')) tips.push(`解像度（${{it.width}}×${{it.height}} px）が基準未満です。元データから再書き出ししてください。`);
          if (it.issues.includes('non_white_background')) tips.push(`外周の白背景率が ${{it.whiteBackgroundPct}}% です（EC基準 >= 85%）。白背景撮影または背景切り抜きを行ってください。`);
          if (it.issues.includes('near_duplicate')) tips.push(`連写グループ ${{it.duplicateGroupId}} の重複カットです。「★ ベストショット」を残して間引き可能です。`);
          if (!tips.length) tips.push('公開に十分な品質です——シャープなピント、適正露出、低ノイズで安定した仕上がりです。');
          return tips;
        }}
      }}
    }};

    function applyLang(lang) {{
      const t = I18N[lang] || I18N['en'];
      document.documentElement.lang = lang;
      document.title = t.title;
      try {{ localStorage.setItem('pq_report_lang', lang); }} catch (_) {{}}

      document.querySelectorAll('#langBar button').forEach(b => b.classList.toggle('active', b.dataset.lang === lang));
      document.querySelectorAll('[data-i18n]').forEach(el => {{
        const k = el.dataset.i18n;
        if (t[k]) el.textContent = t[k];
      }});

      const c = REPORT_DATA.counts;
      const filterLabels = {{ all: `${{t.filterAll}} (${{c.all}})`, keep: `${{t.filterKeep}} (${{c.keep}})`, review: `${{t.filterReview}} (${{c.review}})`, reject: `${{t.filterReject}} (${{c.reject}})` }};
      document.querySelectorAll('.filters button').forEach(b => {{
        if (filterLabels[b.dataset.filter]) b.textContent = filterLabels[b.dataset.filter];
      }});

      document.querySelectorAll('[data-verdict-badge]').forEach(el => {{
        const v = el.dataset.verdictBadge;
        el.textContent = t.verdicts[v] || v.toUpperCase();
      }});
      document.querySelectorAll('[data-exp-status]').forEach(el => {{
        const s = el.dataset.expStatus;
        el.textContent = t.expMap[s] || (s ? s.replace('_', ' ') : '—');
      }});
      document.querySelectorAll('[data-tone]').forEach(el => {{
        const tn = el.dataset.tone;
        el.textContent = t.toneMap[tn] || tn || '—';
      }});
      document.querySelectorAll('[data-cname]').forEach(el => {{
        const cn = el.dataset.cname;
        el.textContent = (t.colors && t.colors[cn]) || cn;
      }});
      document.querySelectorAll('[data-issue]').forEach(el => {{
        const iss = el.dataset.issue;
        el.textContent = t.issues[iss] || iss.replace('_', ' ');
      }});
      document.querySelectorAll('[data-dup-best]').forEach(el => {{
        el.textContent = t.dupBest(el.dataset.dupBest);
      }});
      document.querySelectorAll('[data-dup-copy]').forEach(el => {{
        el.textContent = t.dupCopy(el.dataset.dupCopy);
      }});
      document.querySelectorAll('[data-grading-idx]').forEach(el => {{
        const it = REPORT_DATA.items[parseInt(el.dataset.gradingIdx, 10)];
        if (it && t.gradingTip) el.textContent = t.gradingTip(it, t.colors || {{}});
      }});
      document.querySelectorAll('.advice-list').forEach(ul => {{
        const it = REPORT_DATA.items[parseInt(ul.dataset.cardIdx, 10)];
        if (!it) return;
        ul.innerHTML = '';
        t.advice(it).forEach(msg => {{
          const li = document.createElement('li');
          li.textContent = msg;
          ul.appendChild(li);
        }});
      }});
    }}

    const grid = document.getElementById('cardGrid');
    const cards = Array.from(grid.querySelectorAll('.card'));

    document.querySelectorAll('#langBar button').forEach(btn => {{
      btn.addEventListener('click', () => applyLang(btn.dataset.lang));
    }});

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

    let initialLang = REPORT_DATA.defaultLang || 'en';
    try {{
      const saved = localStorage.getItem('pq_report_lang');
      if (saved && I18N[saved]) initialLang = saved;
    }} catch (_) {{}}
    applyLang(initialLang);
  </script>
</body>
</html>
"""
