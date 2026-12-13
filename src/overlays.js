// Offline guides. Coordinates refer to the oriented image, not its card crop.
const words = {
  en: 'All photos|Any warning|Highlight risk|Shadow risk|RGB clipping|Tilt|Perspective|Tight headroom|Edge contact|Original|Exposure|Thirds|Level|Subject|Detail|Red: highlights · Blue: shadows · Amber: clipped channel|No reliable level|Rotate|Frame|Est. subject|Background|Distance to thirds|Headroom|High detail, not autofocus points|Review|No clear subject|Clockwise|Counterclockwise',
  'zh-TW': '全部相片|所有提示|高光過曝風險|暗位死黑風險|色彩通道溢出|畫面傾斜|透視變形風險|頭頂留白不足|主體觸邊|原圖|曝光|三分線|水平|主體|細節|紅：高光 · 藍：暗位 · 橙：色彩通道溢出|無可靠水平參考|建議旋轉|全圖|估算主體|背景|距三分交點|頭頂留白|高細節區域，並非相機對焦點|建議覆核|主體位置未能確定|順時針|逆時針',
  'zh-CN': '全部照片|所有提示|高光过曝风险|暗部死黑风险|色彩通道溢出|画面倾斜|透视变形风险|头顶留白不足|主体触边|原图|曝光|三分线|水平|主体|细节|红：高光 · 蓝：暗部 · 橙：色彩通道溢出|无可靠水平参考|建议旋转|全图|估算主体|背景|距三分交点|头顶留白|高细节区域，并非相机对焦点|建议复核|主体位置未能确定|顺时针|逆时针',
  ja: 'すべて|注意あり|白飛びの恐れ|黒つぶれの恐れ|色飽和|傾き|遠近の歪み|頭上の余白不足|被写体が端に接触|元画像|露出|三分割|水平|被写体|細部|赤：明部 · 青：暗部 · 橙：色飽和|水平基準なし|回転補正|全体|推定被写体|背景|三分割交点まで|頭上の余白|細部が多い領域（AF点ではありません）|要確認|被写体不明|時計回り|反時計回り'
};
const warningKeys = ['', '*', 'highlights','shadows','channel','tilt','perspective','headroom','crop'];
const warningFilter = document.getElementById('warningFilter');
const modes = document.getElementById('photoModes');
const guides = document.getElementById('guides');
let guideMode = 0;
function labels() { return (words[currentLang] || words.en).split('|'); }
function flags(it) {
  const f = new Set(it.photographyWarnings || []);
  if (it.exposureStatus === 'overexposed') f.add('highlights');
  if (it.exposureStatus === 'underexposed') f.add('shadows');
  return [...f];
}
function includePhoto(c) {
  const key = warningFilter.value;
  if (!key) return true;
  const f = flags(REPORT_DATA.items[Number(c.dataset.index)-1]);
  return key === '*' ? f.length > 0 : f.includes(key);
}
function correction(it, t) {
  const a = it.rotationCorrectionDeg;
  if (a == null) return t[16];
  if (Math.abs(a) <= .5) return t[12]+' · '+Math.abs(a)+'°';
  return t[17]+' '+t[a>0 ? 26 : 27]+' '+Math.abs(a)+'°';
}
const reviewText = {
  en: ['Area','Highlights','Shadows','Clear filters','Matched','Level','RGB clipping'],
  'zh-TW': ['區域','高光','暗位','清除篩選','符合條件','水平','色彩溢出'],
  'zh-CN': ['区域','高光','暗部','清除筛选','符合条件','水平','色彩溢出'],
  ja: ['領域','明部','暗部','絞り込みを解除','該当','水平','色飽和']
};
const clearFilters = document.getElementById('clearFilters');
clearFilters.onclick = () => {
  document.getElementById('searchInput').value = '';
  warningFilter.value = '';
  const all = document.querySelector('[data-filter="all"]');
  all.click();
  all.focus();
};
function renderDiagnostics() {
  const copy = reviewText[currentLang] || reviewText.en;
  clearFilters.textContent = copy[3];
  clearFilters.hidden = !warningFilter.value && !document.getElementById('searchInput').value && activeFilter==='all';
  document.getElementById('matched').textContent = copy[4]+'  '+matches.length+' / '+cards.length;
  const t = labels(), value = warningFilter.value;
  warningFilter.replaceChildren(...warningKeys.map((key,i) => new Option(t[i],key)));
  warningFilter.value = value;
  warningFilter.setAttribute('aria-label',t[24]);
  grid.querySelectorAll('.card').forEach(card => {
    const it = REPORT_DATA.items[Number(card.dataset.index)-1];
    if (it.frameHighlightPct == null) return;
    const alerts = flags(it).map(k => t[warningKeys.indexOf(k)] + (k==='tilt' ? ' '+it.tiltDegrees+'°' : ''));
    card.querySelector('.photo-alert').textContent = alerts.length ? t[24]+' · '+alerts.join(' / ') : '';
    const panel = card.querySelector('.photo-details');
    const table = document.createElement('table');
    const head = table.createTHead().insertRow();
    for (const name of copy.slice(0,3)) {
      const th = document.createElement('th');
      th.scope = 'col';
      th.textContent = name;
      head.append(th);
    }
    const body = table.createTBody();
    const region = (name,h,s) => {
      const row = body.insertRow();
      const label = document.createElement('th');
      label.scope = 'row';
      label.textContent = name;
      row.append(label);
      for (const n of [h,s]) row.insertCell().textContent = Number.isFinite(n) ? n.toFixed(2)+'%' : '—';
    };
    region(t[18],it.frameHighlightPct,it.frameShadowPct);
    [it.subjectExposure,it.backgroundExposure].forEach((r,i) => {
      if (r) region(t[19+i],r.highlights,r.shadows);
    });
    const list = document.createElement('dl');
    const pair = (label,value) => {
      const term = document.createElement('dt'), data = document.createElement('dd');
      term.textContent = label;
      data.textContent = value;
      list.append(term,data);
    };
    pair(copy[5],correction(it,t));
    if (it.rgbClipPct) pair(copy[6],it.rgbClipPct.map((v,i)=>'RGB'[i]+' '+v+'%').join(' · '));
    if (it.thirdsDistancePct!=null) pair(t[21],it.thirdsDistancePct+'%');
    if (it.headroomPct!=null) pair(t[22],it.headroomPct+'%');
    panel.replaceChildren(table,list);
  });
}
warningFilter.onchange = refreshVisibility;
function drawGuides() {
  const it = REPORT_DATA.items[lbIndex], t = labels();
  const w = it.width || 1, h = it.height || 1;
  guides.setAttribute('viewBox','0 0 '+w+' '+h);
  guides.replaceChildren();
  const shape = (tag,attrs) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg',tag);
    Object.entries(attrs).forEach(([key,value])=>node.setAttribute(key,value));
    guides.append(node);
  };
  const line = ([a,b,c,d],stroke='white') => shape('line',{x1:a*w,y1:b*h,x2:c*w,y2:d*h,stroke,'vector-effect':'non-scaling-stroke','stroke-width':1.6});
  const tiles = (key,fill) => (it.overlayCells?.[key] || []).forEach(n =>
    shape('rect',{x:n%24*w/24,y:Math.floor(n/24)*h/16,width:w/24,height:h/16,fill,opacity:.52}));
  let note = '';
  if (guideMode===1) {
    tiles('highlights','#ff233d'); tiles('shadows','#207aff'); tiles('channel','#ffa600');
    note = t[15];
  }
  if (guideMode===2 || guideMode===4) {
    for (const n of [1/3,2/3]) {line([n,0,n,1]); line([0,n,1,n]);}
    note = it.thirdsDistancePct!=null ? t[21]+' '+it.thirdsDistancePct+'%' : t[25];
  }
  if (guideMode===3) {
    line([0,.5,1,.5]); line([.5,0,.5,1]);
    (it.referenceLines || []).forEach(l=>line(l,'#ffb139'));
    note = correction(it,t);
  }
  if (guideMode===4) {
    if (it.subjectCenter) shape('circle',{cx:it.subjectCenter[0]*w,cy:it.subjectCenter[1]*h,r:Math.min(w,h)*.018,fill:'#38ffce',stroke:'black'});
    if (it.faceBox) {
      const [x,y,a,b] = it.faceBox;
      shape('rect',{x:x*w,y:y*h,width:a*w,height:b*h,fill:'none',stroke:'#38ffce','vector-effect':'non-scaling-stroke','stroke-width':2});
      note = t[22]+' '+it.headroomPct+'%';
    }
  }
  if (guideMode===5) {tiles('focus','#39edba'); note=t[23];}
  document.getElementById('guideNote').textContent = note;
  [...modes.children].forEach((b,i)=>{b.textContent=t[9+i];b.setAttribute('aria-pressed',String(i===guideMode));});
}
for (let i=0;i<6;i++) {
  const b = document.createElement('button');
  b.onclick = () => { guideMode=i; drawGuides(); };
  modes.append(b);
}
