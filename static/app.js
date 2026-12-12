/*
 * 普通用户前端交互：报价查询、一键复制、报价单、历史报价、Excel 上传管理。
 * 数据库管理、账号管理和界面设置已移到独立管理员后台 /admin。
 * 修改 COPY_FIELDS_DEFAULT 可调整首次启动的默认复制字段顺序。
 */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const COPY_FIELDS_DEFAULT = ['quote_date','product_code','market_price','discount','purchase_price','lead_time'];
const COPY_FIELDS = [
  ['quote_date','报价日期'],['product_code','货号'],['product_name','名称'],['market_price','原价/市场价'],['purchase_price','采购价格'],
  ['discount','折扣'],['discount_factor','折扣系数'],['lead_time','货期'],['salesperson','报价人'],
  ['recommended_discount','推荐销售折扣'],['recommended_price','推荐销售价格'],['raw_quote','原始报价聊天记录文本']
];
let copySelection = new Set(COPY_FIELDS_DEFAULT); // 只保存在当前页面内存中，不写入本地存储。
const COPY_FIELD_LABELS = Object.fromEntries(COPY_FIELDS);
let copyFieldOrder = [...COPY_FIELDS_DEFAULT, ...COPY_FIELDS.map(([key])=>key).filter(key=>!COPY_FIELDS_DEFAULT.includes(key))]; // 当前运行期间的复制字段顺序，可用上移/下移调整。
let currentQuotes = [];
let searchMode = 'fuzzy';
const quoteSheet = new Map();

async function api(url, opts={}) {
  const r = await fetch(url, opts);
  if (r.status === 401) {
    window.location.href = '/login?next=' + encodeURIComponent(window.location.pathname);
    throw Error('登录已失效，请重新登录');
  }
  if (!r.ok) { let d={}; try { d=await r.json(); } catch {} throw Error(d.detail || '请求失败'); }
  const type=r.headers.get('content-type')||'';
  return type.includes('application/json') ? r.json() : r.blob();
}
function esc(v) { return String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
function toast(message, error=false) {
  const el=$('#toast'); el.textContent=message; el.className='toast show'+(error?' error':'');
  clearTimeout(toast.timer); toast.timer=setTimeout(()=>el.className='toast',1800);
}
function switchTab(tab) {
  $$('.panel').forEach(x=>x.classList.toggle('hidden',x.id!==tab));
  $$('[data-tab]').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));
  if(tab==='batches') loadBatches();
}
$$('[data-tab]').forEach(b=>b.addEventListener('click',()=>switchTab(b.dataset.tab)));

function setSearchMode(mode) {
  searchMode = mode === 'fuzzy' ? 'fuzzy' : 'exact';
  $$('[data-search-mode]').forEach(b=>b.classList.toggle('active',b.dataset.searchMode===searchMode));
  const fuzzy = searchMode === 'fuzzy';
  $('#searchHint').textContent = fuzzy
    ? '模糊查询：只搜索货号/名称，输入一个关键词，最多显示 10 个货号。'
    : '多货号精确查询：支持换行、逗号、分号，单次最多 200 个货号。';
  $('#codes').placeholder = fuzzy ? '请输入一个关键词' : '请输入一个或多个货号';
  currentQuotes = [];
  $('#results').innerHTML = '';
}
$$('[data-search-mode]').forEach(b=>b.addEventListener('click',()=>setSearchMode(b.dataset.searchMode)));
setSearchMode(searchMode);

