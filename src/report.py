"""Generate a flagship Darkroom Studio multi-language HTML visual audit report."""

from __future__ import annotations

import html
import json
import math
import secrets
from pathlib import Path
from typing import Any


def _badge_class(verdict: str) -> str:
    if verdict == 'keep':
        return 'badge-keep'
    if verdict == 'review':
        return 'badge-review'
    if verdict == 'error':
        return 'badge-error'
    return 'badge-reject'


def _score_bar(key: str, label: str, val: float | None) -> str:
    if isinstance(val, (int, float)):
        pct = max(0.0, min(100.0, float(val)))
        color = 'var(--keep)' if pct >= 75 else ('var(--review)' if pct >= 50 else 'var(--reject)')
        txt = f'{pct:.0f}'
    else:
        pct = 0.0
        color = 'var(--muted)'
        txt = '—'
    return (
        f'<div class="subbar">'
        f'<div class="subbar-head"><span data-i18n="{key}">{html.escape(label)}</span>'
        f'<strong style="color:{color}">{txt}</strong></div>'
        f'<div class="subbar-track"><div class="subbar-fill" style="width:{pct}%;background:{color}"></div></div>'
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
    kept, review, rejected = (
        sum(it.get('verdict') == verdict for it in items)
        for verdict in ('keep', 'review', 'reject')
    )
    duplicates = sum(bool(it.get('duplicateGroupId')) for it in items)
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

    select_icon = (
        '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" '
        'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="3" y="3" width="18" height="18" rx="4"/><path d="m8 12 3 3 5-6"/></svg>'
    )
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

        thumb_uri = thumbs.get(url)
        if thumb_uri:
            preview_html = (
                f'<button class="preview-wrap" data-lb-idx="{idx - 1}" aria-label="{short_name}">'
                f'<img class="preview-img" src="{html.escape(thumb_uri)}" alt="{short_name}" loading="lazy" />'
                f'<span class="frame-number">{idx:03d}</span></button>'
            )
        else:
            preview_html = '<div class="preview-wrap preview-empty" data-i18n="noPreview">No preview available</div>'
        select_btn = '' if verdict == 'error' else (
            f'<button class="pick" aria-pressed="false">{select_icon}<span data-i18n="pick"></span></button>'
        )
        score_text = f'{score:.1f}' if isinstance(score, (int, float)) else '—'
        camera = html.escape(str(item.get('cameraModel') or ''))
        issues_list = [str(iss) for iss in (item.get('issues') or [])]
        critical = {'download_or_decode_error', 'blurry', 'overexposed', 'underexposed'}
        issues_html = ''.join(
            f'<span class="issue-tag {"critical" if iss in critical else "advisory"}" data-issue="{html.escape(iss)}">{html.escape(iss.replace("_", " "))}</span>'
            for iss in issues_list
        )
        if not issues_html and not item.get('photographyWarnings'):
            issues_html = '<span class="ok-tag" data-i18n="passedAll">No issues flagged</span>'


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
                  <span class="url" title="{safe_url}">{short_name}</span>
                  <span class="score">{score_text}<small>{html.escape(grade)}</small></span>
                </div>
                <div class="metadata"><span>{camera}</span><span>{res_badge}</span></div>
                <div class="overview">{dup_badge}<span class="photo-alert"></span></div>
                <div class="subbars">{subbars_html}</div>
                <div class="card-foot">
                  <span class="badge {_badge_class(verdict)}" data-verdict-badge="{html.escape(verdict)}"></span>
                  <div class="foot-actions">
                    {select_btn}
                    <button class="icon-btn copy-url" data-url="{safe_url}" aria-label="Copy" title="Copy"><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 9h11v12H9z M15 6V3H4v13h2"/></svg></button>
                    <button class="inspect" aria-controls="stats-{idx}" aria-expanded="false"><span data-i18n="details"></span><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></button>
                  </div>
                </div>
                {error_block}
              </div>
              <section class="analysis" hidden id="stats-{idx}">
                  <div class="photo-details"></div>
                  <div class="capture"><div class="spec">{exif_hud}</div>
                  {details}
                  <div class="issues">{issues_html}</div></div>
                  {hist_html}{color_panel_html}{recs_html}
              </section>
            </article>
            """
        )

        client_items.append(
            {
                'productRank': item.get('productRank'),
                **{key: item.get(key) for key in (
                    'photographyWarnings', 'tiltDegrees', 'rotationCorrectionDeg', 'tiltConfidence',
                    'frameHighlightPct', 'frameShadowPct', 'rgbClipPct', 'subjectExposure',
                    'backgroundExposure', 'subjectCenter', 'faceBox', 'thirdsDistancePct',
                    'headroomPct', 'referenceLines', 'overlayCells')},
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
                'globalExposureScore': item.get('globalExposureScore', exposure),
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
                'dup': duplicates,
            },
            'keepUrls': summary.get('keepUrls') or [],
            'items': client_items,
        },
        ensure_ascii=False,
    ).replace('</', '<\\/')

    # Release per-card strings and the metadata list before building the full report.
    del client_items
    nonce = secrets.token_urlsafe(24)
    card_source = ''.join(cards_html)
    del cards_html
    return f"""<!DOCTYPE html>
<html lang="{html.escape(default_lang)}">
<head>
  <meta charset="utf-8" />
  <meta name="referrer" content="no-referrer" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; base-uri 'none'; form-action 'none'" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Photo Quality &amp; Culling Studio Report</title>
  <style>{Path(__file__).with_name('studio.css').read_text(encoding='utf8')}</style>
</head>
<body>
  <div class="wrap" data-size="wide">
    <header>
      <div class="album">
        <div class="prints" aria-hidden="true"><svg aria-hidden="true" width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v14H4zM4 15l5-5 6 6m-2-2 3-3 4 4M15 8h.1"/></svg></div>
        <div class="mast">
          <h1 data-i18n="title"></h1>
          <details id="batch">
            <summary><span class="camera"></span><span data-i18n="kpiAvg"></span> <b>{avg_score_txt}</b><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg></summary>
            <div class="sheet" id="processingCounts">
              <div><span data-i18n="modeLabel"></span><b>{mode}</b></div>
              <div><span data-i18n="inputLabel"></span><b>{sources}</b></div>
              <div><span data-i18n="doneLabel"></span><b>{total}</b></div>
              <div><span data-i18n="errorLabel"></span><b>{errors}</b></div>
              <div><span data-i18n="kpiAvg"></span><b>{avg_score_txt} · {batch_grade}</b></div>
              <div class="split" aria-hidden="true">
                <i style="width:{keep_pct}%;background:var(--keep)"></i>
                <i style="width:{rev_pct}%;background:var(--review)"></i>
                <i style="width:{rej_pct}%;background:var(--reject)"></i>
              </div>
              <div><span data-i18n="filterKeep"></span><b>{kept}</b><small>{percent(keep_pct)}</small></div>
              <div><span data-i18n="filterReview"></span><b>{review}</b><small>{percent(rev_pct)}</small></div>
              <div><span data-i18n="filterReject"></span><b>{rejected}</b><small>{percent(rej_pct)}</small></div>
            </div>
          </details>
        </div>
      </div>
      <label class="search"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0"/></svg><input type="search" id="searchInput" aria-label="Search photos"/><kbd aria-hidden="true">/</kbd></label>
      <div class="actions">
        <details id="langBar">
          <summary aria-label="Language"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0M3 12h18M12 2.5c-5 4-5 15 0 19 5-4 5-15 0-19"/></svg><span></span><svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg></summary>
          <div class="sheet">
            <button data-lang="en" lang="en">English</button>
            <button data-lang="zh-TW" lang="zh-TW">繁體中文</button>
            <button data-lang="zh-CN" lang="zh-CN">简体中文</button>
            <button data-lang="ja" lang="ja">日本語</button>
          </div>
        </details>
        <button id="copyKeepBtn"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 9h11v12H9z M15 6V3H4v13h2"/></svg><span data-i18n="btnCopyKeep"></span></button>
        <button id="exportCsvBtn"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg><span data-i18n="btnExportCsv"></span></button>
      </div>
    </header>
    <details class="review-notice" id="reviewNotice">
      <summary><span data-i18n="reviewWarning">Automated suggestions only. Back up originals and review before deleting.</span>
        <span class="notice-more" data-i18n="noticeMore">Privacy &amp; terms</span></summary>
      <p data-i18n="reviewLimits">Results may be inaccurate. Review before editing or publishing.</p>
      <p data-i18n="reviewPrivacy">Keep this report and signed links private.</p>
      <p data-i18n="reviewTerms">Applicable contract terms and mandatory legal rights are unchanged.</p>
    </details>
    {partial_notice}
    <div class="toolbar">
      <nav class="filters" aria-label="Photo filters">
        <button data-filter="all" style="--tone:var(--gold)" aria-pressed="true" class="active"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5a1 1 0 0 1 1-1h16a1 1 0 0 1 1 1v12H3z M6 21h12 M3 14l5-5 6 6 3-3 4 4 M15 8h.1"/></svg><span data-i18n="filterAll"></span><b>{len(items)}</b></button>
        <button data-filter="keep" style="--tone:var(--keep)" aria-pressed="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 21V4q4-2 8 0t7 0v10q-3 2-7 0t-8 0"/></svg><span data-i18n="filterKeep"></span><b>{kept}</b></button>
        <button data-filter="review" style="--tone:var(--review)" aria-pressed="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2"/></svg><span data-i18n="filterReview"></span><b>{review}</b></button>
        <button data-filter="reject" style="--tone:var(--reject)" aria-pressed="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 5l14 14M19 5 5 19"/></svg><span data-i18n="filterReject"></span><b>{rejected}</b></button>
        <button data-filter="dup" style="--tone:var(--dup)" aria-pressed="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4h14v13H7zM3 8v13h14"/></svg><span data-i18n="filterDup"></span><b>{duplicates}</b></button>
        <button data-filter="error" style="--tone:var(--muted)" aria-pressed="false"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3 1.8 20h20.4L12 3Zm0 6v4m0 3.5h.01"/></svg><span data-i18n="errorLabel"></span><b>{sum(i.get('verdict') == 'error' for i in items)}</b></button>
      </nav>
      <div class="tools">
        <label class="choice"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7h4m4 0h10M3 17h10m4 0h4M7 4h4v6H7zM13 14h4v6h-4z"/></svg>
          <select id="warningFilter"></select>
        </label>
        <label class="choice"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M7 4v16m-4-4 4 4 4-4M13 5h8m-8 5h6m-6 5h4"/></svg>
          <select id="sortSelect">
            <option value="index" data-i18n="sortOrig">Sort: Original Order</option>
            <option value="score-desc" data-i18n="sortHigh">Sort: Highest Score</option>
            <option value="score-asc" data-i18n="sortLow">Sort: Lowest Score</option>
            <option value="sharp-desc" data-i18n="sortSharp">Sort: Sharpest First</option>
            <option value="exp-desc" data-i18n="sortExp">Sort: Best Exposure</option>
          </select>
        </label>
        <button id="fit" aria-pressed="false"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M7 8h10v8H7z"/></svg><span data-i18n="fitLabel"></span></button>
        <button id="detailsToggle" aria-pressed="false"><svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V9m6 10V4m6 15v-7m5 7V7"/></svg><span data-i18n="showStats"></span></button>
      </div>
      <div class="tuning">
        <div class="view" role="group" aria-label="Preview size">
          <button data-size="wide" aria-pressed="true"><svg aria-hidden="true" width="18" height="16" viewBox="0 0 18 16" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="1" y="2" width="16" height="12" rx="2"/><path d="M8 2v12m2-8h5m-5 4h4"/></svg></button>
          <button data-size="small" aria-pressed="false"><svg width="17" height="17" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><rect x="0.80" y="0.80" width="3.40" height="3.40" rx=".7"/><rect x="5.80" y="0.80" width="3.40" height="3.40" rx=".7"/><rect x="10.80" y="0.80" width="3.40" height="3.40" rx=".7"/><rect x="15.80" y="0.80" width="3.40" height="3.40" rx=".7"/><rect x="0.80" y="5.80" width="3.40" height="3.40" rx=".7"/><rect x="5.80" y="5.80" width="3.40" height="3.40" rx=".7"/><rect x="10.80" y="5.80" width="3.40" height="3.40" rx=".7"/><rect x="15.80" y="5.80" width="3.40" height="3.40" rx=".7"/><rect x="0.80" y="10.80" width="3.40" height="3.40" rx=".7"/><rect x="5.80" y="10.80" width="3.40" height="3.40" rx=".7"/><rect x="10.80" y="10.80" width="3.40" height="3.40" rx=".7"/><rect x="15.80" y="10.80" width="3.40" height="3.40" rx=".7"/><rect x="0.80" y="15.80" width="3.40" height="3.40" rx=".7"/><rect x="5.80" y="15.80" width="3.40" height="3.40" rx=".7"/><rect x="10.80" y="15.80" width="3.40" height="3.40" rx=".7"/><rect x="15.80" y="15.80" width="3.40" height="3.40" rx=".7"/></svg></button>
          <button data-size="medium" aria-pressed="false"><svg width="17" height="17" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><rect x="0.80" y="0.80" width="5.07" height="5.07" rx=".7"/><rect x="7.47" y="0.80" width="5.07" height="5.07" rx=".7"/><rect x="14.13" y="0.80" width="5.07" height="5.07" rx=".7"/><rect x="0.80" y="7.47" width="5.07" height="5.07" rx=".7"/><rect x="7.47" y="7.47" width="5.07" height="5.07" rx=".7"/><rect x="14.13" y="7.47" width="5.07" height="5.07" rx=".7"/><rect x="0.80" y="14.13" width="5.07" height="5.07" rx=".7"/><rect x="7.47" y="14.13" width="5.07" height="5.07" rx=".7"/><rect x="14.13" y="14.13" width="5.07" height="5.07" rx=".7"/></svg></button>
          <button data-size="large" aria-pressed="false"><svg width="17" height="17" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true"><rect x="0.80" y="0.80" width="8.40" height="8.40" rx=".7"/><rect x="10.80" y="0.80" width="8.40" height="8.40" rx=".7"/><rect x="0.80" y="10.80" width="8.40" height="8.40" rx=".7"/><rect x="10.80" y="10.80" width="8.40" height="8.40" rx=".7"/></svg></button>
        </div>
        <nav class="pager" aria-label="Pages">
          <select id="pageSize" aria-label="Photos per page"><option>12</option><option selected>24</option><option>48</option></select>
          <button id="prevPage" aria-label="Previous"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M15 5l-7 7 7 7"/></svg></button><output id="pageStatus" aria-live="polite"></output>
          <button id="nextPage" aria-label="Next"><svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M9 5l7 7-7 7"/></svg></button>
        </nav>
      </div>
    </div>
    <div class="result-strip">
      <output id="matched" aria-live="polite"></output>
      <button id="clearFilters" hidden></button>
    </div>
    <div id="empty" data-i18n="emptyLabel" hidden></div>
    <main class="grid" id="cardGrid"></main>
    <nav id="bottomPager" aria-label="Pages" hidden>
      <button id="backTop" aria-label="Back to top">↑</button>
      <button id="backPage" aria-label="Previous">‹</button>
      <span id="pageNumber"></span>
      <button id="forwardPage" aria-label="Next">›</button>
    </nav>
    <aside id="selection" hidden>
      <span role="status"><span data-i18n="chosen"></span> <b id="pickCount"></b></span>
      <span data-i18n="temporary"></span>
      <button id="compareBtn" data-i18n="compare"></button>
      <button id="exportPicks" data-i18n="savePicks"></button>
    </aside>
    <template id="cardSource">{card_source}</template>
  </div>

  <dialog id="comparison" aria-labelledby="compareTitle">
    <div class="compare-top">
      <h2 id="compareTitle" data-i18n="compare"></h2>
      <button id="closeComparison" autofocus data-i18n="done"></button>
    </div>
    <div id="pairs"></div>
  </dialog>

  <div class="toast" id="toast" role="status"></div>

  <div class="modal" id="lightbox" role="dialog" aria-modal="true" aria-labelledby="lightboxCaption">
    <div class="lb-top">
      <span id="lightboxCaption"></span>
      <button id="lbPick" class="pick" aria-pressed="false" aria-keyshortcuts="P">{select_icon}<span data-i18n="pick"></span></button>
      <button class="action-btn" id="lbCloseBtn">✕ ESC</button>
    </div>
    <div class="lb-stage">
      <button class="lb-nav" id="lbPrev" aria-label="Previous">‹</button>
      <div class="photo-stage"><img id="lightboxImg" src="" alt="" /><svg id="guides" aria-hidden="true"></svg></div>
      <button class="lb-nav" id="lbNext" aria-label="Next">›</button>
    </div>
    <div class="guide-box"><div id="photoModes"></div><div id="guideNote" aria-live="polite"></div></div>
    <div class="lb-meta" id="lightboxMeta"></div>
  </div>

  <script nonce="{nonce}">
    const REPORT_DATA = {client_payload};

    const I18N = {{
      'en': {{
        reviewWarning: "Automated suggestions only. Back up originals and review before deleting.",
        noticeMore: "Privacy & terms",
        reviewLimits: "Scores can miss problems or flag good photos. Check the original before editing, publishing or making commercial decisions. A rejection never deletes a file.",
        reviewPrivacy: "Only submit images you have the right to process. This file can contain previews, filenames, links and camera data for the entire batch, even when filtered. Anyone with the signed report link may be able to open it. Keep the file, links and exports private.",
        reviewTerms: "Applicable service terms govern warranties and liability, including the Apify Standard Actor Contract where it applies. Mandatory rights remain unchanged. See the Actor README for storage and removal instructions.",
        title: 'Photo review', wide: 'Side by side', inputLabel: 'Inputs', doneLabel: 'Analyzed', errorLabel: 'Errors', fitLabel: 'Fill', showStats: 'Analysis', details: 'Details', emptyLabel: 'No matching photos', small: 'Compact', medium: 'Standard', large: 'Large',
        batchGrade: 'GRADE', modeLabel: 'MODE', distTitle: 'Batch Quality Distribution',
        btnCopyKeep: 'Copy keep list', btnExportCsv: 'Export all CSV',
        pick: 'Select', chosen: 'Selected', compare: 'Review picks', savePicks: 'Selected CSV',
        done: 'Done', temporary: 'Export before closing or reloading.', copyUrl: 'Copy URL', copyFailed: 'Copy failed. Check clipboard permissions.',
        kpiTotal: 'Total Audited', kpiKeep: 'Keep candidate', kpiReview: 'Review', kpiReject: 'Reject (Cull)',
        kpiDup: 'Burst Clusters', kpiAvg: 'Avg Quality', dHashSub: '64-bit dHash',
        filterAll: 'All', filterKeep: 'Keep', filterReview: 'Review', filterReject: 'Reject', filterDup: 'Similar',
        searchPlaceholder: 'Search filenames, SKUs or cameras', sortLabel: 'Sort by',
        sortOrig: 'Original Order', sortHigh: 'Highest Score', sortLow: 'Lowest Score',
        sortSharp: 'Sharpest First', sortExp: 'Best Exposure',
        noPreview: 'No preview available', noExif: 'No EXIF', histLabel: 'HISTOGRAM',
        scoreSharpness: 'Sharpness', scoreExposure: 'Exposure', scoreNoise: 'Noise Clean',
        scoreColor: 'Color', scoreComposition: 'Composition', scoreResolution: 'Resolution',
        specExp: 'Exposure', specClip: 'Hi / Lo Clip', specWhiteBg: 'White BG', specTone: 'WB / Tone',
        colSubject: 'Subject', colBackground: 'Background', colAccent: 'Accent', colOverall: 'Overall',
        wheelSubj: 'Subj', wheelBg: 'BG', wheelTgt: 'Grade', recipeLbl: 'LR Recipe:',
        passedAll: '✓ No issues flagged', adviceTitle: 'Studio Diagnostics & Advice',
        copiedToast: 'Copied to clipboard!',
        verdicts: {{ keep: '✓ KEEP', review: '⚠ REVIEW', reject: '✕ REJECT', error: 'ERROR' }},
        expMap: {{ well_exposed: 'Balanced overall', overexposed: 'Overexposed', underexposed: 'Underexposed', low_contrast: 'Flat Contrast' }},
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
          if (!tips.length) tips.push("No issues flagged");
          return tips;
        }}
      }},
      'zh-TW': {{
        reviewWarning: "評分僅供參考。請備份原相，刪除前逐張覆核。",
        noticeMore: "私隱與免責聲明",
        reviewLimits: "自動分析可能誤判或漏報。「淘汰」不會刪除檔案。修圖、發佈或作出商業決定前，請先檢查原相。",
        reviewPrivacy: "只可提交有權處理的相片。即使已篩選，這份報告仍可能包含整批縮圖、檔名、網址及拍攝資料。取得簽名連結的人可能免登入開啟報告，請妥善保管檔案、連結和匯出資料。",
        reviewTerms: "保證及責任限制按適用服務條款（包括適用時的 Apify 標準合約）處理，不影響法定權利。資料保留及移除方法見 Actor 使用說明。",
        title: '相片篩選與分析', wide: '橫排', inputLabel: '輸入', doneLabel: '已分析', errorLabel: '讀取失敗', fitLabel: '填滿相框', showStats: '全部分析', details: '詳細分析', emptyLabel: '沒有符合條件的相片', small: '緊密', medium: '標準', large: '大圖',
        batchGrade: '總評級', modeLabel: '模式', distTitle: '批次質素分佈比例',
        btnCopyKeep: '複製保留清單', btnExportCsv: '匯出全部 CSV',
        pick: '選取', chosen: '已選', compare: '比較已選', savePicks: '匯出已選 CSV',
        done: '完成', temporary: '關閉或重新載入前，請先匯出。', copyUrl: '複製連結', copyFailed: '複製失敗，請檢查剪貼簿權限。',
        kpiTotal: '審核總數', kpiKeep: '建議保留', kpiReview: '待覆核', kpiReject: '淘汰 (篩走)',
        kpiDup: '連拍重複組', kpiAvg: '平均質素分', dHashSub: '64-bit 感知哈希',
        filterAll: '全部', filterKeep: '保留', filterReview: '待覆核', filterReject: '淘汰', filterDup: '相似相片',
        searchPlaceholder: '搜尋檔名、貨號、相機或問題', sortLabel: '排序方式',
        sortOrig: '原始順序', sortHigh: '最高分優先', sortLow: '最低分優先',
        sortSharp: '最銳利優先', sortExp: '最佳曝光優先',
        noPreview: '無預覽圖', noExif: '無 EXIF', histLabel: 'RGB 直方圖',
        scoreSharpness: '銳利度', scoreExposure: '曝光動態', scoreNoise: '噪點純淨',
        scoreColor: '色彩表現', scoreComposition: '構圖平衡', scoreResolution: '解像度',
        specExp: '曝光狀態', specClip: '高光/暗部溢位', specWhiteBg: '純白底率', specTone: '色溫估計',
        colSubject: '主體顏色', colBackground: '背景顏色', colAccent: '點綴強調色', colOverall: '整體色調',
        wheelSubj: '主體', wheelBg: '背景', wheelTgt: '調色', recipeLbl: '修圖參數：',
        passedAll: '✓ 未發現問題', adviceTitle: '智能診斷與修圖建議',
        copiedToast: '已複製到剪貼簿！',
        verdicts: {{ keep: '✓ 保留', review: '⚠ 待覆核', reject: '✕ 淘汰', error: '錯誤' }},
        expMap: {{ well_exposed: '整體曝光均衡', overexposed: '高光過曝', underexposed: '暗部欠曝', low_contrast: '反差偏低' }},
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
          if (!tips.length) tips.push("未偵測到問題");
          return tips;
        }}
      }},
      'zh-CN': {{
        reviewWarning: "评分仅供参考。请备份原图，删除前逐张复核。",
        noticeMore: "隐私与免责声明",
        reviewLimits: "自动分析可能误判或漏报。“淘汰”不会删除文件。修图、发布或作出商业决定前，请先检查原图。",
        reviewPrivacy: "只可提交有权处理的照片。即使已筛选，这份报告仍可能包含整批缩略图、文件名、网址和拍摄信息。持有签名链接的人可能无需登录即可打开报告，请妥善保管文件、链接和导出数据。",
        reviewTerms: "保证及责任限制按适用服务条款（包括适用时的 Apify 标准合同）处理，不影响法定权利。数据保留及移除方法见 Actor 使用说明。",
        title: '照片筛选与分析', wide: '横排', inputLabel: '输入', doneLabel: '已分析', errorLabel: '读取失败', fitLabel: '填满相框', showStats: '全部分析', details: '详细分析', emptyLabel: '没有符合条件的照片', small: '紧凑', medium: '标准', large: '大图',
        batchGrade: '总评级', modeLabel: '模式', distTitle: '批次质量分布比例',
        btnCopyKeep: '复制保留清单', btnExportCsv: '导出全部 CSV',
        pick: '选择', chosen: '已选', compare: '比较已选', savePicks: '导出已选 CSV',
        done: '完成', temporary: '关闭或刷新前，请先导出。', copyUrl: '复制链接', copyFailed: '复制失败，请检查剪贴板权限。',
        kpiTotal: '审核总数', kpiKeep: '建议保留', kpiReview: '待复核', kpiReject: '淘汰 (剔除)',
        kpiDup: '连拍重复组', kpiAvg: '平均质量分', dHashSub: '64-bit 感知哈希',
        filterAll: '全部', filterKeep: '保留', filterReview: '待复核', filterReject: '淘汰', filterDup: '相似照片',
        searchPlaceholder: '搜索文件名、货号、相机或问题', sortLabel: '排序方式',
        sortOrig: '原始顺序', sortHigh: '最高分优先', sortLow: '最低分优先',
        sortSharp: '最清晰优先', sortExp: '最佳曝光优先',
        noPreview: '无预览图', noExif: '无 EXIF', histLabel: 'RGB 直方图',
        scoreSharpness: '清晰度', scoreExposure: '曝光动态', scoreNoise: '噪点纯净',
        scoreColor: '色彩表现', scoreComposition: '构图平衡', scoreResolution: '分辨率',
        specExp: '曝光状态', specClip: '高光/暗部溢出', specWhiteBg: '纯白底率', specTone: '色温估计',
        colSubject: '主体颜色', colBackground: '背景颜色', colAccent: '点缀强调色', colOverall: '整体色调',
        wheelSubj: '主体', wheelBg: '背景', wheelTgt: '调色', recipeLbl: '修图参数：',
        passedAll: '✓ 未发现问题', adviceTitle: '智能诊断与修图建议',
        copiedToast: '已复制到剪贴板！',
        verdicts: {{ keep: '✓ 保留', review: '⚠ 待复核', reject: '✕ 淘汰', error: '错误' }},
        expMap: {{ well_exposed: '整體曝光均衡', overexposed: '高光过曝', underexposed: '暗部欠曝', low_contrast: '反差偏低' }},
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
          if (!tips.length) tips.push("未检测到问题");
          return tips;
        }}
      }},
      'ja': {{
        reviewWarning: "判定は参考情報です。原本をバックアップし、削除前に必ずご確認ください。",
        noticeMore: "プライバシーと免責事項",
        reviewLimits: "誤判定や見落としがあり得ます。「不採用」でもファイルは削除されません。編集、公開、業務上の判断の前に原本をご確認ください。",
        reviewPrivacy: "処理する権利のある写真のみを送信してください。絞り込み後もレポートには全件のプレビュー、ファイル名、URL、撮影情報が含まれることがあります。署名付きリンクがあればログインせずに閲覧できる場合があります。ファイル、リンク、出力データの共有にご注意ください。",
        reviewTerms: "保証と責任の範囲は、該当する場合の Apify 標準契約を含む適用規約に従います。法律上の権利は制限されません。保存と削除については Actor の説明をご覧ください。",
        title: '写真セレクト', wide: '横並び', inputLabel: '入力', doneLabel: '分析済み', errorLabel: 'エラー', fitLabel: '枠に合わせる', showStats: '全ての分析', details: '分析詳細', emptyLabel: '該当する写真はありません', small: '小', medium: '標準', large: '大',
        batchGrade: '総合評価', modeLabel: 'モード', distTitle: 'バッチ品質分布',
        btnCopyKeep: '採用リストをコピー', btnExportCsv: '全件CSV出力',
        pick: '選択', chosen: '選択中', compare: '選択を比較', savePicks: '選択分のCSV',
        done: '完了', temporary: '閉じる前や再読み込み前に書き出してください。', copyUrl: 'URLをコピー', copyFailed: 'コピーできません。権限を確認してください。',
        kpiTotal: '監査枚数', kpiKeep: '採用候補', kpiReview: '要確認', kpiReject: '不採用 (除外)',
        kpiDup: '類似写真', kpiAvg: '平均スコア', dHashSub: '64-bit dHash',
        filterAll: 'すべて', filterKeep: '採用', filterReview: '要確認', filterReject: '不採用', filterDup: '類似写真',
        searchPlaceholder: 'ファイル名、SKU、カメラで検索', sortLabel: '並び替え',
        sortOrig: '元の順', sortHigh: '高スコア順', sortLow: '低スコア順',
        sortSharp: 'シャープ順', sortExp: '適正露出順',
        noPreview: 'プレビューなし', noExif: 'EXIFなし', histLabel: 'RGBヒストグラム',
        scoreSharpness: 'シャープネス', scoreExposure: '露出レンジ', scoreNoise: 'ノイズ耐性',
        scoreColor: '色彩評価', scoreComposition: '構図バランス', scoreResolution: '解像度',
        specExp: '露出判定', specClip: '白飛び/黒潰れ', specWhiteBg: '白背景率', specTone: '色温度推定',
        colSubject: '被写体の色', colBackground: '背景の色', colAccent: 'アクセント色', colOverall: '全体トーン',
        wheelSubj: '被写体', wheelBg: '背景', wheelTgt: '調色', recipeLbl: '現像レシピ:',
        passedAll: '✓ 問題は検出されませんでした', adviceTitle: 'スタジオ診断・現像アドバイス',
        copiedToast: 'クリップボードにコピーしました！',
        verdicts: {{ keep: '✓ 採用', review: '⚠ 要確認', reject: '✕ 不採用', error: 'エラー' }},
        expMap: {{ well_exposed: '全体は適正露出', overexposed: '露出オーバー', underexposed: '露出アンダー', low_contrast: '低コントラスト' }},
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
          if (!tips.length) tips.push("問題は検出されませんでした");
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

      document.querySelector('#langBar summary span').textContent =
        ({{en:'EN','zh-TW':'繁中','zh-CN':'简中',ja:'日本語'}})[currentLang];
      document.querySelectorAll('#langBar button').forEach(b =>
        b.setAttribute('aria-pressed', String(b.dataset.lang === currentLang)));
      document.getElementById('sortSelect').setAttribute('aria-label', t.sortLabel);
      for (const id of ['fit', 'detailsToggle', 'copyKeepBtn', 'exportCsvBtn']) {{
        const btn = document.getElementById(id);
        btn.title = t[btn.querySelector('[data-i18n]').dataset.i18n];
        btn.setAttribute('aria-label', btn.title);
      }}
      document.querySelectorAll('[data-i18n]').forEach(el => {{
        const k = el.dataset.i18n;
        if (t[k]) el.textContent = t[k];
      }});
      const searchEl = document.getElementById('searchInput');
      searchEl.placeholder = t.searchPlaceholder;
      searchEl.setAttribute('aria-label', t.searchPlaceholder);

      document.querySelectorAll('.view button').forEach(b => {{
        b.title = t[b.dataset.size];
        b.setAttribute('aria-label', b.title);
      }});
      document.querySelectorAll('[data-verdict-badge]').forEach(el => {{
        const v = el.dataset.verdictBadge;
        el.textContent = ({{keep:t.filterKeep, review:t.filterReview, reject:t.filterReject, error:t.errorLabel}})[v] || v;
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
      renderDiagnostics();
      grid.querySelectorAll('.card').forEach(card => {{
        const i = Number(card.dataset.index) - 1;
        updatePick(card.querySelector('.pick'), i);
        const copy = card.querySelector('.copy-url');
        copy.title = t.copyUrl;
        copy.setAttribute('aria-label', t.copyUrl);
      }});
    }}

    const grid = document.getElementById('cardGrid');
    const source = document.getElementById('cardSource').content;
    const cards = Array.from(source.querySelectorAll('.card'));
    const photo = i => cardsByIndex[i].querySelector('.preview-img')?.getAttribute('src');
    const cardsByIndex = cards.slice();

    // Reuse embedded previews. The album cover stays the same when filters change.
    const cover = document.querySelector('.prints');
    const picks = cards.filter(c => c.dataset.verdict === 'keep' && c.querySelector('.preview-img'));
    const covers = (picks.length ? picks : cards.filter(c => c.querySelector('.preview-img'))).slice(0, 3);
    if (covers.length) {{
      // Lay the middle print on top of the two angled edges.
      if (covers.length === 3) covers.push(covers.splice(1, 1)[0]);
      cover.replaceChildren(...covers.map(c => {{
        const img = c.querySelector('.preview-img').cloneNode();
        img.className = '';
        img.alt = '';
        img.loading = 'eager';
        return img;
      }}));
    }}
    const cameras = new Set(REPORT_DATA.items.map(it => it.cameraModel).filter(Boolean));
    if (cameras.size === 1) document.querySelector('.camera').textContent = [...cameras][0];
    const perPage = document.getElementById('pageSize');
    const prev = document.getElementById('prevPage');
    const next = document.getElementById('nextPage');
    const wrap = document.querySelector('.wrap');
    const expand = document.getElementById('detailsToggle');
    function showAnalysis(card, value) {{
      card.querySelector('.analysis').hidden = !value;
      card.querySelector('.inspect').setAttribute('aria-expanded', String(value));
    }}
    cards.forEach(card => card.querySelector('.inspect').onclick = () => {{
      showAnalysis(card, card.querySelector('.analysis').hidden);
      expand.setAttribute('aria-pressed', String(cards.every(c => !c.querySelector('.analysis').hidden)));
    }});
    expand.onclick = () => {{
      const show = expand.getAttribute('aria-pressed') !== 'true';
      expand.setAttribute('aria-pressed', String(show));
      cards.forEach(c => showAnalysis(c, show));
    }};
    document.querySelectorAll('.view button').forEach(b => b.onclick = () => {{
      wrap.dataset.size = b.dataset.size;
      document.querySelectorAll('.view button').forEach(other => other.setAttribute('aria-pressed', String(other === b)));
    }});
    document.getElementById('fit').onclick = e => {{
      e.currentTarget.setAttribute('aria-pressed', String(wrap.classList.toggle('fill')));
    }};
    let page = 0;
    let matches = [];
    function renderPage() {{
      const size = Number(perPage.value);
      const pages = Math.ceil(matches.length / size);
      page = Math.max(0, Math.min(page, pages - 1));
      grid.replaceChildren(...matches.slice(page * size, (page + 1) * size));
      prev.disabled = page === 0;
      next.disabled = page + 1 >= pages;
      document.getElementById('pageStatus').textContent = (pages ? page + 1 : 0) + ' / ' + pages;
      document.getElementById('bottomPager').hidden = pages <= 1;
      document.getElementById('pageNumber').textContent = document.getElementById('pageStatus').textContent;
      document.getElementById('backPage').disabled = prev.disabled;
      document.getElementById('forwardPage').disabled = next.disabled;
      document.getElementById('empty').hidden = matches.length > 0;
      applyLang(currentLang);
    }}
    document.getElementById('backTop').onclick = () => window.scrollTo(0,0);
    function turnPage(button) {{
      button.click();
      document.querySelector('.toolbar').scrollIntoView();
      button.focus({{preventScroll:true}});
    }}
    document.getElementById('backPage').onclick = () => turnPage(prev);
    document.getElementById('forwardPage').onclick = () => turnPage(next);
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
        return matchFilter && matchQuery && includePhoto(c);
      }});
      renderPage();
    }}

    document.querySelectorAll('#langBar button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        applyLang(btn.dataset.lang);
        const picker = btn.closest('details');
        picker.open = false;
        picker.querySelector('summary').focus();
      }});
    }});

    const menus = document.querySelectorAll('header details');
    function dismissMenus(e) {{
      menus.forEach(menu => {{
        if (!menu.contains(e.target)) menu.open = false;
      }});
    }}
    document.addEventListener('click', dismissMenus);
    document.addEventListener('focusin', dismissMenus);
    document.addEventListener('keydown', e => {{
      if (e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || wrap.inert || comparison.open) return;
      if (e.key === 'Escape') {{
        menus.forEach(menu => {{
          if (menu.open) {{
            menu.open = false;
            menu.querySelector('summary').focus();
          }}
        }});
      }} else if (e.key === '/' && !e.target.matches('input,select,textarea')) {{
        e.preventDefault();
        document.getElementById('searchInput').focus();
      }}
    }});

    document.querySelectorAll('.filters button').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        activeFilter = btn.dataset.filter;
        document.querySelectorAll('.filters button').forEach(b => b.setAttribute('aria-pressed', String(b === btn)));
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

    async function copyText(text, message) {{
      try {{
        await navigator.clipboard.writeText(text);
        showToast(message);
      }} catch (_) {{
        showToast(I18N[currentLang].copyFailed);
      }}
    }}
    source.querySelectorAll('.copy-hex').forEach(el => {{
      el.onclick = () => copyText(el.dataset.hex, el.dataset.hex);
    }});
    source.querySelectorAll('.copy-url').forEach(el => {{
      el.onclick = () => copyText(el.dataset.url);
    }});
    const keepList = REPORT_DATA.items.filter(it => it.verdict === 'keep').map(it => it.url);
    const copyKeep = document.getElementById('copyKeepBtn');
    copyKeep.disabled = !keepList.length;
    copyKeep.onclick = () => copyText(keepList.join('\\n'));

    function csvCell(value) {{
      let text = String(Array.isArray(value) ? value.join('|') : value ?? '');
      if (typeof value !== 'number' && /^[\\s\\u0000-\\u001f\\uFEFF]*[=+@＝＋－＠-]/u.test(text)) text = "'" + text;
      return '"' + text.replaceAll('"','""') + '"';
    }}

    function exportCsv(items, filename) {{
      const cols = ['sku','variantId','productRank','productFillPct','subjectAreaPct','subjectBoxPct','isExactDuplicate','sha256','url','verdict','overallScore','qualityGrade','sharpnessScore','exposureScore','colorHarmony','kelvinEstimate','duplicateGroupId','isBestInGroup','photographyWarnings','frameHighlightPct','frameShadowPct','tiltDegrees','rotationCorrectionDeg','tiltConfidence','thirdsDistancePct','headroomPct','globalExposureScore'];
      const rows = [cols.join(',')];
      items.forEach(it => {{
        rows.push(cols.map(k => csvCell(it[k])).join(','));
      }});
      const blob = new Blob([rows.join('\\n')], {{ type: 'text/csv;charset=utf-8;' }});
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = filename;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }}
    const exportAll = document.getElementById('exportCsvBtn');
    exportAll.disabled = !cards.length;
    exportAll.onclick = () => exportCsv(REPORT_DATA.items, 'photo-quality-audit.csv');
    {Path(__file__).with_name('selection.js').read_text(encoding='utf8')}

    // Darkroom Lightbox with keyboard navigation
    const modal = document.getElementById('lightbox');
    const modalImg = document.getElementById('lightboxImg');
    const modalCap = document.getElementById('lightboxCaption');
    const modalMeta = document.getElementById('lightboxMeta');

    function openLightbox(i) {{
      const cur = REPORT_DATA.items[i];
      if (!cur || !photo(i)) return;
      lbIndex = i;
      lbPick.hidden = cur.verdict === 'error';
      updatePick(lbPick, i);
      modalImg.src = photo(i);
      modalCap.textContent = `#${{i + 1}} ${{cur.shortName}} — ${{cur.overallScore ?? '—'}}/100 (${{cur.qualityGrade || '—'}})`;
      const exifParts = [cur.cameraModel, cur.lensModel, cur.focalLengthMm ? cur.focalLengthMm + 'mm' : null, cur.fNumber ? 'f/' + cur.fNumber : null, cur.shutterSpeed, cur.iso ? 'ISO ' + cur.iso : null].filter(Boolean);
      modalMeta.textContent = exifParts.join(' · ') || cur.url;
      modal.classList.add('open');
      drawGuides();
      wrap.inert = true;
      document.getElementById('lbCloseBtn').focus();
    }}

    function closeLightbox() {{
      modal.classList.remove('open');
      wrap.inert = false;
      const pos = matches.indexOf(cardsByIndex[lbIndex]);
      if (pos >= 0) {{
        page = Math.floor(pos / Number(perPage.value));
        renderPage();
        cardsByIndex[lbIndex].querySelector('.preview-wrap').focus();
      }}
    }}

    function stepLightbox(dir) {{
      const valid = matches.map(c => Number(c.dataset.index) - 1).filter(i => photo(i));
      if (!valid.length) return;
      const p = valid.indexOf(lbIndex);
      const nextIdx = valid[(p + dir + valid.length) % valid.length];
      openLightbox(nextIdx);
    }}

    let touchStart = null;
    modal.addEventListener('touchstart', e => {{
      touchStart = e.touches.length === 1 ? e.touches[0] : null;
    }}, {{passive:true}});
    modal.addEventListener('touchend', e => {{
      if (!touchStart || e.touches.length) return;
      const dx = e.changedTouches[0].clientX - touchStart.clientX;
      const dy = e.changedTouches[0].clientY - touchStart.clientY;
      if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy)*1.5) stepLightbox(dx < 0 ? 1 : -1);
      touchStart = null;
    }});
    source.querySelectorAll('.preview-wrap[data-lb-idx]').forEach(el => {{
      el.addEventListener('click', () => openLightbox(parseInt(el.dataset.lbIdx, 10)));
    }});
    document.getElementById('lbPrev').addEventListener('click', (e) => {{ e.stopPropagation(); stepLightbox(-1); }});
    document.getElementById('lbNext').addEventListener('click', (e) => {{ e.stopPropagation(); stepLightbox(1); }});
    document.getElementById('lbCloseBtn').addEventListener('click', () => closeLightbox());
    modal.addEventListener('click', (e) => {{ if (e.target === modal) closeLightbox(); }});
    document.addEventListener('keydown', (e) => {{
      if (!modal.classList.contains('open')) return;
      if (e.key === 'Escape') closeLightbox();
      if (!e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat && (e.key === 'p' || e.key === 'P')) lbPick.click();
      if (e.key === 'ArrowLeft') stepLightbox(-1);
      if (e.key === 'ArrowRight') stepLightbox(1);
    }});

    {Path(__file__).with_name('overlays.js').read_text(encoding='utf8')}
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
