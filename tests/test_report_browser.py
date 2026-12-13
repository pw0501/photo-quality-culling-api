"""Exercise the generated, offline report in the GitHub runner's Chrome."""
import shutil
import subprocess

import pytest

from src.analyzer import AuditConfig, analyze_image_bytes
from src.report import build_html_report
from src.samples import generate_example_images


@pytest.mark.skipif(not shutil.which('google-chrome'), reason='Needs Google Chrome')
def test_pagination_in_chrome(tmp_path):
    raw = generate_example_images()[0][1]
    first, thumb = analyze_image_bytes(raw, 'photo', AuditConfig(), True)
    rows = [dict(first, url=f'photo-{i}.jpg', overallScore=i / 2) for i in range(125)]
    page = build_html_report(rows, {'keptCount': 125}, thumbnails={r['url']: thumb for r in rows})
    assert page.count('data:image/jpeg;base64,') == 125
    checks = """
    <script>
    const byId = id => document.getElementById(id);
    const size = () => byId('cardGrid').children.length;
    const check = (ok, label) => {
        if (!ok) { document.title='FAIL '+label; throw Error(label); }
    };
    check(size()===24, 'first page');
    for(let n=0;n<5;n++) byId('nextPage').click();
    check(size()===5 && byId('nextPage').disabled,'last page');
    byId('cardGrid').querySelector('.preview-wrap').click();
    check(byId('lightboxCaption').textContent.includes('photo-120.jpg'),'preview');
    byId('lbCloseBtn').click();
    byId('sortSelect').value='score-desc';
    byId('sortSelect').dispatchEvent(new Event('change'));
    check(byId('cardGrid').firstElementChild.dataset.index==='125','sort');
    byId('searchInput').value='photo-64.jpg';
    byId('searchInput').dispatchEvent(new Event('input'));
    check(size()===1 && byId('prevPage').disabled,'search');
    document.querySelector('[data-filter="reject"]').click();
    check(size()===0,'empty');
    document.title='REPORT_OK';
    </script>"""
    path = tmp_path / 'report.html'
    path.write_text(page.replace('</body>', checks + '</body>'), encoding='utf-8')
    result = subprocess.run(['google-chrome', '--headless', '--disable-gpu',
                             f'--user-data-dir={tmp_path / "profile"}', '--dump-dom', path.as_uri()],
                            capture_output=True, timeout=60, text=True, encoding='utf-8')
    title = result.stdout.partition('<title>')[2].partition('</title>')[0][:100]
    if title != 'REPORT_OK':
        pytest.fail(f'Browser report test: {title} {result.stderr[-500:]}')