function renderCopyFields() {
  $('#copyFields').innerHTML=copyFieldOrder.map((key,index)=>{
    const label=COPY_FIELD_LABELS[key]||key;
    return `<div class="copy-field-row"><label class="check"><input type="checkbox" data-copy-field="${key}" ${copySelection.has(key)?'checked':''}> ${label}</label><span class="copy-order"><button type="button" class="secondary" data-copy-move="up" data-copy-key="${key}" ${index===0?'disabled':''} title="上移" aria-label="上移 ${label}">↑</button><button type="button" class="secondary" data-copy-move="down" data-copy-key="${key}" ${index===copyFieldOrder.length-1?'disabled':''} title="下移" aria-label="下移 ${label}">↓</button></span></div>`;
  }).join('');
  $$('[data-copy-field]').forEach(c=>c.addEventListener('change',()=>{
    c.checked?copySelection.add(c.dataset.copyField):copySelection.delete(c.dataset.copyField);
    renderCopyPreviews();
  }));
  $$('[data-copy-move]').forEach(btn=>btn.addEventListener('click',()=>moveCopyField(btn.dataset.copyKey,btn.dataset.copyMove)));
  renderCopyPreviews();
  renderQuoteSheet();
}
function moveCopyField(key,direction) {
  const index=copyFieldOrder.indexOf(key);
  const target=direction==='up'?index-1:index+1;
  if(index<0||target<0||target>=copyFieldOrder.length)return;
  [copyFieldOrder[index],copyFieldOrder[target]]=[copyFieldOrder[target],copyFieldOrder[index]];
  renderCopyFields();
}
function selectedCopyKeys() {
  return copyFieldOrder.filter(key=>copySelection.has(key));
}
function buildCopyText(q) {
  // 复制结果必须单行：英文冒号、冒号后不留空格；字段值内部的换行/连续空白压缩为单个空格。
  return selectedCopyKeys().map(key=>{
    let v=String(q[key]??'');
    if(key==='quote_date')v=v.replaceAll('-','/');
    v=v.replace(/\s+/g,' ').trim();
    return v!==''?`${COPY_FIELD_LABELS[key]||key}:${v}`:'';
  }).filter(Boolean).join('  ');
}
function copyPreviewText(q) {
  if(!selectedCopyKeys().length)return '未选择复制字段';
  return buildCopyText(q) || '所选字段无内容';
}
function renderCopyPreviews() {
  $$('[data-copy-preview]').forEach(el=>{
    const q=currentQuotes.find(x=>String(x.id)===el.dataset.copyPreview);
    el.textContent=q?copyPreviewText(q):'';
  });
}
renderCopyFields();

