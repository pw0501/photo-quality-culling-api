"""Generate a flagship Darkroom Studio multi-language HTML visual audit report."""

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


def _score_gradient(score: float | None) -> str:
    if score is None:
        return 'linear-gradient(90deg,#475569,#64748b)'
    if score >= 75:
        return 'linear-gradient(90deg,#059669,#34d399)'
    if score >= 50:
        return 'linear-gradient(90deg,#d97706,#fbbf24)'
    return 'linear-gradient(90deg,#dc2626,#f87171)'


def _score_bar(key: str, label: str, val: float | None) -> str:
    if isinstance(val, (int, float)):
        pct = max(0.0, min(100.0, float(val)))
        color = _score_color(pct)
        grad = _score_gradient(pct)
        txt = f'{pct:.0f}'
    else:
        pct = 0.0
        color = '#475569'
        grad = _score_gradient(None)
        txt = '—'
    return (
        f'<div class="subbar">'
        f'<div class="subbar-head"><span data-i18n="{key}">{html.escape(label)}</span>'
        f'<strong style="color:{color}">{txt}</strong></div>'
        f'<div class="subbar-track"><div class="subbar-fill" style="width:{pct}%;background:{grad}"></div></div>'
        f'</div>'
    )


def _render_score_ring(score: float | None, grade: str | None) -> str:
    """Render a compact circular SVG score gauge for the top-right photo overlay."""
    if not isinstance(score, (int, float)):
        return '<div class="ring-pill"><span class="ring-err">ERR</span></div>'
    pct = max(0.0, min(100.0, float(score)))
    color = _score_color(pct)
    r = 15.5
    circ = 2.0 * math.pi * r
    dash = round((pct / 100.0) * circ, 2)
    g_txt = html.escape(str(grade or ''))
    return (
        f'<div class="ring-pill">'
        f'<svg viewBox="0 0 38 38" class="ring-svg">'
        f'<circle cx="19" cy="19" r="{r}" fill="none" stroke="rgba(255,255,255,0.14)" stroke-width="3.2" />'
        f'<circle cx="19" cy="19" r="{r}" fill="none" stroke="{color}" stroke-width="3.2" '
        f'stroke-linecap="round" stroke-dasharray="{dash} {circ:.2f}" transform="rotate(-90 19 19)" />'
        f'<text x="19" y="22.5" text-anchor="middle" fill="#f8fafc" font-size="10.5" font-weight="800">{pct:.0f}</text>'
        f'</svg>'
        f'<div class="ring-meta">'
        f'<span class="ring-grade" style="color:{color}">{g_txt}</span>'
        f'<span class="ring-sub">{pct:.1f}</span>'
        f'</div>'
        f'</div>'
    )


def _hist_poly_points(bins: list[int] | None, width: float = 160.0, height: float = 42.0) -> tuple[str, str]:
    """Return SVG (area_points, polyline_points) for a 24-bin normalized histogram."""
    if not bins:
        return '', ''
    n = len(bins)
    step = width / max(1, n - 1)
    pts: list[str] = []
    for i, val in enumerate(bins):
        x = round(i * step, 1)
        y = round(height - (max(0.0, min(100.0, float(val))) / 100.0) * (height - 4.0) - 1.0, 1)
        pts.append(f'{x},{y}')
    line_str = ' '.join(pts)
    area_str = f'0,{height} ' + line_str + f' {width},{height}'
    return area_str, line_str


def _render_histogram_panel(item: dict[str, Any]) -> str:
    hist = item.get('histogram')
    if not hist or not isinstance(hist, dict):
        return ''
    r_area, _ = _hist_poly_points(hist.get('r'))
    g_area, _ = _hist_poly_points(hist.get('g'))
    b_area, _ = _hist_poly_points(hist.get('b'))
    l_area, l_line = _hist_poly_points(hist.get('luma'))

    exp_status = str(item.get('exposureStatus') or '')
    hi_clip = item.get('highlightClipPct', 0.0)
    lo_clip = item.get('shadowClipPct', 0.0)
    kelvin = item.get('kelvinEstimate')
    tone = str(item.get('colorTemperature') or '')
    white_bg = item.get('whiteBackgroundPct', 0.0)

    kelvin_txt = f'{kelvin}K' if kelvin else '—'

    return f"""
    <div class="hist-panel">
      <div class="hist-box" title="RGB &amp; Luminance Histogram (Shadows → Midtones → Highlights)">
        <svg viewBox="0 0 160 42" preserveAspectRatio="none" class="hist-svg">
          <line x1="40" y1="0" x2="40" y2="42" stroke="#1e293b" stroke-width="0.8" />
          <line x1="80" y1="0" x2="80" y2="42" stroke="#1e293b" stroke-width="0.8" />
          <line x1="120" y1="0" x2="120" y2="42" stroke="#1e293b" stroke-width="0.8" />
          <polygon points="{r_area}" fill="rgba(239,68,68,0.24)" />
          <polygon points="{g_area}" fill="rgba(16,185,129,0.24)" />
          <polygon points="{b_area}" fill="rgba(59,130,246,0.28)" />
          <polygon points="{l_area}" fill="rgba(248,250,252,0.14)" />
          <polyline points="{l_line}" fill="none" stroke="#e2e8f0" stroke-width="1.3" />
        </svg>
        <div class="hist-axis"><span>S</span><span data-i18n="histLabel">HISTOGRAM</span><span>H</span></div>
      </div>
      <div class="tele-grid">
        <div class="tele-chip">
          <label data-i18n="specExp">Exposure</label>
          <strong data-exp-status="{html.escape(exp_status)}">{html.escape(exp_status.replace("_", " ") or "—")}</strong>
        </div>
        <div class="tele-chip">
          <label data-i18n="specClip">Hi / Lo Clip</label>
          <strong>{hi_clip}% / {lo_clip}%</strong>
        </div>
        <div class="tele-chip">
          <label data-i18n="specTone">WB / Tone</label>
          <strong>{kelvin_txt} · <span data-tone="{html.escape(tone)}">{html.escape(tone or "—")}</span></strong>
        </div>
        <div class="tele-chip">
          <label data-i18n="specWhiteBg">White BG</label>
          <strong>{white_bg}%</strong>
        </div>
      </div>
    </div>
    """


def _polar_xy(hue_deg: float, sat_pct: float, cx: float = 50.0, cy: float = 50.0, max_r: float = 39.0) -> tuple[float, float]:
    rad = math.radians(hue_deg - 90.0)
    r = max(5.0, min(max_r, (sat_pct / 100.0) * max_r))
    return round(cx + r * math.cos(rad), 1), round(cy + r * math.sin(rad), 1)


def _render_color_wheel_panel(item: dict[str, Any], card_idx: int) -> str:
    """Render a precision 360° Color Harmony Wheel + 4-layer Subject/BG/Accent/Overall breakdown."""
    overall = item.get('overallColor')
    subject = item.get('subjectColor')
    bg = item.get('backgroundColor')
    accent = item.get('accentColor')
    wheel = item.get('colorWheel')
    if not overall or not wheel:
        return ''

    sx, sy = _polar_xy(float(wheel.get('subjectHue', wheel.get('currentHue', 0.0))), float(wheel.get('subjectSaturation', 45.0)))
    bx, by = _polar_xy(float(wheel.get('backgroundHue', 0.0)), float(wheel.get('backgroundSaturation', 25.0)))
    tx, ty = _polar_xy(float(wheel.get('gradingTargetHue', 180.0)), 80.0)
    tgt_hex = html.escape(str(wheel.get('gradingTargetHex', '#38BDF8')))
    subj_hex = html.escape(str((subject or overall).get('hex', '#FFFFFF')))
    bg_hex = html.escape(str((bg or overall).get('hex', '#94A3B8')))
    harmony = html.escape(str(wheel.get('harmony') or item.get('colorHarmony') or 'complementary'))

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
            f'<code class="copy-hex" data-hex="{hx}" title="Click to copy {hx}">{hx}</code>'
            f'</span>'
            f'</div>'
        )

    dom_colors = item.get('dominantColors') or []
    spectrum_segments = ''.join(
        f'<span class="spec-seg copy-hex" data-hex="{html.escape(c["hex"])}" '
        f'style="width:{max(6.0, float(c["percentage"]))}%;background:{html.escape(c["hex"])}" '
        f'title="{html.escape(c["hex"])} ({c["percentage"]}%) — click to copy"></span>'
        for c in dom_colors
    )

    return f"""
    <div class="color-panel">
      <div class="wheel-col">
        <div class="wheel-ring" title="360° Color Wheel: S = Subject, B = Background, Dashed Circle = Grading Target">
          <svg viewBox="0 0 100 100" class="wheel-svg">
            <circle cx="50" cy="50" r="26" fill="none" stroke="rgba(255,255,255,0.16)" stroke-width="0.7" stroke-dasharray="2,2" />
            <circle cx="50" cy="50" r="13" fill="rgba(7,12,24,0.62)" stroke="rgba(255,255,255,0.14)" stroke-width="0.7" />
            <line x1="50" y1="3" x2="50" y2="9" stroke="rgba(255,255,255,0.45)" stroke-width="1" />
            <line x1="97" y1="50" x2="91" y2="50" stroke="rgba(255,255,255,0.45)" stroke-width="1" />
            <line x1="50" y1="97" x2="50" y2="91" stroke="rgba(255,255,255,0.45)" stroke-width="1" />
            <line x1="3" y1="50" x2="9" y2="50" stroke="rgba(255,255,255,0.45)" stroke-width="1" />
            <line x1="{sx}" y1="{sy}" x2="{tx}" y2="{ty}" stroke="#f8fafc" stroke-width="1.6" stroke-dasharray="3,2.2" opacity="0.92" />
            <circle cx="{bx}" cy="{by}" r="4.2" fill="{bg_hex}" stroke="#cbd5e1" stroke-width="1.4" />
            <circle cx="{sx}" cy="{sy}" r="5.6" fill="{subj_hex}" stroke="#ffffff" stroke-width="2" />
            <circle cx="{tx}" cy="{ty}" r="5.8" fill="{tgt_hex}" stroke="#ffffff" stroke-width="1.7" stroke-dasharray="2.4,1.4" />
          </svg>
        </div>
        <span class="harmony-pill" data-harmony="{harmony}">{harmony.replace("_", " ")}</span>
        <div class="wheel-legend">
          <span><i class="leg-cur"></i><span data-i18n="wheelSubj">Subj</span></span>
          <span><i class="leg-bg"></i><span data-i18n="wheelBg">BG</span></span>
          <span><i class="leg-tgt" style="border-color:{tgt_hex}"></i><span data-i18n="wheelTgt">Grade</span></span>
        </div>
      </div>
      <div class="color-lines">
        {_color_row('colSubject', 'Subject', subject)}
        {_color_row('colBackground', 'Background', bg)}
        {_color_row('colAccent', 'Accent', accent)}
        {_color_row('colOverall', 'Overall', overall)}
        <div class="spectrum-wrap">
          <div class="spectrum-bar">{spectrum_segments}</div>
        </div>
        <div class="grading-tip" data-grading-idx="{card_idx}"></div>
      </div>
    </div>
    """


