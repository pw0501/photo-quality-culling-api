import os
import shutil
import subprocess

import pytest

from src.report import build_html_report


def chrome_path():
    return os.environ.get('CHROME_BIN') or shutil.which('google-chrome') or shutil.which('chromium')


def test_report_navigation(tmp_path):
    chrome = chrome_path()
    if not chrome:
        pytest.skip("Chrome required for browser test")
    rows = [dict(url=f"https://example.org/p{i}.jpg", overallScore=i % 100,
                 verdict="review" if i == 124 else "keep") for i in range(125)]
    rows[0].update(duplicateGroupId='group-A', sku='blue')
    rows[24].update(duplicateGroupId='group-A', sku='green', url=rows[0]['url'])
    rows[25].update(verdict='error')
    report = build_html_report(rows, {}, {r["url"]: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==" for r in rows})
    script = """
    <script>
    const get = id => document.getElementById(id);
    const verify = (ok, name) => { if (!ok) throw Error(name); };
    try {
      verify(csvCell('  =test') === '"\\'  =test"' && csvCell(-2) === '"-2"', 'csv safety');
      verify(csvCell('a"b') === '"a""b"', 'csv quotes');
      const cards = get('cardGrid');
      verify(cards.children.length === 24, 'initial');
      verify(document.querySelector('[data-filter="dup"] b').textContent === '2', 'similar photo count');
      verify(get('selection').hidden, 'no initial selection');
      cards.querySelector('.pick').click();
      get('forwardPage').click();
      verify(!cards.children[1].querySelector('.pick'), 'error unavailable');
      cards.querySelector('.pick').click();
      verify(get('pickCount').textContent === '2', 'same URL distinct products');
      verify(cards.firstElementChild.dataset.index === '25', 'bottom next');
      get('backPage').click();
      verify(cards.firstElementChild.dataset.index === '1', 'bottom previous');
      get('nextPage').click();
      verify(cards.firstElementChild.dataset.index === '25', 'next');
      get('pageSize').value='12';
      get('pageSize').dispatchEvent(new Event('change'));
      verify(cards.children.length === 12, 'resize');
      get('sortSelect').value='score-desc';
      get('sortSelect').dispatchEvent(new Event('change'));
      verify(cards.firstElementChild.dataset.index === '100', 'sort');
      get('searchInput').value='p124.jpg';
      get('searchInput').dispatchEvent(new Event('input'));
      verify(cards.children.length === 1, 'search');
      cards.querySelector('[data-lb-idx]').click();
      verify(get('lightboxCaption').textContent.includes('p124.jpg'), 'preview');
      document.dispatchEvent(new KeyboardEvent('keydown',{key:'p'}));
      verify(get('lbPick').getAttribute('aria-pressed')==='true', 'keyboard pick');
      get('lbCloseBtn').click();
      verify(cards.querySelector('.pick').getAttribute('aria-pressed')==='true', 'return from lightbox');
      document.querySelector('[data-filter="keep"]').click();
      verify(cards.children.length === 0, 'filter');
      document.querySelector('[data-lang="zh-TW"]').click();
      get('compareBtn').click();
      const pairs = get('pairs');
      verify(get('comparison').open && pairs.children.length===3, 'compare across filters');
      verify(pairs.querySelector('.subbars').textContent.includes('銳利度'), 'comparison language');
      pairs.querySelector('.pick').click();
      verify(get('pickCount').textContent === '2', 'remove from picks');
      get('closeComparison').click();
      let csv, filename;
      window.Blob = class { constructor(parts) { csv=parts[0]; } };
      URL.createObjectURL = () => 'blob:fixture';
      HTMLAnchorElement.prototype.click = function() { filename=this.download; };
      get('exportPicks').click();
      const lines = csv.split('\\n');
      verify(filename==='photo-selection.csv' && lines.length===3, 'selected count');
      verify(lines[1].includes('green') && lines[2].includes('p124.jpg') && !csv.includes('blue'), 'selected order');
      get('exportCsvBtn').click();
      verify(filename==='photo-quality-audit.csv' && csv.split('\\n').length===126, 'all rows unchanged');
      document.body.textContent='report-ok';
    } catch(e) {document.body.textContent='failed '+e.message;}
    </script>"""
    path = tmp_path / "report.html"
    # Run the browser harness inside the trusted script, keeping the production CSP intact.
    path.write_text(report.replace("</script>", script.split('<script>')[1]), encoding="utf8")
    result = subprocess.run([chrome, "--headless", "--disable-gpu", "--dump-dom",
                             f"--user-data-dir={tmp_path / 'profile'}", path.as_uri()],
                            text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr[-600:]
    assert "<body>report-ok" in result.stdout, result.stdout[-250:]


def demo_report():
    from src.samples import generate_example_images
    from src.analyzer import analyze_image_bytes, AuditConfig
    from PIL import Image
    import io

    rows, thumbs = [], {}
    for i, (url, data) in enumerate(generate_example_images()):
        if i == 1:
            with Image.open(io.BytesIO(data)) as photo:
                buf = io.BytesIO()
                from PIL import ImageDraw
                scene = photo.crop((440, 0, 975, 800))
                draw = ImageDraw.Draw(scene)
                draw.polygon([(0,420),(535,460),(535,800),(0,800)], fill='#354b6a')
                draw.ellipse((360,160,450,250), fill='white')
                scene.save(buf, 'JPEG', quality=95)
                data = buf.getvalue()
        row, thumbs[url] = analyze_image_bytes(data, url, AuditConfig(preview_edge=640), True)
        rows.append(row)
    summary = dict(mode='general', inputSourceCount=4, analyzedCount=4,
                   averageOverallScore=sum(r['overallScore'] for r in rows) / 4,
                   **{name: sum(r['verdict'] == val for r in rows) for name, val in
                      [('keptCount', 'keep'), ('reviewCount', 'review'), ('rejectedCount', 'reject')]})
    return build_html_report(rows, summary, thumbs, default_lang='zh-TW')


def test_responsive_report(tmp_path):
    import html
    chrome = chrome_path()
    if not chrome:
        pytest.skip('Chrome required for browser test')
    # Resize the same iframe to exercise reflow without relying on Chrome's window minimum.
    page = tmp_path / 'screen.html'
    page.write_text('<!doctype html><iframe srcdoc="' + html.escape(demo_report()) + '"></iframe>' + """
    <script>
    window.onload = () => {
      const frame = document.querySelector('iframe');
      const d = frame.contentDocument;
      const pick = s => d.querySelector(s);
      const failures = new Set();
      const check = (v,msg) => {if (!v) failures.add(msg);};
      try {
        check(pick('.wrap').dataset.size==='wide', 'default layout');
        const first = pick('.card');
        check(first.querySelector('.analysis').hidden, 'initial collapse');
        first.querySelector('.inspect').click();
        check(!first.querySelector('.analysis').hidden, 'one expanded');
        pick('#detailsToggle').click();
        check(!pick('.analysis[hidden]'), 'all expanded');
        check(pick('.photo-details table').rows.length>=2, 'region table');
        check(pick('.photo-details td').textContent.endsWith('%'), 'exposure percent');
        check(pick('#matched').textContent.includes('4 / 4'), 'initial count');
        check(pick('.prints img') && !pick('.prints .preview-img'), 'separate album cover');
        check(pick('.result-strip').offsetHeight===0, 'no repeated total');
        pick('#batch summary').click();
        check(pick('#processingCounts').offsetHeight>0, 'summary');
        pick('#langBar summary').click();
        check(!pick('#batch').open && pick('#langBar').open, 'one menu');
        pick('[data-lang="ja"]').click();
        check(!pick('#langBar').open && pick('#langBar summary span').textContent==='日本語', 'language');
        d.body.dispatchEvent(new d.defaultView.KeyboardEvent('keydown',{key:'/',bubbles:true}));
        check(d.activeElement===pick('#searchInput'), 'search shortcut');
        d.querySelectorAll('#cardGrid .pick')[0].click();
        d.querySelectorAll('#cardGrid .pick')[1].click();
        for (const [w,h] of [[320,640],[390,844],[844,390],[768,1024],[1024,768],[1280,800],[2048,1152],[2560,1440]]) {
          frame.width = w; frame.height = h;
          void frame.offsetWidth;
          for (const lang of ['en','zh-TW','zh-CN','ja']) {
            pick('[data-lang="'+lang+'"]').click();
            pick('#compareBtn').click();
            for (const el of d.querySelectorAll('#selection,#comparison,#pairs article,#pairs .card-foot')) {
              check(el.scrollWidth<=el.clientWidth+2, 'compare '+w+lang+' '+el.tagName);
            }
            pick('#closeComparison').click();
            const notice = pick('#reviewNotice');
            const keywords = {'en':'Back up','zh-TW':'備份','zh-CN':'备份','ja':'バックアップ'};
            check(notice.innerText.includes(keywords[lang]), 'warning '+lang);
            notice.open = true;
            check(notice.innerText.includes('Apify') && d.body.scrollWidth <= w+1, 'notice '+w+lang);
            notice.open = false;
            for (const size of ['small','medium','large','wide']) {
              pick('button[data-size="'+size+'"]').click();
              const info = [w,h,lang,size].join('/');
              if (size==='wide') {
                const image = pick('.preview-wrap').getBoundingClientRect();
                const body = pick('.card-body').getBoundingClientRect();
                check(w>=740 ? body.left>=image.right-1 : body.top>=image.bottom-1, 'direction '+info);
                check(pick('.subbars').clientHeight>0, 'metrics '+info);
              }
              check(d.documentElement.scrollWidth <= d.documentElement.clientWidth + 1, 'document '+info);
              check(pick('#cardGrid').offsetWidth > d.documentElement.clientWidth*.88, 'wasted width '+info);
              check(d.defaultView.getComputedStyle(pick('.preview-img')).objectFit === 'contain', 'fit '+info);
              for (const el of d.querySelectorAll('.card,header,.toolbar,.tools,.tuning,.pager,.filters,.analysis,.card-foot,.mast')) {
                check(el.scrollWidth <= el.clientWidth+2, 'overflow '+info+' '+el.className+' '+el.scrollWidth+'/'+el.clientWidth);
              }
            }
          }
          pick('.preview-wrap').click();
          check(pick('#lightboxImg').getBoundingClientRect().bottom <= h, 'modal '+w);
          const buttons = d.querySelectorAll('#photoModes button');
          check(buttons.length===6, 'overlay modes');
          buttons[2].click();
          check(d.querySelectorAll('#guides line').length===4, 'thirds grid');
          pick('#lbNext').click();
          buttons[1].click();
          check(pick('#guides rect'), 'highlight map');
          buttons[3].click();
          check(pick('#guideNote').textContent.length>0, 'level feedback');
          buttons[4].click();
          buttons[5].click();
          buttons[0].click();
          check(!pick('#guides *'), 'clear overlay');
          pick('#lbCloseBtn').click();
          const warning = pick('#warningFilter');
          warning.value='highlights';
          warning.onchange();
          check(pick('.photo-alert')?.textContent.length>0, 'alert filter');
          warning.value='';
          warning.onchange();
        }
        pick('#fit').click();
        check(d.defaultView.getComputedStyle(pick('.preview-img')).objectFit === 'cover', 'fill');
        pick('#detailsToggle').click();
        check(pick('.subbars').clientHeight>0, 'overview metrics');
        check(!pick('.analysis:not([hidden])'), 'collapse all');
        pick('[data-filter="error"]').click();
        check(!pick('#empty').hidden, 'zero matches');
        check(pick('.result-strip').offsetHeight>0, 'visible filter count');
        check(!pick('#clearFilters').hidden && pick('#matched').textContent.includes('0 / 4'), 'clear action');
        pick('#clearFilters').click();
        check(pick('#empty').hidden && pick('#clearFilters').hidden, 'clear filters');
        check(d.querySelectorAll('.card').length===4, 'reset results');
        document.body.textContent=failures.size ? 'failed '+[...failures].slice(0,8).join('; ') : 'layout-ok';
      } catch(e) {document.body.textContent='failed '+e.message;}
    };
    </script>""", encoding='utf8')
    result = subprocess.run([chrome, '--headless', '--disable-gpu', '--dump-dom',
                             f'--user-data-dir={tmp_path / "profile"}', page.as_uri()],
                            text=True, capture_output=True, timeout=90)
    assert result.returncode == 0, result.stderr[-300:]
    assert 'layout-ok</body>' in result.stdout, result.stdout[-700:]


if __name__ == '__main__':
    from pathlib import Path
    Path('photo-review-demo.html').write_text(demo_report(), encoding='utf8')