$('#searchBtn').onclick=searchQuotes;
async function searchQuotes() {
  try {
    const d=await api(`/api/quotes/search?mode=${searchMode}&codes=${encodeURIComponent($('#codes').value)}`);
    currentQuotes=d.map(x=>x.quote).filter(Boolean);
    $('#results').innerHTML=d.map(x=>{
      const q=x.quote;
      if(!q) return `<div class="item">货号 ${esc(x.requested_code)}：暂无报价</div>`;
      const high=Number(q.recommended_discount_factor)>0.9;
      return `<article class="item quote-card"><div class="section-head"><div><h3>${esc(q.product_code)} ${q.product_name?`· ${esc(q.product_name)}`:''}</h3><span class="muted">${q.source_type==='manual'?'手动新增':'Excel 数据'} · ${esc(q.quote_date)}</span></div><div><button onclick="copyQuote(${q.id})">一键复制</button><button class="secondary" onclick="showHistory('${encodeURIComponent(q.product_code).replace(/'/g, '%27')}')">历史报价</button></div></div>
      <div class="copy-preview"><div class="copy-preview-label">复制预览</div><div class="copy-preview-text" data-copy-preview="${q.id}"></div></div>
      <div class="quote-sheet-controls"><button type="button" class="qty-btn" data-qty-action="plus" data-qty-code="${esc(q.product_code)}">+</button><input type="number" min="1" step="1" class="qty-input" data-qty-code="${esc(q.product_code)}" value="${quoteQuantity(q.product_code)}"><button type="button" class="qty-btn" data-qty-action="minus" data-qty-code="${esc(q.product_code)}">-</button></div>
      <div class="quote-grid"><div>原价/市场价<strong>${esc(q.market_price)}</strong></div><div>采购价格<strong>${esc(q.purchase_price)}</strong></div><div>折扣<strong>${esc(q.discount)}</strong></div><div>折扣系数<strong>${esc(q.discount_factor)}</strong></div><div>货期<strong>${esc(q.lead_time)}</strong></div><div>报价人<strong>${esc(q.salesperson)}</strong></div><div class="${high?'highlight':''}">推荐销售折扣<strong>${esc(q.recommended_discount)}</strong></div><div class="${high?'highlight':''}">推荐销售价格<strong>${esc(q.recommended_price)}</strong></div></div>
      ${q.raw_quote?`<details><summary>查看原始报价聊天记录</summary><div class="raw">${esc(q.raw_quote)}</div></details>`:''}</article>`;
    }).join('')||`<p class="muted">${searchMode==='fuzzy'?'请输入一个关键词后查询。':'请输入货号后查询。'}</p>`;
    renderCopyPreviews();
    syncResultQuantities();
    renderQuoteSheet();
  } catch(e){ toast(e.message,true); }
}
window.copyQuote=async function(id) {
  const q=currentQuotes.find(x=>x.id===id); if(!q)return;
  if(!selectedCopyKeys().length){toast('请至少选择一个复制字段',true);return;}
  const text=buildCopyText(q);
  if(!text){toast('所选字段无内容',true);return;}
  try { await navigator.clipboard.writeText(text); toast('复制成功'); }
  catch(e){ try { const t=document.createElement('textarea');t.value=text;document.body.appendChild(t);t.select();const ok=document.execCommand('copy');t.remove();if(ok) toast('复制成功'); else toast('复制失败',true); } catch { toast('复制失败',true); } }
};
function quoteQuantity(code) {
  const item = quoteSheet.get(String(code));
  return item ? item.quantity : 1;
}
function sheetTotal(item) {
  const raw = String(item.actualPrice ?? '').trim();
  if (!raw) return '';
  const price = Number(raw.replace(/,/g, ''));
  const quantity = Number(item.quantity);
  if (!Number.isFinite(price) || price < 0 || !Number.isFinite(quantity) || quantity <= 0) return '';
  return (price * quantity).toFixed(2);
}
function updateQuoteSheetCount() {
  const el = $('#quoteSheetCount');
  if (el) el.textContent = String(quoteSheet.size);
}
function syncResultQuantities() {
  $$('#results .qty-input').forEach(input => {
    input.value = String(quoteQuantity(input.dataset.qtyCode));
  });
  updateQuoteSheetCount();
}
function renderQuoteSheet() {
  updateQuoteSheetCount();
  const head = $('#quoteSheetHead'), body = $('#quoteSheetBody'), hint = $('#quoteSheetHint'), download = $('#downloadQuoteSheetBtn');
  if (!head || !body) return;
  const keys = selectedCopyKeys();
  const labels = keys.map(key => COPY_FIELD_LABELS[key] || key);
  head.innerHTML = `<tr>${labels.map(label => `<th>${esc(label)}</th>`).join('')}<th>数量</th><th>实际销售单价</th><th>实际售价合计</th></tr>`;
  if (!quoteSheet.size) {
    body.innerHTML = `<tr><td colspan="${keys.length + 3}" class="muted">报价单为空，请在查询结果中点击 + 添加商品。</td></tr>`;
  } else {
    body.innerHTML = [...quoteSheet.values()].map(item => `<tr>${keys.map(key => `<td><input class="sheet-field" data-sheet-code="${esc(item.code)}" data-sheet-key="${esc(key)}" value="${esc(item.data[key] ?? '')}"></td>`).join('')}<td><input type="number" min="1" step="1" class="sheet-qty" data-sheet-qty="${esc(item.code)}" value="${item.quantity}"></td><td><input class="sheet-price" data-sheet-price="${esc(item.code)}" value="${esc(item.actualPrice ?? '')}" placeholder="手填"></td><td class="sheet-total" data-sheet-total="${esc(item.code)}">${sheetTotal(item)}</td></tr>`).join('');
  }
  if (hint) hint.textContent = !keys.length
    ? '请先在一键复制字段设置中至少选择一个字段；报价单表头会同步显示这些字段。'
    : `${quoteSheet.size} 条；实际售价合计 = 实际销售单价 × 数量。`;
  if (download) download.disabled = !quoteSheet.size || !keys.length;
}
function removeQuoteItem(code) {
  quoteSheet.delete(String(code));
  syncResultQuantities();
  renderQuoteSheet();
}
function commitQuoteQuantity(code, input) {
  const item = quoteSheet.get(String(code));
  const raw = String(input.value ?? '').trim();
  const quantity = raw === '' ? 1 : Number(raw);
  if (!Number.isInteger(quantity) || quantity < 0 || quantity > 999999) {
    input.value = String(item ? item.quantity : 1);
    return;
  }
  if (quantity === 0) { removeQuoteItem(code); return; }
  const quote = currentQuotes.find(x => String(x.product_code) === String(code));
  if (item) {
    item.quantity = quantity;
  } else if (quote) {
    quoteSheet.set(String(code), { code: String(code), data: { ...quote }, quantity, actualPrice: '' });
  } else {
    input.value = String(item ? item.quantity : 1);
    return;
  }
  input.value = String(quantity);
  syncResultQuantities();
  renderQuoteSheet();
}
function commitSheetQuantity(input) {
  const item = quoteSheet.get(String(input.dataset.sheetQty));
  if (!item) return;
  const raw = String(input.value ?? '').trim();
  const quantity = raw === '' ? 0 : Number(raw);
  if (!Number.isInteger(quantity) || quantity < 0 || quantity > 999999) {
    input.value = String(item.quantity);
    return;
  }
  if (quantity === 0) { removeQuoteItem(item.code); return; }
  item.quantity = quantity;
  input.value = String(quantity);
  const total = input.closest('tr')?.querySelector('.sheet-total');
  if (total) total.textContent = sheetTotal(item);
  syncResultQuantities();
  updateQuoteSheetCount();
}
$('#quoteSheetBtn').onclick = () => {
  renderQuoteSheet();
  $('#quoteSheetModal').classList.remove('hidden');
};
$('#closeQuoteSheetBtn').onclick = () => $('#quoteSheetModal').classList.add('hidden');
$('#quoteSheetModal').onclick = event => {
  if (event.target.id === 'quoteSheetModal') $('#quoteSheetModal').classList.add('hidden');
};
$('#results').addEventListener('click', event => {
  const button = event.target.closest('[data-qty-action]');
  if (!button) return;
  const wrapper = button.closest('.quote-sheet-controls');
  const input = wrapper ? wrapper.querySelector('.qty-input') : null;
  if (button.dataset.qtyAction === 'minus') removeQuoteItem(button.dataset.qtyCode);
  else if (input) commitQuoteQuantity(button.dataset.qtyCode, input);
});
$('#results').addEventListener('keydown', event => {
  if (event.target.matches('.qty-input') && event.key === 'Enter') {
    event.preventDefault();
    event.target.blur();
  }
});
$('#results').addEventListener('focusout', event => {
  if (event.target.matches('.qty-input')) commitQuoteQuantity(event.target.dataset.qtyCode, event.target);
});
$('#quoteSheetBody').addEventListener('input', event => {
  const field = event.target.closest('.sheet-field');
  if (field) {
    const item = quoteSheet.get(String(field.dataset.sheetCode));
    if (item) item.data[field.dataset.sheetKey] = field.value;
    return;
  }
  const price = event.target.closest('.sheet-price');
  if (price) {
    const item = quoteSheet.get(String(price.dataset.sheetPrice));
    if (item) {
      item.actualPrice = price.value;
      const total = price.closest('tr')?.querySelector('.sheet-total');
      if (total) total.textContent = sheetTotal(item);
    }
  }
});
$('#quoteSheetBody').addEventListener('change', event => {
  if (event.target.matches('.sheet-qty')) commitSheetQuantity(event.target);
});
$('#quoteSheetBody').addEventListener('keydown', event => {
  if (event.target.matches('.sheet-qty') && event.key === 'Enter') {
    event.preventDefault();
    event.target.blur();
  }
});
$('#downloadQuoteSheetBtn').onclick = async () => {
  if (!quoteSheet.size) { toast('报价单为空', true); return; }
  const keys = selectedCopyKeys();
  if (!keys.length) { toast('请先选择复制字段', true); return; }
  const columns = keys.map(key => ({ key, label: COPY_FIELD_LABELS[key] || key }));
  const rows = [...quoteSheet.values()].map(item => ({
    values: item.data,
    quantity: item.quantity,
    actual_price: item.actualPrice,
  }));
  try {
    const result = await api('/api/quote-sheet/export', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ columns, rows }),
    });
    const link = document.createElement('a');
    link.href = result.url;
    link.download = result.filename || 'quote_sheet.xlsx';
    document.body.appendChild(link);
    link.click();
    link.remove();
    toast('已发起下载，请在保存对话框中选择位置');
  } catch (error) {
    toast('下载失败：' + error.message, true);
  }
};
renderQuoteSheet();
window.showHistory=async function(encodedCode){
  // 使用页面内弹窗展示历史，避免异步请求完成后 window.open 被浏览器拦截。
  try {
    const rows = await api('/api/quotes/history/' + encodedCode);
    $('#historyContent').innerHTML = rows.map(q => `
      <article class="history-item">
        <div class="history-meta"><b>${esc(q.quote_date)} ${esc(q.quote_time)}</b><span>${esc(q.product_code)}</span></div>
        <div class="quote-grid">
          <div>市场价<strong>${esc(q.market_price)}</strong></div>
          <div>采购价格<strong>${esc(q.purchase_price)}</strong></div>
          <div>折扣<strong>${esc(q.discount)}</strong></div>
          <div>货期<strong>${esc(q.lead_time)}</strong></div>
          <div>报价人<strong>${esc(q.salesperson)}</strong></div>
        </div>
        ${q.raw_quote ? `<details open><summary>原始报价聊天记录</summary><div class="raw">${esc(q.raw_quote)}</div></details>` : ''}
      </article>`).join('') || '<p class="muted">暂无历史报价。</p>';
    $('#historyModal').classList.remove('hidden');
  } catch(e) { toast(e.message, true); }
};
$('#closeHistoryBtn').onclick = () => $('#historyModal').classList.add('hidden');
$('#historyModal').onclick = event => {
  if (event.target.id === 'historyModal') $('#historyModal').classList.add('hidden');
};