def _render_recipe_chips(recipe: dict[str, Any] | None) -> str:
    if not recipe or not isinstance(recipe, dict):
        return ''
    chips: list[str] = []
    ev = recipe.get('exposureEv', 0)
    if isinstance(ev, (int, float)) and abs(ev) >= 0.2:
        chips.append(f'<span class="r-chip">EV {ev:+.1f}</span>')
    hi = recipe.get('highlights', 0)
    if isinstance(hi, (int, float)) and hi != 0:
        chips.append(f'<span class="r-chip">Hi {int(hi):+d}</span>')
    sh = recipe.get('shadows', 0)
    if isinstance(sh, (int, float)) and sh != 0:
        chips.append(f'<span class="r-chip">Sh {int(sh):+d}</span>')
    ct = recipe.get('contrast', 0)
    if isinstance(ct, (int, float)) and ct != 0:
        chips.append(f'<span class="r-chip">Contrast {int(ct):+d}</span>')
    dn = recipe.get('denoise', 0)
    if isinstance(dn, (int, float)) and dn >= 10:
        chips.append(f'<span class="r-chip">Denoise {int(dn)}%</span>')
    vb = recipe.get('vibrance', 0)
    if isinstance(vb, (int, float)) and vb != 0:
        chips.append(f'<span class="r-chip">Vibrance {int(vb):+d}</span>')
    hue = recipe.get('splitToneHue')
    shex = html.escape(str(recipe.get('splitToneHex') or '#38BDF8'))
    if hue is not None:
        chips.append(
            f'<span class="r-chip"><i class="r-dot" style="background:{shex}"></i>Split-Tone {int(hue)}°</span>'
        )
    if not chips:
        return ''
    return f'<div class="recipe-bar"><span class="recipe-lbl" data-i18n="recipeLbl">LR Recipe:</span>{"".join(chips)}</div>'


