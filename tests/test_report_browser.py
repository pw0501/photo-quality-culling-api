import shutil
import subprocess

import pytest

from src.report import build_html_report


def test_report_navigation(tmp_path):
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    if not chrome:
        pytest.skip("Chrome required for browser test")
    rows = [dict(url=f"https://example.org/p{i}.jpg", overallScore=i % 100,
                 verdict="review" if i == 124 else "keep") for i in range(125)]
    report = build_html_report(rows, {}, {r["url"]: "data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==" for r in rows})
    script = """
    <script>
    const get = id => document.getElementById(id);
    const verify = (ok, name) => { if (!ok) throw Error(name); };
    try {
      const cards = get('cardGrid');
      verify(cards.children.length === 24, 'initial');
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
      get('lbCloseBtn').click();
      document.querySelector('[data-filter="keep"]').click();
      verify(cards.children.length === 0, 'filter');
      document.body.textContent='report-ok';
    } catch(e) {document.body.textContent='failed '+e.message;}
    </script>"""
    path = tmp_path / "report.html"
    path.write_text(report.replace("</body>", script + "</body>"), encoding="utf8")
    result = subprocess.run([chrome, "--headless", "--disable-gpu", "--dump-dom",
                             f"--user-data-dir={tmp_path / 'profile'}", path.as_uri()],
                            text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr[-600:]
    assert "<body>report-ok" in result.stdout, result.stdout[-250:]