/* ---------------- Excel 上传管理 ---------------- */
$('#uploadBtn').onclick=async()=>{
  const f=$('#excel').files[0];if(!f){toast('请先选择 Excel 文件',true);return;}
  const fd=new FormData();fd.append('file',f);
  try{const d=await api('/api/batches',{method:'POST',body:fd});$('#uploadMsg').textContent=d.duplicate?'检测到相同文件，未重复导入':`上传成功，新增 ${d.inserted} 条报价记录`;$('#excel').value='';loadBatches();}
  catch(e){toast(e.message,true)}
};
async function loadBatches(){
  try{
    const d=await api('/api/batches');
    $('#batchesList').innerHTML=d.map(b=>{
      const ownerBadge=b.is_owner?'<span class="badge owner">我上传的</span>':'<span class="badge">他人上传</span>';
      const actions=b.can_delete
        ? `<button class="secondary small" onclick="viewBatch(${b.id})">查看数据</button><button class="danger small" onclick="hideBatch(${b.id})">删除上传记录（仅隐藏）</button><button class="danger small" onclick="purgeBatch(${b.id},${b.actual_count})">永久删除本批次数据</button>`
        : `<button class="secondary small" onclick="viewBatch(${b.id})">查看数据</button><span class="muted">仅上传人可删除</span>`;
      return `<div class="item"><div class="section-head"><div><b>#${b.id} ${esc(b.filename)}</b> ${ownerBadge}<p class="muted">上传人：${esc(b.uploaded_by||'未知')}｜上传时间：${esc(b.uploaded_at||'')}｜当前报价：${b.actual_count} 条${b.data_purged_at?'｜数据已清空':''}</p></div><div>${actions}</div></div><div id="batch-${b.id}"></div></div>`;
    }).join('')||'<p class="muted">暂无可见上传记录</p>';
  }catch(e){toast(e.message,true)}
}
window.hideBatch=async id=>{if(!confirm('仅隐藏这条上传记录，不会删除其报价数据。系统会先自动备份数据库。是否继续？'))return;try{const d=await api('/api/batches/'+id,{method:'DELETE'});loadBatches();toast('上传记录已隐藏，备份：'+(d.backup||'已完成'))}catch(e){toast(e.message,true)}};
window.purgeBatch=async(id,count)=>{if(!confirm(`即将永久删除该批次的 ${count} 条报价数据。系统会先自动备份，来源记录保留。确认继续？`))return;try{const d=await api(`/api/batches/${id}/data`,{method:'DELETE'});loadBatches();toast(`已删除 ${d.deleted_quotes} 条报价`)}catch(e){toast('删除失败：'+e.message,true)}};
window.viewBatch=async id=>{try{const d=await api('/api/batches/'+id+'/quotes');$('#batch-'+id).innerHTML=`<p class="muted">共 ${d.length} 条报价</p>`+d.slice(0,30).map(q=>`<p class="muted">${esc(q.product_code)}｜${esc(q.quote_date)}｜${esc(q.market_price)}｜${esc(q.raw_quote).slice(0,100)}</p>`).join('')}catch(e){toast(e.message,true)}};
loadBatches();