def build_html_report(
    items: list[dict[str, Any]],
    summary: dict[str, Any],
    thumbnails: dict[str, str] | None = None,
    default_lang: str = 'en',
) -> str:
    """Build a flagship Darkroom Studio multi-language HTML audit dashboard (EN / 繁中 / 简中 / 日本語)."""
    thumbs = thumbnails or {}
    if default_lang not in {'en', 'zh-TW', 'zh-CN', 'ja'}:
        default_lang = 'en'

    mode = html.escape(str(summary.get('mode', 'general')).upper())
    total = summary.get('analyzedCount', sum(i.get('verdict') in ('keep', 'review', 'reject') for i in items))
    errors = summary.get('errorCount', sum(i.get('verdict') == 'error' for i in items))
    sources = summary.get('inputSourceCount', len(items))
    partial_notice = ''
    if summary.get('partial'):
        partial_notice = '<p role="alert" style="color:#fbbf24">Partial run · 部分結果 · 部分结果 · 一部の結果 — see SUMMARY</p>'
    kept = int(summary.get('keptCount', 0))
    review = int(summary.get('reviewCount', 0))
    rejected = int(summary.get('rejectedCount', 0))
    dup_groups = int(summary.get('duplicateGroupsCount', 0))
    avg_score = summary.get('averageOverallScore')
    avg_score_txt = f'{avg_score:.1f}' if isinstance(avg_score, (int, float)) else '—'

    if isinstance(avg_score, (int, float)):
        batch_grade = 'A+' if avg_score >= 90 else ('A' if avg_score >= 80 else ('B' if avg_score >= 68 else ('C' if avg_score >= 50 else 'D')))
    else:
        batch_grade = '—'

    denom = max(1, total)
    keep_pct = round(kept / denom * 100.0, 1)
    rev_pct = round(review / denom * 100.0, 1)
    rej_pct = round(rejected / denom * 100.0, 1)
    def percent(value):
        return f'{value}%' if total else 'N/A'

    cards_html: list[str] = []
    client_items: list[dict[str, Any]] = []

    for idx, item in enumerate(items, start=1):
        url = str(item.get('url', ''))
        safe_url = html.escape(url)
        short_name = html.escape(url.rsplit('/', 1)[-1] if '/' in url else url)
        if item.get('sku'):
            label = ' / '.join(str(v) for v in (item['sku'], item.get('variantId')) if v)
            if item.get('productRank'):
                label += f" · #{item['productRank']}"
            short_name = html.escape(label) + ' · ' + short_name
        verdict = str(item.get('verdict', 'error'))
        score = item.get('overallScore')
        grade = str(item.get('qualityGrade') or '')
        sharpness = item.get('sharpnessScore')
        exposure = item.get('exposureScore')
        noise_score = item.get('noiseScore')
        color_score = item.get('colorScore')
        comp_score = item.get('compositionScore')
        res_score = item.get('resolutionScore')

        w = item.get('width')
        h = item.get('height')
        res_badge = f'{w}×{h}' if w and h else '—'
        exp_status = str(item.get('exposureStatus') or '')
        tone = str(item.get('colorTemperature') or '')
        focus_diag = str(item.get('focusDiagnosis') or 'acceptable_focus')

        exif_parts: list[str] = []
        if item.get('cameraModel'):
            exif_parts.append(html.escape(str(item['cameraModel'])))
        if item.get('lensModel'):
            exif_parts.append(html.escape(str(item['lensModel'])))
        if item.get('focalLengthMm'):
            exif_parts.append(f'{item["focalLengthMm"]:g}mm')
        if item.get('fNumber'):
            exif_parts.append(f'f/{item["fNumber"]:g}')
        if item.get('shutterSpeed'):
            exif_parts.append(html.escape(str(item['shutterSpeed'])))
        if item.get('iso'):
            exif_parts.append(f'ISO {item["iso"]}')
        exif_hud = ' · '.join(exif_parts) if exif_parts else '<span data-i18n="noExif">No EXIF</span>'

        dup_badge = ''
        is_dup_card = '1' if item.get('duplicateGroupId') else '0'
        if item.get('duplicateGroupId'):
            gid = html.escape(str(item['duplicateGroupId']))
            sim = item.get('duplicateSimilarityPct')
            if item.get('isBestInGroup'):
                dup_badge = f'<span class="dup-best" data-dup-best="{gid}">★ Best · {gid}</span>'
            else:
                sim_str = f' {sim:.0f}%' if isinstance(sim, (int, float)) else ''
                dup_badge = f'<span class="dup-copy" data-dup-copy="{gid}" data-sim="{html.escape(sim_str)}">Dup · {gid}{sim_str}</span>'

        ring_html = _render_score_ring(score if isinstance(score, (int, float)) else None, grade)

        thumb_uri = thumbs.get(url)
        if thumb_uri:
            preview_html = (
                f'<div class="preview-wrap" data-lb-idx="{idx - 1}">'
                f'<img class="preview-img" src="{html.escape(thumb_uri)}" alt="{safe_url}" loading="lazy" />'
                f'<div class="preview-top">'
                f'<div class="top-left-pills">'
                f'<span class="badge {_badge_class(verdict)}" data-verdict-badge="{html.escape(verdict)}">{html.escape(verdict.upper())}</span>'
                f'{dup_badge}'
                f'</div>'
                f'{ring_html}'
                f'</div>'
                f'<div class="preview-hud">'
                f'<span class="hud-exif">{exif_hud}</span>'
                f'<span class="hud-res">{res_badge}</span>'
                f'</div>'
                f'</div>'
            )
        else:
            preview_html = (
                f'<div class="preview-wrap preview-empty">'
                f'<span data-i18n="noPreview">No preview available</span>'
                f'<div class="preview-top">'
                f'<span class="badge {_badge_class(verdict)}" data-verdict-badge="{html.escape(verdict)}">{html.escape(verdict.upper())}</span>'
                f'{ring_html}'
                f'</div>'
                f'</div>'
            )

        issues_list = [str(iss) for iss in (item.get('issues') or [])]
        critical = {'download_or_decode_error', 'blurry', 'overexposed', 'underexposed'}
        issues_html = ''.join(
            f'<span class="issue-tag {"critical" if iss in critical else "advisory"}" data-issue="{html.escape(iss)}">{html.escape(iss.replace("_", " "))}</span>'
            for iss in issues_list
        ) or '<span class="ok-tag" data-i18n="passedAll">✓ Passed all checks</span>'

        if item.get('backgroundInfo'):
            issues_html += '<span class="issue-tag info" data-issue="background_info">Background info</span>'

        subbars_html = (
            _score_bar('scoreSharpness', 'Sharpness', sharpness)
            + _score_bar('scoreExposure', 'Exposure', exposure)
            + _score_bar('scoreNoise', 'Noise Clean', noise_score)
            + _score_bar('scoreColor', 'Color', color_score)
            + _score_bar('scoreComposition', 'Composition', comp_score)
            + _score_bar('scoreResolution', 'Resolution', res_score)
        )

        hist_html = _render_histogram_panel(item)
        color_panel_html = _render_color_wheel_panel(item, idx - 1)
        recipe_html = _render_recipe_chips(item.get('lightroomRecipe'))

        recs = item.get('recommendations') or []
        recs_items = ''.join(f'<li>{html.escape(str(r))}</li>' for r in recs)
        recs_html = (
            f'<div class="advice-box">'
            f'<div class="advice-head">'
            f'<span class="advice-title" data-i18n="adviceTitle">Studio Diagnostics &amp; Advice</span>'
            f'<span class="focus-chip" data-focus-idx="{idx - 1}"></span>'
            f'</div>'
            f'{recipe_html}'
            f'<ul class="advice-list" data-card-idx="{idx - 1}">{recs_items}</ul>'
            f'</div>'
        )

        error_block = ''
        if item.get('error'):
            error_block = f'<div class="err-box">{html.escape(str(item["error"]))}</div>'

        sort_score = float(score) if isinstance(score, (int, float)) else -1.0
        sort_sharp = float(sharpness) if isinstance(sharpness, (int, float)) else -1.0
        sort_exp = float(exposure) if isinstance(exposure, (int, float)) else -1.0
        search_blob = html.escape(
            f'{item.get("sku") or ""} {item.get("variantId") or ""} '
            f'{url} {item.get("cameraMake") or ""} {item.get("cameraModel") or ""} '
            f'{item.get("lensModel") or ""} {" ".join(issues_list)} {verdict} {grade}'.lower()
        )

        labels = []
        if item.get('productFillPct') is not None:
            labels.append(f"Span {item['productFillPct']}% · Area {item['subjectAreaPct']}% · Box {item['subjectBoxPct']}%")
        if item.get('isExactDuplicate'):
            labels.append('SHA-256 match')
        details = f'<div class="tele-chip">{html.escape(" · ".join(labels))}</div>' if labels else ''
        cards_html.append(
            f"""
            <article class="card verdict-border-{html.escape(verdict)}" data-verdict="{html.escape(verdict)}" data-dup="{is_dup_card}" data-index="{idx}" data-score="{sort_score}" data-sharpness="{sort_sharp}" data-exposure="{sort_exp}" data-search="{search_blob}">
              {preview_html}
              <div class="card-body">
                <div class="card-head">
                  <div class="url-wrap">
                    <span class="idx">#{idx}</span>
                    <span class="url" title="{safe_url}">{short_name}</span>
                  </div>
                  <div class="head-actions">
                    <button class="icon-btn copy-url" data-url="{safe_url}" title="Copy URL">⧉</button>
                  </div>
                </div>
                {details}
                <div class="issues">{issues_html}</div>
                <div class="subbars">{subbars_html}</div>
                {hist_html}
                {color_panel_html}
                {recs_html}
                {error_block}
              </div>
            </article>
            """
        )

        client_items.append(
            {
                'productRank': item.get('productRank'),
                'sku': item.get('sku'),
                'variantId': item.get('variantId'),
                'url': url,
                'shortName': url.rsplit('/', 1)[-1] if '/' in url else url,
                'productFillPct': item.get('productFillPct'),
                'subjectAreaPct': item.get('subjectAreaPct'),
                'subjectBoxPct': item.get('subjectBoxPct'),
                'minWhiteBackgroundPct': item.get('minWhiteBackgroundPct', 85),
                'isExactDuplicate': item.get('isExactDuplicate', False),
                'sha256': item.get('sha256'),
                'status': item.get('status'),
                'verdict': verdict,
                'overallScore': score,
                'qualityGrade': grade,
                'issues': issues_list,
                'sharpnessScore': sharpness,
                'subjectSharpness': item.get('subjectSharpness'),
                'backgroundSharpness': item.get('backgroundSharpness'),
                'bokehRatio': item.get('bokehRatio'),
                'focusDiagnosis': focus_diag,
                'exposureScore': exposure,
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
                'kelvinEstimate': item.get('kelvinEstimate'),
                'colorHarmony': item.get('colorHarmony'),
                'subjectColor': item.get('subjectColor'),
                'colorWheel': item.get('colorWheel'),
                'lightroomRecipe': item.get('lightroomRecipe'),
                'duplicateGroupId': item.get('duplicateGroupId'),
                'duplicateSimilarityPct': item.get('duplicateSimilarityPct'),
                'isBestInGroup': item.get('isBestInGroup'),
                'cameraModel': item.get('cameraModel'),
                'lensModel': item.get('lensModel'),
                'focalLengthMm': item.get('focalLengthMm'),
                'fNumber': item.get('fNumber'),
                'shutterSpeed': item.get('shutterSpeed'),
                'iso': item.get('iso'),
            }
        )

    client_payload = json.dumps(
        {
            'defaultLang': default_lang,
            'counts': {
                'all': len(items),
                'keep': kept,
                'review': review,
                'reject': rejected,
                'dup': sum(1 for it in items if it.get('duplicateGroupId')),
            },
            'keepUrls': summary.get('keepUrls') or [],
            'items': client_items,
        },
        ensure_ascii=False,
    ).replace('</', '<\\/')

    # Release per-card strings and the metadata list before building the full report.
    del client_items
    card_source = ''.join(cards_html)
    del cards_html
    return f"""<!DOCTYPE html>
<html lang="{html.escape(default_lang)}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Photo Quality &amp; Culling Studio Report</title>
  <style>
    :root {{
      --bg: #050811;
      --surface: rgba(15, 23, 42, 0.88);
      --surface2: rgba(17, 28, 50, 0.85);
      --surface3: #090f1f;
      --border: rgba(51, 65, 85, 0.55);
      --border-hi: rgba(148, 163, 184, 0.25);
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #10b981;
      --cyan: #38bdf8;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "PingFang HK", "Microsoft JhengHei", "Hiragino Sans", sans-serif;
      background:
        radial-gradient(ellipse 85% 40% at 50% -8%, rgba(16, 185, 129, 0.14), rgba(56, 189, 248, 0.06) 55%, transparent 80%),
        var(--bg);
      color: var(--text);
      padding: 26px 22px 80px;
      font-variant-numeric: tabular-nums;
      min-height: 100vh;
    }}
    .wrap {{ max-width: 1280px; margin: 0 auto; }}
    header {{
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center;
      gap: 16px; margin-bottom: 20px; padding-bottom: 18px; border-bottom: 1px solid var(--border);
    }}
    .brand-row {{ display: flex; align-items: center; gap: 14px; }}
    .brand-logo {{
      width: 44px; height: 44px; border-radius: 12px;
      background: linear-gradient(135deg, rgba(16,185,129,0.2), rgba(6,182,212,0.18));
      border: 1px solid rgba(16,185,129,0.45);
      display: flex; align-items: center; justify-content: center; flex-shrink: 0;
      box-shadow: 0 8px 24px rgba(16, 185, 129, 0.18);
    }}
    .brand h1 {{ margin: 0; font-size: 22px; font-weight: 800; letter-spacing: -0.02em; display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .grade-chip {{
      font-size: 11px; font-weight: 800; padding: 3px 9px; border-radius: 999px;
      background: rgba(16, 185, 129, 0.15); color: #34d399; border: 1px solid rgba(16, 185, 129, 0.35);
    }}
    .brand p {{ margin: 4px 0 0; font-size: 13px; color: var(--muted); }}
    .header-controls {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
    .action-btn {{
      background: rgba(30, 41, 59, 0.75); color: #e2e8f0; border: 1px solid var(--border);
      padding: 6px 12px; border-radius: 9px; font-size: 12px; font-weight: 600; cursor: pointer;
      transition: all 0.15s ease;
    }}
    .action-btn:hover {{ border-color: var(--cyan); color: #fff; background: rgba(30, 41, 59, 1); }}
    .lang-bar {{ display: inline-flex; background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 3px; gap: 2px; }}
    .lang-bar button {{
      background: transparent; color: var(--muted); border: none; padding: 5px 10px;
      border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 700; transition: all 0.15s ease;
    }}
    .lang-bar button.active {{ background: linear-gradient(135deg, #10b981, #06b6d4); color: #042f2e; }}
    .mode-pill {{ background: rgba(15, 41, 66, 0.8); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35); padding: 5px 12px; border-radius: 999px; font-size: 11px; font-weight: 800; letter-spacing: 0.04em; }}

    .dist-wrap {{ margin-bottom: 16px; background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 10px 14px; }}
    .dist-head {{ display: flex; justify-content: space-between; font-size: 11px; color: var(--muted); margin-bottom: 6px; font-weight: 600; }}
    .dist-bar {{ display: flex; height: 8px; border-radius: 999px; overflow: hidden; background: #1e293b; gap: 2px; }}
    .dist-keep {{ background: linear-gradient(90deg, #059669, #34d399); }}
    .dist-rev {{ background: linear-gradient(90deg, #d97706, #fbbf24); }}
    .dist-rej {{ background: linear-gradient(90deg, #dc2626, #f87171); }}

    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 12px; margin-bottom: 20px; }}
    .kpi {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
      padding: 14px 16px; position: relative; overflow: hidden; backdrop-filter: blur(8px);
    }}
    .kpi::before {{ content: ""; position: absolute; top: 0; left: 0; right: 0; height: 2px; background: var(--kpi-color, #334155); opacity: 0.85; }}
    .kpi label {{ display: block; font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted); margin-bottom: 5px; font-weight: 600; }}
    .kpi-row {{ display: flex; align-items: baseline; justify-content: space-between; gap: 8px; }}
    .kpi strong {{ font-size: 27px; font-weight: 800; letter-spacing: -0.02em; }}
    .kpi small {{ font-size: 11px; color: var(--muted); font-weight: 600; }}

    .toolbar {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-bottom: 20px; }}
    .filters {{ display: flex; gap: 7px; flex-wrap: wrap; }}
    .filters button {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 14px; border-radius: 999px; cursor: pointer; font-size: 12.5px; font-weight: 700;
      transition: all 0.15s ease;
    }}
    .filters button:hover {{ border-color: var(--border-hi); }}
    .filters button.active {{ background: var(--accent); color: #052e16; border-color: var(--accent); box-shadow: 0 4px 14px rgba(16, 185, 129, 0.28); }}
    .right-tools {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
    .search-input {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 13px; border-radius: 10px; font-size: 12.5px; min-width: 210px; outline: none;
    }}
    .search-input:focus {{ border-color: var(--cyan); }}
    .sort-select {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
      padding: 7px 12px; border-radius: 10px; font-size: 12.5px; font-weight: 600; outline: none;
    }}

    .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(390px, 1fr)); gap: 20px; align-items: start; }}
    .card {{
      background: var(--surface); border: 1px solid var(--border); border-radius: 18px;
      overflow: hidden; display: flex; flex-direction: column;
      box-shadow: 0 14px 34px rgba(0, 0, 0, 0.35);
      transition: transform 0.2s ease, border-color 0.2s ease;
      backdrop-filter: blur(10px);
    }}
    .card:hover {{ transform: translateY(-3px); border-color: var(--border-hi); }}
    .verdict-border-keep {{ border-top: 2px solid rgba(16, 185, 129, 0.65); }}
    .verdict-border-review {{ border-top: 2px solid rgba(245, 158, 11, 0.65); }}
    .verdict-border-reject {{ border-top: 2px solid rgba(239, 68, 68, 0.65); }}

    .preview-wrap {{
      position: relative; width: 100%; aspect-ratio: 16 / 10; background: #020617;
      overflow: hidden; cursor: zoom-in;
    }}
    .preview-empty {{ display: flex; align-items: center; justify-content: center; color: var(--muted); font-size: 13px; cursor: default; }}
    .preview-img {{ width: 100%; height: 100%; object-fit: cover; display: block; transition: transform 0.35s cubic-bezier(0.16, 1, 0.3, 1); }}
    .preview-wrap:hover .preview-img {{ transform: scale(1.04); }}
    .preview-top {{
      position: absolute; top: 10px; left: 10px; right: 10px;
      display: flex; justify-content: space-between; align-items: flex-start; pointer-events: none;
    }}
    .top-left-pills {{ display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }}
    .badge {{
      padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 800; letter-spacing: 0.05em;
      backdrop-filter: blur(8px); box-shadow: 0 4px 12px rgba(0,0,0,0.3);
    }}
    .badge-keep {{ background: rgba(6, 78, 59, 0.9); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35); }}
    .badge-review {{ background: rgba(69, 26, 3, 0.9); color: #fbbf24; border: 1px solid rgba(251, 191, 36, 0.35); }}
    .badge-reject {{ background: rgba(69, 10, 10, 0.9); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.35); }}
    .dup-best {{
      background: rgba(30, 58, 138, 0.88); color: #93c5fd; border: 1px solid rgba(147, 197, 253, 0.35);
      padding: 4px 9px; border-radius: 999px; font-size: 10.5px; font-weight: 700; backdrop-filter: blur(8px);
    }}
    .dup-copy {{
      background: rgba(30, 41, 59, 0.88); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.3);
      padding: 4px 9px; border-radius: 999px; font-size: 10.5px; font-weight: 600; backdrop-filter: blur(8px);
    }}
    .ring-pill {{
      display: flex; align-items: center; gap: 6px;
      background: rgba(5, 8, 17, 0.82); border: 1px solid rgba(255,255,255,0.14);
      padding: 4px 9px 4px 5px; border-radius: 999px; backdrop-filter: blur(8px);
      box-shadow: 0 6px 16px rgba(0,0,0,0.4);
    }}
    .ring-svg {{ width: 34px; height: 34px; display: block; }}
    .ring-meta {{ display: flex; flex-direction: column; line-height: 1.05; }}
    .ring-grade {{ font-size: 12px; font-weight: 900; }}
    .ring-sub {{ font-size: 9.5px; color: var(--muted); font-weight: 600; }}
    .ring-err {{ font-size: 11px; font-weight: 800; color: #f87171; padding: 4px 6px; }}

    .preview-hud {{
      position: absolute; bottom: 0; left: 0; right: 0;
      padding: 18px 12px 8px;
      background: linear-gradient(to top, rgba(3, 7, 18, 0.92), rgba(3, 7, 18, 0.45) 65%, transparent);
      display: flex; justify-content: space-between; align-items: center; gap: 8px; pointer-events: none;
    }}
    .hud-exif {{ font-size: 11px; color: #e2e8f0; font-weight: 500; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .hud-res {{
      font-size: 10.5px; color: #cbd5e1; background: rgba(15, 23, 42, 0.78);
      border: 1px solid rgba(255,255,255,0.14); padding: 2px 7px; border-radius: 6px; flex-shrink: 0;
    }}

    .card-body {{ padding: 15px 16px 16px; display: flex; flex-direction: column; gap: 11px; }}
    .card-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
    .url-wrap {{ display: flex; align-items: center; gap: 7px; min-width: 0; }}
    .idx {{
      color: var(--cyan); background: rgba(56, 189, 248, 0.12); padding: 2px 7px;
      border-radius: 6px; font-size: 11px; font-weight: 800; flex-shrink: 0;
    }}
    .url {{ font-size: 13.5px; font-weight: 700; color: #f1f5f9; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .icon-btn {{
      background: rgba(30, 41, 59, 0.6); color: var(--muted); border: 1px solid var(--border);
      width: 26px; height: 26px; border-radius: 7px; cursor: pointer; font-size: 12px;
      display: inline-flex; align-items: center; justify-content: center; transition: all 0.15s;
    }}
    .icon-btn:hover {{ color: #fff; border-color: var(--cyan); }}

    .issues {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .issue-tag.advisory {{ color:#fcd34d; background:#422c11; border-color:#92400e; }}
    .issue-tag.info {{ color:#93c5fd; background:#172d50; border-color:#285493; }}
    .issue-tag {{ background: rgba(159, 18, 57, 0.28); border: 1px solid rgba(251, 113, 133, 0.32); color: #fda4af; font-size: 11px; font-weight: 700; padding: 2.5px 9px; border-radius: 999px; }}
    .ok-tag {{ background: rgba(6, 78, 59, 0.38); border: 1px solid rgba(52, 211, 153, 0.32); color: #6ee7b7; font-size: 11px; font-weight: 700; padding: 2.5px 9px; border-radius: 999px; }}

    .subbars {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px 12px; background: var(--surface2); padding: 11px 12px; border-radius: 12px; border: 1px solid var(--border); }}
    .subbar-head {{ display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 4px; color: var(--muted); font-weight: 600; }}
    .subbar-track {{ height: 5.5px; background: #090f1f; border-radius: 999px; overflow: hidden; }}
    .subbar-fill {{ height: 100%; border-radius: 999px; }}

    .hist-panel {{
      display: grid; grid-template-columns: 155px 1fr; gap: 10px; align-items: stretch;
      background: var(--surface3); border: 1px solid var(--border); border-radius: 12px; padding: 9px 11px;
    }}
    .hist-box {{ display: flex; flex-direction: column; justify-content: space-between; }}
    .hist-svg {{ width: 100%; height: 42px; display: block; border-bottom: 1px solid #1e293b; }}
    .hist-axis {{ display: flex; justify-content: space-between; font-size: 9px; color: #64748b; font-weight: 700; letter-spacing: 0.06em; margin-top: 3px; }}
    .tele-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 6px 10px; }}
    .tele-chip {{ display: flex; flex-direction: column; justify-content: center; }}
    .tele-chip label {{ font-size: 9.5px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em; font-weight: 700; }}
    .tele-chip strong {{ font-size: 11.5px; color: #e2e8f0; font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}

    .color-panel {{
      display: flex; gap: 13px; align-items: center; background: var(--surface3);
      border: 1px solid var(--border); border-radius: 12px; padding: 11px 12px;
    }}
    .wheel-col {{ display: flex; flex-direction: column; align-items: center; gap: 5px; flex-shrink: 0; width: 102px; }}
    .wheel-ring {{
      width: 94px; height: 94px; border-radius: 50%; position: relative;
      background: conic-gradient(from 0deg, #ef4444, #f97316, #eab308, #22c55e, #06b6d4, #3b82f6, #8b5cf6, #ec4899, #ef4444);
      box-shadow: inset 0 0 20px rgba(0,0,0,0.48), 0 0 0 2px #1e293b;
    }}
    .wheel-svg {{ width: 100%; height: 100%; display: block; }}
    .harmony-pill {{
      font-size: 9.5px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.04em;
      color: #a5f3fc; background: rgba(8, 51, 68, 0.75); border: 1px solid rgba(34, 211, 238, 0.28);
      padding: 2px 7px; border-radius: 999px; text-align: center;
    }}
    .wheel-legend {{ display: flex; gap: 6px; font-size: 9.5px; color: var(--muted); }}
    .wheel-legend span {{ display: inline-flex; align-items: center; gap: 3px; }}
    .leg-cur {{ width: 7px; height: 7px; border-radius: 50%; background: #fff; display: inline-block; }}
    .leg-bg {{ width: 6px; height: 6px; border-radius: 50%; background: #94a3b8; border: 1px solid #cbd5e1; display: inline-block; }}
    .leg-tgt {{ width: 7px; height: 7px; border-radius: 50%; border: 1.5px dashed #38bdf8; display: inline-block; }}

    .color-lines {{ flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4.5px; }}
    .c-row {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; font-size: 11px; }}
    .c-label {{ color: var(--muted); font-weight: 600; }}
    .c-val {{ display: inline-flex; align-items: center; gap: 5px; color: #f1f5f9; font-weight: 600; }}
    .c-dot {{ width: 12px; height: 12px; border-radius: 3.5px; border: 1px solid rgba(255,255,255,0.3); display: inline-block; box-shadow: 0 1px 3px rgba(0,0,0,0.4); }}
    .copy-hex {{
      font-size: 10px; color: #94a3b8; background: rgba(30,41,59,0.55); padding: 1px 5px;
      border-radius: 4px; cursor: pointer; font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      transition: color 0.15s, background 0.15s;
    }}
    .copy-hex:hover {{ color: #fff; background: rgba(56,189,248,0.25); }}
    .spectrum-wrap {{ margin-top: 3px; }}
    .spectrum-bar {{ display: flex; height: 9px; border-radius: 5px; overflow: hidden; border: 1px solid rgba(255,255,255,0.16); cursor: pointer; }}
    .spec-seg {{ height: 100%; display: block; transition: opacity 0.15s; }}
    .spec-seg:hover {{ opacity: 0.82; }}
    .grading-tip {{
      margin-top: 3px; padding-top: 5px; border-top: 1px dashed #1e293b;
      font-size: 11px; line-height: 1.42; color: #7dd3fc; font-weight: 500;
    }}

    .advice-box {{
      background: linear-gradient(180deg, rgba(15, 23, 42, 0.95), rgba(11, 18, 34, 0.95));
      border: 1px solid var(--border); border-left: 3px solid var(--cyan);
      border-radius: 11px; padding: 10px 12px; display: flex; flex-direction: column; gap: 7px;
    }}
    .advice-head {{ display: flex; justify-content: space-between; align-items: center; gap: 6px; flex-wrap: wrap; }}
    .advice-title {{ font-size: 10.5px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--cyan); font-weight: 800; }}
    .focus-chip {{ font-size: 10px; font-weight: 700; color: #cbd5e1; background: rgba(30,41,59,0.75); padding: 2px 7px; border-radius: 999px; }}
    .recipe-bar {{ display: flex; align-items: center; gap: 5px; flex-wrap: wrap; }}
    .recipe-lbl {{ font-size: 10px; color: var(--muted); font-weight: 700; margin-right: 2px; }}
    .r-chip {{
      font-size: 10px; font-weight: 700; color: #e2e8f0; background: rgba(30, 41, 59, 0.9);
      border: 1px solid rgba(148, 163, 184, 0.22); padding: 2px 6.5px; border-radius: 5px;
      display: inline-flex; align-items: center; gap: 4px;
    }}
    .r-dot {{ width: 7px; height: 7px; border-radius: 50%; display: inline-block; }}
    .advice-box ul {{ margin: 0; padding-left: 16px; display: flex; flex-direction: column; gap: 4.5px; font-size: 12px; line-height: 1.48; color: #cbd5e1; }}

    .err-box {{ background: #450a0a; color: #fecaca; font-size: 12px; padding: 8px 10px; border-radius: 8px; }}
    .hidden {{ display: none !important; }}

    .toast {{
      position: fixed; bottom: 22px; right: 22px; background: #10b981; color: #042f2e;
      padding: 9px 16px; border-radius: 10px; font-size: 12.5px; font-weight: 800;
      box-shadow: 0 10px 25px rgba(0,0,0,0.45); opacity: 0; transform: translateY(10px);
      pointer-events: none; transition: all 0.2s ease; z-index: 2000;
    }}
    .toast.show {{ opacity: 1; transform: translateY(0); }}

    .modal {{
      position: fixed; inset: 0; background: rgba(3, 6, 15, 0.92); backdrop-filter: blur(10px);
      display: none; align-items: center; justify-content: center; flex-direction: column;
      gap: 14px; padding: 24px; z-index: 1000;
    }}
    .modal.open {{ display: flex; }}
    .lb-top {{ display: flex; justify-content: space-between; align-items: center; width: min(980px, 92vw); color: #e2e8f0; font-size: 13px; font-weight: 700; }}
    .lb-stage {{ display: flex; align-items: center; gap: 14px; }}
    .lb-nav {{
      background: rgba(30,41,59,0.8); color: #fff; border: 1px solid var(--border);
      width: 40px; height: 40px; border-radius: 50%; font-size: 18px; cursor: pointer;
    }}
    .lb-nav:hover {{ background: var(--accent); color: #052e16; }}
    .modal img {{ max-width: 80vw; max-height: 76vh; border-radius: 14px; box-shadow: 0 24px 60px rgba(0,0,0,0.7); border: 1px solid var(--border); }}
    .lb-meta {{ font-size: 12px; color: var(--muted); text-align: center; }}

    @media (max-width: 600px) {{
      .grid {{ grid-template-columns: 1fr; }}
      .hist-panel {{ grid-template-columns: 1fr; }}
      .subbars {{ grid-template-columns: repeat(2, 1fr); }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="brand-row">
        <div class="brand-logo" aria-hidden="true">
          <svg width="26" height="26" viewBox="0 0 28 28" fill="none">
            <circle cx="14" cy="14" r="11" stroke="#10b981" stroke-width="2.2" />
            <circle cx="14" cy="14" r="7.2" stroke="#38bdf8" stroke-width="1.2" stroke-dasharray="3 2" />
            <path d="M10.2 14.3L12.8 16.9L18.2 11.4" stroke="#34d399" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </div>
        <div class="brand">
          <h1>
            <span data-i18n="title">Photo Quality &amp; Culling Studio</span>
            <span class="grade-chip"><span data-i18n="batchGrade">GRADE</span> {batch_grade}</span>
          </h1>
          <p data-i18n="subtitle">Saliency focus, RGB histogram, 360° color harmony wheel, Lightroom recipes &amp; burst duplicate culling</p>
        </div>
      </div>
      <div class="header-controls">
        <button class="action-btn" id="copyKeepBtn" data-i18n="btnCopyKeep">Copy Keep URLs</button>
        <button class="action-btn" id="exportCsvBtn" data-i18n="btnExportCsv">Export CSV</button>
        <div class="lang-bar" id="langBar" role="group" aria-label="Language">
          <button data-lang="en">EN</button>
          <button data-lang="zh-TW">繁中</button>
          <button data-lang="zh-CN">简中</button>
          <button data-lang="ja">日本語</button>
        </div>
        <span class="mode-pill"><span data-i18n="modeLabel">MODE</span>: {mode}</span>
      </div>
    </header>
    {partial_notice}

    <div class="dist-wrap">
      <div class="dist-head">
        <span data-i18n="distTitle">Batch Quality Distribution</span>
        <span><b style="color:#34d399">{percent(keep_pct)}</b> Keep · <b style="color:#fbbf24">{percent(rev_pct)}</b> Review · <b style="color:#f87171">{percent(rej_pct)}</b> Reject</span>
      </div>
      <div class="dist-bar">
        <div class="dist-keep" style="width:{keep_pct}%"></div>
        <div class="dist-rev" style="width:{rev_pct}%"></div>
        <div class="dist-rej" style="width:{rej_pct}%"></div>
      </div>
    </div>

    <p style="color:#cbd5e1" id="processingCounts">Inputs / 輸入 {sources} · Analyzed / 已分析 {total} · Errors / 讀取失敗 {errors}</p>
    <section class="kpis">
      <div class="kpi" style="--kpi-color:#38bdf8">
        <label data-i18n="kpiTotal">Total Audited</label>
        <div class="kpi-row"><strong>{total}</strong><small>{mode}</small></div>
      </div>
      <div class="kpi" style="--kpi-color:#10b981">
        <label data-i18n="kpiKeep">Keep (Publish)</label>
        <div class="kpi-row"><strong style="color:#10b981">{kept}</strong><small>{percent(keep_pct)}</small></div>
      </div>
      <div class="kpi" style="--kpi-color:#f59e0b">
        <label data-i18n="kpiReview">Review</label>
        <div class="kpi-row"><strong style="color:#f59e0b">{review}</strong><small>{percent(rev_pct)}</small></div>
      </div>
      <div class="kpi" style="--kpi-color:#ef4444">
        <label data-i18n="kpiReject">Reject (Cull)</label>
        <div class="kpi-row"><strong style="color:#ef4444">{rejected}</strong><small>{percent(rej_pct)}</small></div>
      </div>
      <div class="kpi" style="--kpi-color:#818cf8">
        <label data-i18n="kpiDup">Burst Clusters</label>
        <div class="kpi-row"><strong style="color:#818cf8">{dup_groups}</strong><small data-i18n="dHashSub">64-bit dHash</small></div>
      </div>
      <div class="kpi" style="--kpi-color:#34d399">
        <label data-i18n="kpiAvg">Avg Quality</label>
        <div class="kpi-row"><strong>{avg_score_txt}</strong><small>{batch_grade}</small></div>
      </div>
    </section>

    <div class="toolbar">
      <nav class="filters">
        <button class="active" data-filter="all">All ({len(items)})</button>
        <button data-filter="keep">Keep ({kept})</button>
        <button data-filter="review">Review ({review})</button>
        <button data-filter="reject">Reject ({rejected})</button>
        <button data-filter="error">Errors / 錯誤 ({sum(i.get("verdict") == "error" for i in items)})</button>
        <button data-filter="dup">★ Bursts</button>
      </nav>
      <div class="right-tools">
        <input type="search" id="searchInput" class="search-input" placeholder="Search filename, camera, issue..." />
        <select class="sort-select" id="sortSelect">
          <option value="index" data-i18n="sortOrig">Sort: Original Order</option>
          <option value="score-desc" data-i18n="sortHigh">Sort: Highest Score</option>
          <option value="score-asc" data-i18n="sortLow">Sort: Lowest Score</option>
          <option value="sharp-desc" data-i18n="sortSharp">Sort: Sharpest First</option>
          <option value="exp-desc" data-i18n="sortExp">Sort: Best Exposure</option>
        </select>
      </div>
    </div>

    <nav class="header-controls" aria-label="Pages" style="margin:1rem 0">
      <button class="action-btn" id="prevPage" aria-label="Previous page">←</button>
      <output id="pageStatus" aria-live="polite"></output>
      <button class="action-btn" id="nextPage" aria-label="Next page">→</button>
      <select id="pageSize" aria-label="Photos per page">
        <option>12</option><option selected>24</option><option>48</option>
      </select>
    </nav>
    <main class="grid" id="cardGrid"></main>
    <template id="cardSource">{card_source}</template>
  </div>

  <div class="toast" id="toast">Copied!</div>

  <div class="modal" id="lightbox">
    <div class="lb-top">
      <span id="lightboxCaption"></span>
      <button class="action-btn" id="lbCloseBtn">✕ ESC</button>
    </div>
    <div class="lb-stage">
      <button class="lb-nav" id="lbPrev" aria-label="Previous">‹</button>
      <img id="lightboxImg" src="" alt="" />
      <button class="lb-nav" id="lbNext" aria-label="Next">›</button>
    </div>
    <div class="lb-meta" id="lightboxMeta"></div>
  </div>

  <script>
    const REPORT_DATA = {client_payload};

    const I18N = {{
      'en': {{
        title: 'Photo Quality & Culling Studio',
        subtitle: 'Saliency focus, RGB histogram, 360° color harmony wheel, Lightroom recipes & burst duplicate culling',
        batchGrade: 'GRADE', modeLabel: 'MODE', distTitle: 'Batch Quality Distribution',
        btnCopyKeep: 'Copy Keep URLs', btnExportCsv: 'Export CSV',
        kpiTotal: 'Total Audited', kpiKeep: 'Keep (Publish)', kpiReview: 'Review', kpiReject: 'Reject (Cull)',
        kpiDup: 'Burst Clusters', kpiAvg: 'Avg Quality', dHashSub: '64-bit dHash',
        filterAll: 'All', filterKeep: 'Keep', filterReview: 'Review', filterReject: 'Reject', filterDup: '★ Bursts',
        searchPlaceholder: 'Search filename, camera, issue...',
        sortOrig: 'Sort: Original Order', sortHigh: 'Sort: Highest Score', sortLow: 'Sort: Lowest Score',
        sortSharp: 'Sort: Sharpest First', sortExp: 'Sort: Best Exposure',
        noPreview: 'No preview available', noExif: 'No EXIF', histLabel: 'HISTOGRAM',
        scoreSharpness: 'Sharpness', scoreExposure: 'Exposure', scoreNoise: 'Noise Clean',
        scoreColor: 'Color', scoreComposition: 'Composition', scoreResolution: 'Resolution',
        specExp: 'Exposure', specClip: 'Hi / Lo Clip', specWhiteBg: 'White BG', specTone: 'WB / Tone',
        colSubject: 'Subject', colBackground: 'Background', colAccent: 'Accent', colOverall: 'Overall',
        wheelSubj: 'Subj', wheelBg: 'BG', wheelTgt: 'Grade', recipeLbl: 'LR Recipe:',
        passedAll: '✓ Passed all checks', adviceTitle: 'Studio Diagnostics & Advice',
        copiedToast: 'Copied to clipboard!',
        verdicts: {{ keep: '✓ KEEP', review: '⚠ REVIEW', reject: '✕ REJECT', error: 'ERROR' }},
        expMap: {{ well_exposed: 'Balanced', overexposed: 'Overexposed', underexposed: 'Underexposed', low_contrast: 'Flat Contrast' }},
        toneMap: {{ warm: 'Warm', neutral: 'Neutral', cool: 'Cool' }},
        harmonies: {{ complementary: 'Complementary', split_complementary: 'Split-Comp', triadic: 'Triadic', analogous: 'Analogous', monochromatic: 'Monochrome', achromatic: 'Neutral Studio' }},
        colors: {{ red: 'Red', coral: 'Coral', orange: 'Orange', gold: 'Gold', green: 'Green', teal: 'Teal', cyan: 'Cyan', blue: 'Blue', purple: 'Purple', magenta: 'Magenta', white: 'White', gray: 'Neutral Gray', black: 'Deep Black' }},
        focusDiag: (it) => {{
          const d = it.focusDiagnosis;
          if (d === 'sharp_subject_bokeh') return `✨ Bokeh ${{it.bokehRatio}}× (Subj ${{it.subjectSharpness}})`;
          if (d === 'tack_sharp') return `🎯 Tack-Sharp (Subj ${{it.subjectSharpness}})`;
          if (d === 'back_focused') return `⚠ Back-Focused (BG ${{it.backgroundSharpness}} > Subj ${{it.subjectSharpness}})`;
          if (d === 'motion_blur') return `⚠ Motion Blur (${{it.sharpnessScore}}/100)`;
          if (d === 'defocus_blur') return `⚠ Out-of-Focus (${{it.sharpnessScore}}/100)`;
          return `Focus ${{it.sharpnessScore ?? '—'}}/100`;
        }},
        issues: {{
          blurry: 'blurry / soft focus', overexposed: 'blown highlights', underexposed: 'crushed shadows',
          low_contrast: 'flat contrast', high_noise: 'high ISO noise', low_resolution: 'low resolution',
          background_info: 'Colored or mixed border', insufficient_product_fill: 'Check product size', non_white_background: 'White border target missed', near_duplicate: 'burst duplicate', download_or_decode_error: 'load error'
        }},
        dupBest: (g) => `★ Best · ${{g}}`,
        dupCopy: (g, s) => `Dup · ${{g}}${{s}}`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'recover_highlights_first') return `Grading: Recover clipped highlights first before applying color split-toning.`;
          if (w.gradingStyle === 'cool_shadows_balance') return `Grading: Warm cast (~${{w.kelvinEstimate}}K) — counter-tint shadows toward ${{tgt}} (${{deg}}°) for depth.`;
          if (w.gradingStyle === 'warm_highlights_balance') return `Grading: Cool cast (~${{w.kelvinEstimate}}K) — warm highlights toward ${{tgt}} (${{deg}}°) for natural tone.`;
          if (w.gradingStyle === 'boost_vibrance') return `Grading: Muted palette — add +16 Vibrance toward ${{tgt}} (${{deg}}°) to enrich subject presence.`;
          return `Grading: Split-tone shadows/accents toward complementary ${{tgt}} (${{deg}}°) for 3D color separation.`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['Check the error details, file size and access permissions.'];
          const tips = [];
          const r = it.lightroomRecipe || {{}};
          if (it.issues.includes('blurry')) {{
            if (it.focusDiagnosis === 'motion_blur') {{
              const minS = Math.max(125, Math.round((it.focalLengthMm || 50) * 2));
              tips.push(`🎯 Motion shake detected${{it.shutterSpeed ? ' at ' + it.shutterSpeed : ''}} (sharpness ${{it.sharpnessScore}}/100). Shoot >= 1/${{minS}}s or stabilize camera.`);
            }} else if (it.focusDiagnosis === 'back_focused') {{
              tips.push(`🎯 Back-focus: background (${{it.backgroundSharpness}}) is sharper than subject (${{it.subjectSharpness}}). Lock Eye/Subject AF or stop down 1 f-stop.`);
            }} else {{
              tips.push(`🎯 Lens defocus softness (sharpness ${{it.sharpnessScore}}/100). Stop down aperture by 1–2 stops or pick a sharper burst shot.`);
            }}
          }} else if (it.focusDiagnosis === 'sharp_subject_bokeh') {{
            tips.push(`🎯 Crisp subject focus (${{it.subjectSharpness}}/100) with smooth ${{it.bokehRatio}}× background bokeh separation.`);
          }}
          if (it.exposureStatus === 'overexposed') tips.push(`☀️ Highlight blowout (${{it.highlightClipPct}}% clipped). Pull Exposure ${{r.exposureEv || -1.0}} EV & Highlights ${{r.highlights || -65}} in RAW.`);
          else if (it.exposureStatus === 'underexposed') tips.push(`☀️ Underexposed shadows (${{it.shadowClipPct}}% crushed). Lift Exposure +${{r.exposureEv || 1.0}} EV & Shadows +${{r.shadows || 45}}.`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`☀️ Flat dynamic range (std ${{it.contrastStd}}). Add Contrast +22 and set true black/white anchors.`);
          if (it.issues.includes('high_noise')) tips.push(`✨ High luminance noise (${{it.noiseLevel}}/100${{it.iso ? ' @ ISO ' + it.iso : ''}}). Apply AI Denoise ${{r.denoise || 35}}% and lower ISO.`);
          if (it.issues.includes('low_resolution')) tips.push(`📐 Low resolution (${{it.width}}×${{it.height}} px). Re-export from full master or run 2× AI Super-Resolution.`);
          if (it.issues.includes('non_white_background')) tips.push(`🛍️ Border is ${{it.whiteBackgroundPct}}% near white (target >= ${{it.minWhiteBackgroundPct}}%). Mask subject onto #FFFFFF for marketplace QA.`);
          if (it.issues.includes('near_duplicate')) tips.push(`🗂️ Burst duplicate in ${{it.duplicateGroupId}}${{it.duplicateSimilarityPct ? ' (' + it.duplicateSimilarityPct + '% match)' : ''}} — compare with ★ Best Shot before removing.`);
          if (!tips.length && it.verdict !== 'keep') tips.push((it.issues.join(', ') || it.verdict).replaceAll('_', ' '));
          if (!tips.length) tips.push(`✅ Studio Keeper (Grade ${{it.qualityGrade || 'A'}}) — tack-sharp detail, balanced histogram, clean noise floor & rich color harmony.`);
          return tips;
        }}
      }},
      'zh-TW': {{
        title: '相片質素與自動篩片工作室',
        subtitle: '主體對焦識別、RGB 直方圖、360° 色彩和諧色輪盤、Lightroom 修圖參數及連拍重複篩選',
        batchGrade: '總評級', modeLabel: '模式', distTitle: '批次質素分佈比例',
        btnCopyKeep: '複製保留清單', btnExportCsv: '匯出 CSV',
        kpiTotal: '審核總數', kpiKeep: '保留 (可發佈)', kpiReview: '待覆核', kpiReject: '淘汰 (篩走)',
        kpiDup: '連拍重複組', kpiAvg: '平均質素分', dHashSub: '64-bit 感知哈希',
        filterAll: '全部', filterKeep: '保留', filterReview: '待覆核', filterReject: '淘汰', filterDup: '★ 連拍組',
        searchPlaceholder: '搜尋檔名、相機型號、問題標籤...',
        sortOrig: '排序：原始順序', sortHigh: '排序：最高分優先', sortLow: '排序：最低分優先',
        sortSharp: '排序：最銳利優先', sortExp: '排序：最佳曝光優先',
        noPreview: '無預覽圖', noExif: '無 EXIF', histLabel: 'RGB 直方圖',
        scoreSharpness: '銳利度', scoreExposure: '曝光動態', scoreNoise: '噪點純淨',
        scoreColor: '色彩表現', scoreComposition: '構圖平衡', scoreResolution: '解像度',
        specExp: '曝光狀態', specClip: '高光/暗部溢位', specWhiteBg: '純白底率', specTone: '色溫估計',
        colSubject: '主體顏色', colBackground: '背景顏色', colAccent: '點綴強調色', colOverall: '整體色調',
        wheelSubj: '主體', wheelBg: '背景', wheelTgt: '調色', recipeLbl: '修圖參數：',
        passedAll: '✓ 通過全部專業檢測', adviceTitle: '智能診斷與修圖建議',
        copiedToast: '已複製到剪貼簿！',
        verdicts: {{ keep: '✓ 保留', review: '⚠ 待覆核', reject: '✕ 淘汰', error: '錯誤' }},
        expMap: {{ well_exposed: '曝光均衡', overexposed: '高光過曝', underexposed: '暗部欠曝', low_contrast: '反差偏低' }},
        toneMap: {{ warm: '偏暖', neutral: '自然標準', cool: '偏冷' }},
        harmonies: {{ complementary: '互補色對比', split_complementary: '分裂互補色', triadic: '三角色和諧', analogous: '鄰近色和諧', monochromatic: '單色系層次', achromatic: '極簡無彩色' }},
        colors: {{ red: '緋紅', coral: '珊瑚橙紅', orange: '暖橙', gold: '琥珀金', green: '翠綠', teal: '藍綠青', cyan: '亮青', blue: '鈷藍', purple: '紫羅蘭', magenta: '洋紅', white: '純白', gray: '中性灰', black: '曜石黑' }},
        focusDiag: (it) => {{
          const d = it.focusDiagnosis;
          if (d === 'sharp_subject_bokeh') return `✨ 淺景深散景 ${{it.bokehRatio}}× (主體 ${{it.subjectSharpness}})`;
          if (d === 'tack_sharp') return `🎯 對焦極銳利 (主體 ${{it.subjectSharpness}})`;
          if (d === 'back_focused') return `⚠ 走焦/後移 (背景 ${{it.backgroundSharpness}} > 主體 ${{it.subjectSharpness}})`;
          if (d === 'motion_blur') return `⚠ 手震/動態模糊 (${{it.sharpnessScore}}/100)`;
          if (d === 'defocus_blur') return `⚠ 失焦模糊 (${{it.sharpnessScore}}/100)`;
          return `對焦 ${{it.sharpnessScore ?? '—'}}/100`;
        }},
        issues: {{
          blurry: '失焦或手震模糊', overexposed: '高光死白過曝', underexposed: '暗部欠曝死黑',
          low_contrast: '畫面灰平低反差', high_noise: '高感光度噪點', low_resolution: '解像度不足',
          background_info: '外框有色彩（資訊）', insufficient_product_fill: '請檢查商品佔比', non_white_background: '未達所選白底要求', near_duplicate: '連拍重複相片', download_or_decode_error: '讀取失敗'
        }},
        dupBest: (g) => `★ 同組最佳 · ${{g}}`,
        dupCopy: (g, s) => `重複 · ${{g}}${{s}}`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'recover_highlights_first') return `調色方向：高光大面積溢位，請先拉回高光細節再做色輪分割調色。`;
          if (w.gradingStyle === 'cool_shadows_balance') return `調色方向：色溫偏暖 (~${{w.kelvinEstimate}}K)，建議於暗部注入「${{tgt}} (${{deg}}°)」平衡色偏並營造冷暖電影感。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `調色方向：色溫偏冷 (~${{w.kelvinEstimate}}K)，建議將高光推向「${{tgt}} (${{deg}}°)」還原自然膚色與暖度。`;
          if (w.gradingStyle === 'boost_vibrance') return `調色方向：飽和度偏柔和，可朝「${{tgt}} (${{deg}}°)」增加 +16 自然飽和度提升主體層次。`;
          return `調色方向：於陰影/背景微調加入互補色「${{tgt}} (${{deg}}°)」，強化主體與背景立體分離度。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['請查看錯誤詳情、檔案大小及讀取權限。'];
          const tips = [];
          const r = it.lightroomRecipe || {{}};
          if (it.issues.includes('blurry')) {{
            if (it.focusDiagnosis === 'motion_blur') {{
              const minS = Math.max(125, Math.round((it.focalLengthMm || 50) * 2));
              tips.push(`🎯 偵測到方向性手震/動態模糊${{it.shutterSpeed ? '（快門 ' + it.shutterSpeed + '）' : ''}}。建議快門提升至 >= 1/${{minS}}s 或開啟防震/腳架。`);
            }} else if (it.focusDiagnosis === 'back_focused') {{
              tips.push(`🎯 焦點後移（走焦）：背景銳利度（${{it.backgroundSharpness}}）高於主體（${{it.subjectSharpness}}）。建議啟用人眼/主體追蹤對焦或收細一級光圈。`);
            }} else {{
              tips.push(`🎯 鏡頭失焦模糊（銳利度 ${{it.sharpnessScore}}/100）。建議收細 1–2 級光圈加深景深，或直接改用同組更清晰連拍。`);
            }}
          }} else if (it.focusDiagnosis === 'sharp_subject_bokeh') {{
            tips.push(`🎯 主體對焦紮實（${{it.subjectSharpness}}/100），配合柔順背景散景（景深分離度 ${{it.bokehRatio}}×），無懼背景虛化誤判。`);
          }}
          if (it.exposureStatus === 'overexposed') tips.push(`☀️ 高光嚴重過曝（溢位 ${{it.highlightClipPct}}%）。建議於 RAW 調整曝光 ${{r.exposureEv || -1.0}} EV、高光 ${{r.highlights || -65}} 拉回細節。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`☀️ 畫面欠曝偏暗（死黑 ${{it.shadowClipPct}}%）。建議提升曝光 +${{r.exposureEv || 1.0}} EV、陰影 +${{r.shadows || 45}} 或補光。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`☀️ 動態反差偏平（標準差 ${{it.contrastStd}}）。建議對比度 +22 並重新收緊黑場與白場。`);
          if (it.issues.includes('high_noise')) tips.push(`✨ 感光度噪點偏高（${{it.noiseLevel}}/100${{it.iso ? ' @ ISO ' + it.iso : ''}}）。建議套用 AI 降噪約 ${{r.denoise || 35}}% 並降低拍攝 ISO。`);
          if (it.issues.includes('low_resolution')) tips.push(`📐 解像度（${{it.width}}×${{it.height}} px）未達標準，建議由原檔重新匯出或使用 2× AI 超解像放大。`);
          if (it.issues.includes('non_white_background')) tips.push(`🛍️ 外框近白率僅 ${{it.whiteBackgroundPct}}%（所選要求 >= ${{it.minWhiteBackgroundPct}}%），建議去背並填滿 #FFFFFF 純白底。`);
          if (it.issues.includes('near_duplicate')) tips.push(`🗂️ 連拍重複（組別 ${{it.duplicateGroupId}}${{it.duplicateSimilarityPct ? '，相似度 ' + it.duplicateSimilarityPct + '%' : ''}}）——請與同組最佳相片比較後再決定。`);
          if (!tips.length && it.verdict !== 'keep') tips.push((it.issues.join(', ') || it.verdict).replaceAll('_', ' '));
          if (!tips.length) tips.push(`✅ 專業級精選（評級 ${{it.qualityGrade || 'A'}}）——主體銳利、直方圖曝光均衡、純淨低噪且色彩層次立體。`);
          return tips;
        }}
      }},
      'zh-CN': {{
        title: '照片质量与自动筛片工作室',
        subtitle: '主体对焦识别、RGB 直方图、360° 色彩和谐色轮盘、Lightroom 修图参数及连拍重复筛选',
        batchGrade: '总评级', modeLabel: '模式', distTitle: '批次质量分布比例',
        btnCopyKeep: '复制保留清单', btnExportCsv: '导出 CSV',
        kpiTotal: '审核总数', kpiKeep: '保留 (可发布)', kpiReview: '待复核', kpiReject: '淘汰 (剔除)',
        kpiDup: '连拍重复组', kpiAvg: '平均质量分', dHashSub: '64-bit 感知哈希',
        filterAll: '全部', filterKeep: '保留', filterReview: '待复核', filterReject: '淘汰', filterDup: '★ 连拍组',
        searchPlaceholder: '搜索文件名、相机型号、问题标签...',
        sortOrig: '排序：原始顺序', sortHigh: '排序：最高分优先', sortLow: '排序：最低分优先',
        sortSharp: '排序：最清晰优先', sortExp: '排序：最佳曝光优先',
        noPreview: '无预览图', noExif: '无 EXIF', histLabel: 'RGB 直方图',
        scoreSharpness: '清晰度', scoreExposure: '曝光动态', scoreNoise: '噪点纯净',
        scoreColor: '色彩表现', scoreComposition: '构图平衡', scoreResolution: '分辨率',
        specExp: '曝光状态', specClip: '高光/暗部溢出', specWhiteBg: '纯白底率', specTone: '色温估计',
        colSubject: '主体颜色', colBackground: '背景颜色', colAccent: '点缀强调色', colOverall: '整体色调',
        wheelSubj: '主体', wheelBg: '背景', wheelTgt: '调色', recipeLbl: '修图参数：',
        passedAll: '✓ 通过全部专业检测', adviceTitle: '智能诊断与修图建议',
        copiedToast: '已复制到剪贴板！',
        verdicts: {{ keep: '✓ 保留', review: '⚠ 待复核', reject: '✕ 淘汰', error: '错误' }},
        expMap: {{ well_exposed: '曝光均衡', overexposed: '高光过曝', underexposed: '暗部欠曝', low_contrast: '反差偏低' }},
        toneMap: {{ warm: '偏暖', neutral: '自然标准', cool: '偏冷' }},
        harmonies: {{ complementary: '互补色对比', split_complementary: '分裂互补色', triadic: '三角色和谐', analogous: '邻近色和谐', monochromatic: '单色系层次', achromatic: '极简无彩色' }},
        colors: {{ red: '绯红', coral: '珊瑚橙红', orange: '暖橙', gold: '琥珀金', green: '翠绿', teal: '蓝绿青', cyan: '亮青', blue: '钴蓝', purple: '紫罗兰', magenta: '洋红', white: '纯白', gray: '中性灰', black: '曜石黑' }},
        focusDiag: (it) => {{
          const d = it.focusDiagnosis;
          if (d === 'sharp_subject_bokeh') return `✨ 浅景深虚化 ${{it.bokehRatio}}× (主体 ${{it.subjectSharpness}})`;
          if (d === 'tack_sharp') return `🎯 对焦极锐利 (主体 ${{it.subjectSharpness}})`;
          if (d === 'back_focused') return `⚠ 跑焦/后移 (背景 ${{it.backgroundSharpness}} > 主体 ${{it.subjectSharpness}})`;
          if (d === 'motion_blur') return `⚠ 手抖/动态模糊 (${{it.sharpnessScore}}/100)`;
          if (d === 'defocus_blur') return `⚠ 失焦模糊 (${{it.sharpnessScore}}/100)`;
          return `对焦 ${{it.sharpnessScore ?? '—'}}/100`;
        }},
        issues: {{
          blurry: '失焦或手抖模糊', overexposed: '高光死白过曝', underexposed: '暗部欠曝死黑',
          low_contrast: '画面灰平低反差', high_noise: '高感光度噪点', low_resolution: '分辨率不足',
          background_info: '外框有色彩（信息）', insufficient_product_fill: '请检查商品占比', non_white_background: '未达所选白底要求', near_duplicate: '连拍重复照片', download_or_decode_error: '读取失败'
        }},
        dupBest: (g) => `★ 同组最佳 · ${{g}}`,
        dupCopy: (g, s) => `重复 · ${{g}}${{s}}`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'recover_highlights_first') return `调色方向：高光大面积溢出，请先拉回高光细节再执行色轮分离色调。`;
          if (w.gradingStyle === 'cool_shadows_balance') return `调色方向：色温偏暖 (~${{w.kelvinEstimate}}K)，建议暗部注入「${{tgt}} (${{deg}}°)」平衡色偏并营造冷暖层次。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `调色方向：色温偏冷 (~${{w.kelvinEstimate}}K)，建议高光推向「${{tgt}} (${{deg}}°)」还原自然肤色与暖感。`;
          if (w.gradingStyle === 'boost_vibrance') return `调色方向：色彩偏柔和，可朝「${{tgt}} (${{deg}}°)」增加 +16 自然饱和度提升质感。`;
          return `调色方向：在阴影/背景微调加入互补色「${{tgt}} (${{deg}}°)」，强化主体立体分离度。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['请查看错误详情、文件大小及读取权限。'];
          const tips = [];
          const r = it.lightroomRecipe || {{}};
          if (it.issues.includes('blurry')) {{
            if (it.focusDiagnosis === 'motion_blur') {{
              const minS = Math.max(125, Math.round((it.focalLengthMm || 50) * 2));
              tips.push(`🎯 检测到方向性手抖/运动模糊${{it.shutterSpeed ? '（快门 ' + it.shutterSpeed + '）' : ''}}。建议快门提升至 >= 1/${{minS}}s 或使用防抖/三脚架。`);
            }} else if (it.focusDiagnosis === 'back_focused') {{
              tips.push(`🎯 焦点后移（跑焦）：背景清晰度（${{it.backgroundSharpness}}）高于主体（${{it.subjectSharpness}}）。建议开启眼部/主体追踪对焦。`);
            }} else {{
              tips.push(`🎯 镜头失焦模糊（清晰度 ${{it.sharpnessScore}}/100）。建议收缩 1–2 档光圈或改选同组清晰连拍。`);
            }}
          }} else if (it.focusDiagnosis === 'sharp_subject_bokeh') {{
            tips.push(`🎯 主体对焦扎实（${{it.subjectSharpness}}/100），配合柔顺背景虚化（分离度 ${{it.bokehRatio}}×）。`);
          }}
          if (it.exposureStatus === 'overexposed') tips.push(`☀️ 高光严重过曝（溢出 ${{it.highlightClipPct}}%）。建议在 RAW 调整曝光 ${{r.exposureEv || -1.0}} EV、高光 ${{r.highlights || -65}}。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`☀️ 画面欠曝偏暗（死黑 ${{it.shadowClipPct}}%）。建议提升曝光 +${{r.exposureEv || 1.0}} EV、阴影 +${{r.shadows || 45}}。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`☀️ 动态反差偏平（标准差 ${{it.contrastStd}}）。建议对比度 +22 并收紧黑白场。`);
          if (it.issues.includes('high_noise')) tips.push(`✨ 噪点偏高（${{it.noiseLevel}}/100${{it.iso ? ' @ ISO ' + it.iso : ''}}）。建议启用 AI 降噪约 ${{r.denoise || 35}}% 并降低 ISO。`);
          if (it.issues.includes('low_resolution')) tips.push(`📐 分辨率（${{it.width}}×${{it.height}} px）低于标准，建议从原片重新导出或 2× 超分放大。`);
          if (it.issues.includes('non_white_background')) tips.push(`🛍️ 边缘近白率仅 ${{it.whiteBackgroundPct}}%（电商标准 >= ${{it.minWhiteBackgroundPct}}%），建议抠图填充 #FFFFFF 纯白底。`);
          if (it.issues.includes('near_duplicate')) tips.push(`🗂️ 连拍重复（组别 ${{it.duplicateGroupId}}${{it.duplicateSimilarityPct ? '，相似度 ' + it.duplicateSimilarityPct + '%' : ''}}）——请与同组最佳照片比较后再决定。`);
          if (!tips.length && it.verdict !== 'keep') tips.push((it.issues.join(', ') || it.verdict).replaceAll('_', ' '));
          if (!tips.length) tips.push(`✅ 专业级精选（评级 ${{it.qualityGrade || 'A'}}）——主体锐利、直方图均衡、低噪纯净且色彩和谐。`);
          return tips;
        }}
      }},
      'ja': {{
        title: '写真品質・自動セレクトスタジオ',
        subtitle: '被写体フォーカス認識・RGBヒストグラム・360°カラーホイール・Lightroom現像レシピ・連写重複選別',
        batchGrade: '総合評価', modeLabel: 'モード', distTitle: 'バッチ品質分布',
        btnCopyKeep: '採用URLをコピー', btnExportCsv: 'CSV出力',
        kpiTotal: '監査枚数', kpiKeep: '採用 (公開可)', kpiReview: '要確認', kpiReject: '不採用 (除外)',
        kpiDup: '連写グループ', kpiAvg: '平均スコア', dHashSub: '64-bit dHash',
        filterAll: 'すべて', filterKeep: '採用', filterReview: '要確認', filterReject: '不採用', filterDup: '★ 連写組',
        searchPlaceholder: 'ファイル名・カメラ・課題で検索...',
        sortOrig: '並び替え：元の順', sortHigh: '並び替え：高スコア順', sortLow: '並び替え：低スコア順',
        sortSharp: '並び替え：シャープ順', sortExp: '並び替え：適正露出順',
        noPreview: 'プレビューなし', noExif: 'EXIFなし', histLabel: 'RGBヒストグラム',
        scoreSharpness: 'シャープネス', scoreExposure: '露出レンジ', scoreNoise: 'ノイズ耐性',
        scoreColor: '色彩評価', scoreComposition: '構図バランス', scoreResolution: '解像度',
        specExp: '露出判定', specClip: '白飛び/黒潰れ', specWhiteBg: '白背景率', specTone: '色温度推定',
        colSubject: '被写体の色', colBackground: '背景の色', colAccent: 'アクセント色', colOverall: '全体トーン',
        wheelSubj: '被写体', wheelBg: '背景', wheelTgt: '調色', recipeLbl: '現像レシピ:',
        passedAll: '✓ 全プロ基準クリア', adviceTitle: 'スタジオ診断・現像アドバイス',
        copiedToast: 'クリップボードにコピーしました！',
        verdicts: {{ keep: '✓ 採用', review: '⚠ 要確認', reject: '✕ 不採用', error: 'エラー' }},
        expMap: {{ well_exposed: '適正露出', overexposed: '露出オーバー', underexposed: '露出アンダー', low_contrast: '低コントラスト' }},
        toneMap: {{ warm: '暖色系', neutral: 'ニュートラル', cool: '寒色系' }},
        harmonies: {{ complementary: '補色コントラスト', split_complementary: '分裂補色', triadic: 'トライアド調和', analogous: '類似色調和', monochromatic: 'モノクローム', achromatic: 'ニュートラル' }},
        colors: {{ red: 'レッド', coral: 'コーラル', orange: 'オレンジ', gold: 'アンバーゴールド', green: 'グリーン', teal: 'ティール', cyan: 'シアン', blue: 'コバルトブルー', purple: 'パープル', magenta: 'マゼンタ', white: 'ホワイト', gray: 'グレー', black: 'ブラック' }},
        focusDiag: (it) => {{
          const d = it.focusDiagnosis;
          if (d === 'sharp_subject_bokeh') return `✨ 背景ボケ分離 ${{it.bokehRatio}}× (被写体 ${{it.subjectSharpness}})`;
          if (d === 'tack_sharp') return `🎯 極上シャープ (被写体 ${{it.subjectSharpness}})`;
          if (d === 'back_focused') return `⚠ 後ピン警告 (背景 ${{it.backgroundSharpness}} > 被写体 ${{it.subjectSharpness}})`;
          if (d === 'motion_blur') return `⚠ 手ブレ/被写体ブレ (${{it.sharpnessScore}}/100)`;
          if (d === 'defocus_blur') return `⚠ ピンボケ (${{it.sharpnessScore}}/100)`;
          return `フォーカス ${{it.sharpnessScore ?? '—'}}/100`;
        }},
        issues: {{
          blurry: 'ピンボケ・ブレ', overexposed: '白飛び過多', underexposed: '黒潰れ・露出不足',
          low_contrast: 'コントラスト不足', high_noise: '高ISOノイズ', low_resolution: '解像度不足',
          background_info: '外枠に色あり（参考）', insufficient_product_fill: '商品サイズを確認', non_white_background: '白背景の指定条件未達', near_duplicate: '連写重複', download_or_decode_error: '読込エラー'
        }},
        dupBest: (g) => `★ ベスト · ${{g}}`,
        dupCopy: (g, s) => `重複 · ${{g}}${{s}}`,
        gradingTip: (it, cMap) => {{
          const w = it.colorWheel;
          if (!w) return '';
          const tgt = cMap[w.gradingTargetName] || w.gradingTargetName;
          const deg = Math.round(w.gradingTargetHue);
          if (w.gradingStyle === 'recover_highlights_first') return `調色提案：白飛びが大きいため、まずハイライトを復元してからカラーグレーディングしてください。`;
          if (w.gradingStyle === 'cool_shadows_balance') return `調色提案：暖色傾向 (~${{w.kelvinEstimate}}K)。シャドウに「${{tgt}} (${{deg}}°)」を加えると奥行きが出ます。`;
          if (w.gradingStyle === 'warm_highlights_balance') return `調色提案：寒色傾向 (~${{w.kelvinEstimate}}K)。ハイライトを「${{tgt}} (${{deg}}°)」へ温めると自然です。`;
          if (w.gradingStyle === 'boost_vibrance') return `調色提案：控えめな彩度。「${{tgt}} (${{deg}}°)」方向へ自然な彩度 +16 を足すと映えます。`;
          return `調色提案：シャドウ/アクセントを補色「${{tgt}} (${{deg}}°)」へ寄せると被写体が立体的に際立ちます。`;
        }},
        advice: (it) => {{
          if (it.status !== 'ok') return ['エラー詳細、サイズ、アクセス権限を確認してください。'];
          const tips = [];
          const r = it.lightroomRecipe || {{}};
          if (it.issues.includes('blurry')) {{
            if (it.focusDiagnosis === 'motion_blur') {{
              const minS = Math.max(125, Math.round((it.focalLengthMm || 50) * 2));
              tips.push(`🎯 手ブレ/動体ブレを検出${{it.shutterSpeed ? ' (' + it.shutterSpeed + ')' : ''}}。シャッター速度を 1/${{minS}}秒以上にするか手ブレ補正を使用してください。`);
            }} else if (it.focusDiagnosis === 'back_focused') {{
              tips.push(`🎯 後ピン傾向：背景 (${{it.backgroundSharpness}}) が被写体 (${{it.subjectSharpness}}) よりシャープです。瞳/被写体AFを使用してください。`);
            }} else {{
              tips.push(`🎯 ピントが甘めです（シャープネス ${{it.sharpnessScore}}/100）。1〜2段絞るか、より鮮明な連写カットを選んでください。`);
            }}
          }} else if (it.focusDiagnosis === 'sharp_subject_bokeh') {{
            tips.push(`🎯 被写体は非常にシャープ (${{it.subjectSharpness}}/100) で、美しい背景ボケ分離 (${{it.bokehRatio}}×) が得られています。`);
          }}
          if (it.exposureStatus === 'overexposed') tips.push(`☀️ ハイライト白飛び (${{it.highlightClipPct}}%)。RAWで露光量 ${{r.exposureEv || -1.0}} EV・ハイライト ${{r.highlights || -65}} に調整してください。`);
          else if (it.exposureStatus === 'underexposed') tips.push(`☀️ シャドウ露出不足 (黒潰れ ${{it.shadowClipPct}}%)。露光量 +${{r.exposureEv || 1.0}} EV・シャドウ +${{r.shadows || 45}} に持ち上げてください。`);
          else if (it.exposureStatus === 'low_contrast') tips.push(`☀️ コントラストが平坦です（標準偏差 ${{it.contrastStd}}）。コントラスト +22 と白黒レベルを調整してください。`);
          if (it.issues.includes('high_noise')) tips.push(`✨ 高感度ノイズ (${{it.noiseLevel}}/100${{it.iso ? ' @ ISO ' + it.iso : ''}})。AIノイズ除去 ${{r.denoise || 35}}% を推奨します。`);
          if (it.issues.includes('low_resolution')) tips.push(`📐 解像度不足 (${{it.width}}×${{it.height}} px)。元データから再出力するか2×超解像を適用してください。`);
          if (it.issues.includes('non_white_background')) tips.push(`🛍️ 外周の白背景率 ${{it.whiteBackgroundPct}}% (EC基準 >= ${{it.minWhiteBackgroundPct}}%)。背景切り抜きで #FFFFFF に統一してください。`);
          if (it.issues.includes('near_duplicate')) tips.push(`🗂️ 連写グループ ${{it.duplicateGroupId}} の重複カット${{it.duplicateSimilarityPct ? ' (' + it.duplicateSimilarityPct + '%一致)' : ''}}——削除前にベストショットと比較してください。`);
          if (!tips.length && it.verdict !== 'keep') tips.push((it.issues.join(', ') || it.verdict).replaceAll('_', ' '));
          if (!tips.length) tips.push(`✅ スタジオ採用品質 (評価 ${{it.qualityGrade || 'A'}})——ピント・ヒストグラム・低ノイズ・色彩調和すべて優秀です。`);
          return tips;
        }}
      }}
    }};

    let currentLang = REPORT_DATA.defaultLang || 'en';
    let activeFilter = 'all';
    let lbIndex = 0;

    function showToast(msg) {{
      const t = document.getElementById('toast');
      t.textContent = msg || (I18N[currentLang] || I18N.en).copiedToast;
      t.classList.add('show');
      clearTimeout(window._toastTimer);
      window._toastTimer = setTimeout(() => t.classList.remove('show'), 1800);
    }}

    function applyLang(lang) {{
      currentLang = I18N[lang] ? lang : 'en';
      const t = I18N[currentLang];
      document.documentElement.lang = currentLang;
      document.title = t.title;
      try {{ localStorage.setItem('pq_report_lang', currentLang); }} catch (_) {{}}

      document.querySelectorAll('#langBar button').forEach(b => b.classList.toggle('active', b.dataset.lang === currentLang));
      document.querySelectorAll('[data-i18n]').forEach(el => {{
        const k = el.dataset.i18n;
        if (t[k]) el.textContent = t[k];
      }});
      const searchEl = document.getElementById('searchInput');
      if (searchEl && t.searchPlaceholder) searchEl.placeholder = t.searchPlaceholder;

      const c = REPORT_DATA.counts;
      const filterLabels = {{
        all: `${{t.filterAll}} (${{c.all}})`,
        keep: `${{t.filterKeep}} (${{c.keep}})`,
        review: `${{t.filterReview}} (${{c.review}})`,
        reject: `${{t.filterReject}} (${{c.reject}})`,
        dup: `${{t.filterDup}} (${{c.dup}})`
      }};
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
      document.querySelectorAll('[data-harmony]').forEach(el => {{
        const hm = el.dataset.harmony;
        el.textContent = (t.harmonies && t.harmonies[hm]) || hm.replace('_', ' ');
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
        el.textContent = t.dupCopy(el.dataset.dupCopy, el.dataset.sim || '');
      }});
      document.querySelectorAll('[data-focus-idx]').forEach(el => {{
        const it = REPORT_DATA.items[parseInt(el.dataset.focusIdx, 10)];
        if (it && t.focusDiag) el.textContent = t.focusDiag(it);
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
    const source = document.getElementById('cardSource').content;
    const cards = Array.from(source.querySelectorAll('.card'));
    const photo = i => cardsByIndex[i].querySelector('.preview-img')?.getAttribute('src');
    const cardsByIndex = cards.slice();
    const perPage = document.getElementById('pageSize');
    const prev = document.getElementById('prevPage');
    const next = document.getElementById('nextPage');
    let page = 0;
    let matches = [];
    function renderPage() {{
      const size = Number(perPage.value);
      const pages = Math.ceil(matches.length / size);
      page = Math.max(0, Math.min(page, pages - 1));
      grid.replaceChildren(...matches.slice(page * size, (page + 1) * size));
      prev.disabled = page === 0;
      next.disabled = page + 1 >= pages;
      document.getElementById('pageStatus').textContent = (pages ? page + 1 : 0) + ' / ' + pages + ' · ' + matches.length;
      applyLang(currentLang);
    }}
    prev.onclick = () => {{ page--; renderPage(); }};
    next.onclick = () => {{ page++; renderPage(); }};
    perPage.onchange = () => {{ page = 0; renderPage(); }};

    function refreshVisibility() {{
      const q = (document.getElementById('searchInput').value || '').trim().toLowerCase();
      page = 0;
      matches = cards.filter(c => {{
        const matchFilter =
          activeFilter === 'all' ||
          (activeFilter === 'dup' ? c.dataset.dup === '1' : c.dataset.verdict === activeFilter);
        const matchQuery = !q || (c.dataset.search || '').includes(q);
        return matchFilter && matchQuery;
      }});
      renderPage();
    }}

    document.querySelectorAll('#langBar button').forEach(btn => {{
      btn.addEventListener('click', () => applyLang(btn.dataset.lang));
    }});

    document.querySelectorAll('.filters button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeFilter = btn.dataset.filter;
        refreshVisibility();
      }});
    }});

    document.getElementById('searchInput').addEventListener('input', refreshVisibility);

    document.getElementById('sortSelect').addEventListener('change', (e) => {{
      const mode = e.target.value;
      cards.sort((a, b) => {{
        if (mode === 'score-desc') return parseFloat(b.dataset.score) - parseFloat(a.dataset.score);
        if (mode === 'score-asc') return parseFloat(a.dataset.score) - parseFloat(b.dataset.score);
        if (mode === 'sharp-desc') return parseFloat(b.dataset.sharpness) - parseFloat(a.dataset.sharpness);
        if (mode === 'exp-desc') return parseFloat(b.dataset.exposure) - parseFloat(a.dataset.exposure);
        return parseInt(a.dataset.index, 10) - parseInt(b.dataset.index, 10);
      }});
      refreshVisibility();
    }});

    source.querySelectorAll('.copy-hex').forEach(el => {{
      el.addEventListener('click', (e) => {{
        e.stopPropagation();
        navigator.clipboard?.writeText(el.dataset.hex || '');
        showToast(`${{el.dataset.hex}}`);
      }});
    }});

    source.querySelectorAll('.copy-url').forEach(el => {{
      el.addEventListener('click', (e) => {{
        e.stopPropagation();
        navigator.clipboard?.writeText(el.dataset.url || '');
        showToast();
      }});
    }});

    document.getElementById('copyKeepBtn').addEventListener('click', () => {{
      const text = (REPORT_DATA.keepUrls || []).join('\\n');
      navigator.clipboard?.writeText(text);
      showToast();
    }});

    document.getElementById('exportCsvBtn').addEventListener('click', () => {{
      const cols = ['sku','variantId','productRank','productFillPct','subjectAreaPct','subjectBoxPct','isExactDuplicate','sha256','url','verdict','overallScore','qualityGrade','sharpnessScore','exposureScore','colorHarmony','kelvinEstimate','duplicateGroupId','isBestInGroup'];
      const rows = [cols.join(',')];
      REPORT_DATA.items.forEach(it => {{
        rows.push(cols.map(k => JSON.stringify(it[k] ?? '')).join(','));
      }});
      const blob = new Blob([rows.join('\\n')], {{ type: 'text/csv;charset=utf-8;' }});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'photo-quality-audit.csv';
      a.click();
    }});

    // Darkroom Lightbox with keyboard navigation
    const modal = document.getElementById('lightbox');
    const modalImg = document.getElementById('lightboxImg');
    const modalCap = document.getElementById('lightboxCaption');
    const modalMeta = document.getElementById('lightboxMeta');

    function openLightbox(i) {{
      const cur = REPORT_DATA.items[i];
      if (!cur || !photo(i)) return;
      lbIndex = i;
      modalImg.src = photo(i);
      modalCap.textContent = `#${{i + 1}} ${{cur.shortName}} — ${{cur.overallScore ?? '—'}}/100 (${{cur.qualityGrade || '—'}})`;
      const exifParts = [cur.cameraModel, cur.lensModel, cur.focalLengthMm ? cur.focalLengthMm + 'mm' : null, cur.fNumber ? 'f/' + cur.fNumber : null, cur.shutterSpeed, cur.iso ? 'ISO ' + cur.iso : null].filter(Boolean);
      modalMeta.textContent = exifParts.join(' · ') || cur.url;
      modal.classList.add('open');
    }}

    function stepLightbox(dir) {{
      const valid = matches.map(c => Number(c.dataset.index) - 1).filter(i => photo(i));
      if (!valid.length) return;
      const p = valid.indexOf(lbIndex);
      const nextIdx = valid[(p + dir + valid.length) % valid.length];
      openLightbox(nextIdx);
    }}

    source.querySelectorAll('.preview-wrap[data-lb-idx]').forEach(el => {{
      el.addEventListener('click', () => openLightbox(parseInt(el.dataset.lbIdx, 10)));
    }});
    document.getElementById('lbPrev').addEventListener('click', (e) => {{ e.stopPropagation(); stepLightbox(-1); }});
    document.getElementById('lbNext').addEventListener('click', (e) => {{ e.stopPropagation(); stepLightbox(1); }});
    document.getElementById('lbCloseBtn').addEventListener('click', () => modal.classList.remove('open'));
    modal.addEventListener('click', (e) => {{ if (e.target === modal) modal.classList.remove('open'); }});
    document.addEventListener('keydown', (e) => {{
      if (!modal.classList.contains('open')) return;
      if (e.key === 'Escape') modal.classList.remove('open');
      if (e.key === 'ArrowLeft') stepLightbox(-1);
      if (e.key === 'ArrowRight') stepLightbox(1);
    }});

    let initialLang = REPORT_DATA.defaultLang || 'en';
    try {{
      const saved = localStorage.getItem('pq_report_lang');
      if (saved && I18N[saved]) initialLang = saved;
    }} catch (_) {{}}
    currentLang = initialLang;
    refreshVisibility();
  </script>
</body>
</html>
"""
