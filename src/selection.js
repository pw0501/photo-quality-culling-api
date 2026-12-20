// Row indexes distinguish repeated URLs and survive sorting and page changes.
const selected = new Set();
const selection = document.getElementById('selection');
const lbPick = document.getElementById('lbPick');
const comparison = document.getElementById('comparison');
const pairs = document.getElementById('pairs');

function updatePick(button, i) {
  if (!button) return;
  const t = I18N[currentLang];
  const label = selected.has(i) ? t.chosen : t.pick;
  button.setAttribute('aria-pressed', String(selected.has(i)));
  button.querySelector('span').textContent = label;
  button.setAttribute('aria-label', label + ' · ' + REPORT_DATA.items[i].shortName);
  if (button === lbPick) button.title = label + ' (P)';
}

function togglePick(i, button) {
  const card = cardsByIndex[i];
  const original = card.querySelector('.pick');
  if (!original) return;
  if (!selected.delete(i)) selected.add(i);
  card.classList.toggle('selected', selected.has(i));
  updatePick(original, i);
  if (button !== original) updatePick(button, i);
  document.getElementById('pickCount').textContent = selected.size;
  selection.hidden = !selected.size;
}

grid.addEventListener('click', e => {
  const button = e.target.closest('.pick');
  if (!button) return;
  togglePick(Number(button.closest('.card').dataset.index) - 1, button);
  if (!selection.hidden) {
    const bottom = button.getBoundingClientRect().bottom;
    const top = selection.getBoundingClientRect().top;
    if (bottom <= innerHeight && bottom + 8 > top) window.scrollBy(0, bottom + 8 - top);
  }
});
lbPick.onclick = () => togglePick(lbIndex, lbPick);
document.getElementById('exportPicks').onclick = () => {
  exportCsv(Array.from(selected, i => REPORT_DATA.items[i]), 'photo-selection.csv');
};

// Keep the lineup stable until Done so a deselection can be reversed in place.
document.getElementById('compareBtn').onclick = () => {
  const t = I18N[currentLang];
  pairs.replaceChildren();
  for (const i of selected) {
    const card = cardsByIndex[i];
    const entry = document.createElement('article');
    const image = card.querySelector('.preview-img')?.cloneNode() || document.createElement('div');
    image.className = 'compare-photo';
    if (!photo(i)) image.textContent = t.noPreview;
    const button = card.querySelector('.pick').cloneNode(true);
    updatePick(button, i);
    button.onclick = () => togglePick(i, button);
    const foot = document.createElement('div');
    foot.className = 'card-foot';
    const verdict = card.querySelector('.badge').cloneNode();
    verdict.textContent = t.verdicts[card.dataset.verdict];
    foot.append(verdict, button);
    const bars = card.querySelector('.subbars').cloneNode(true);
    bars.querySelectorAll('[data-i18n]').forEach(el => el.textContent = t[el.dataset.i18n]);
    entry.append(image, card.querySelector('.card-head').cloneNode(true), bars, foot);
    pairs.append(entry);
  }
  comparison.showModal();
  comparison.scrollTop = 0;
};
document.getElementById('closeComparison').onclick = () => comparison.close();
comparison.onclose = () => {
  if (comparison.open) return;
  pairs.replaceChildren();
  if (!selected.size) grid.querySelector('.pick')?.focus();
};