/* ---------------- 全局界面设置（只读应用） ---------------- */
let uiSettings = null;
let uiSettingsSignature = '';
const TITLE_FONTS = {
  system: '-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif',
  hei: '"PingFang SC","Microsoft YaHei",sans-serif',
  song: '"Songti SC","SimSun",serif',
  kai: '"Kaiti SC","KaiTi",serif',
};

function makeMediaNode(item, opacity) {
  const node = document.createElement(item.type === 'video' ? 'video' : 'img');
  node.className = 'bg-media-item';
  node.src = item.url;
  node.style.opacity = String((Number(opacity) || 0) / 100);
  if (item.type === 'video') {
    node.muted = true;
    node.autoplay = true;
    node.loop = true;
    node.playsInline = true;
    node.preload = 'metadata';
  }
  return node;
}
function colorWithAlpha(hex, alpha) {
  const raw = String(hex || '').replace('#', '');
  if (!/^[0-9a-fA-F]{6}$/.test(raw)) return `rgba(243,246,250,${alpha})`;
  const r = parseInt(raw.slice(0, 2), 16);
  const g = parseInt(raw.slice(2, 4), 16);
  const b = parseInt(raw.slice(4, 6), 16);
  return `rgba(${r},${g},${b},${Math.max(0, Math.min(1, Number(alpha) || 0))})`;
}
function applyUiSettings(settings) {
  const header = $('#appHeader');
  const headerMedia = $('#headerMedia');
  const pageMedia = $('#pageMedia');
  if (!header || !headerMedia || !pageMedia || !settings) return;
  const h = settings.header, p = settings.page;
  const hItem = h.media.find(x => x.id === h.active);
  header.style.background = 'transparent';
  headerMedia.innerHTML = '';
  headerMedia.style.background = 'transparent';
  if (hItem) {
    headerMedia.appendChild(makeMediaNode(hItem, h.opacity));
  } else {
    headerMedia.style.background = colorWithAlpha(h.color, (Number(h.opacity) || 0) / 100);
  }
  const pItem = p.media.find(x => x.id === p.active);
  pageMedia.innerHTML = '';
  pageMedia.style.background = 'transparent';
  if (pItem) {
    pageMedia.appendChild(makeMediaNode(pItem, p.opacity));
  } else {
    pageMedia.style.background = colorWithAlpha(p.color, (Number(p.opacity) || 0) / 100);
  }
  const title = settings.title || {};
  const root = document.documentElement;
  root.style.setProperty('--title-color', title.color || '#ffffff');
  root.style.setProperty('--title-size', `${Number(title.size) || 23}px`);
  root.style.setProperty('--title-font', title.font_css || TITLE_FONTS[title.font] || TITLE_FONTS.system);
  root.style.setProperty('--page-bg-color', p.color);
  document.body.style.background = 'transparent';
  const icon = document.getElementById('appIcon');
  if (icon) icon.href = settings.icon_url || 'data:,';
}
async function refreshUiSettings(force = false) {
  try {
    const data = await api('/api/settings', { cache: 'no-store' });
    const signature = JSON.stringify(data);
    if (!force && signature === uiSettingsSignature) return;
    uiSettingsSignature = signature;
    uiSettings = data;
    applyUiSettings(data);
  } catch (e) {
    /* 背景设置加载失败不影响主功能。 */
  }
}
refreshUiSettings(true);
// 管理员保存设置后，已打开的普通用户页面在 8 秒内同步；切回标签页时立即刷新。
setInterval(() => { if (!document.hidden) refreshUiSettings(); }, 8000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshUiSettings(); });
window.addEventListener('focus', () => refreshUiSettings());

const backToTopBtn = $('#backToTopBtn');
if (backToTopBtn) {
  const updateBackToTop = () => backToTopBtn.classList.toggle('hidden', window.scrollY < 320);
  window.addEventListener('scroll', updateBackToTop, { passive: true });
  backToTopBtn.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
  updateBackToTop();
}
