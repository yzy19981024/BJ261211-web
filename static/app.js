/*
 * 报价查询系统前端交互。
 * 主要功能入口：switchTab 页面切换；searchQuotes 搜索；copyQuote 复制；
 * loadDatabase 数据库列表；saveQuote 新增/修改；exportDatabase 导出。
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
let currentTab = 'search';
let dbItems = [];
let searchMode = 'fuzzy';
let dbPage = 0;
let dbPages = 1;
const DB_PAGE_SIZE = 20;
const quoteSheet = new Map();

async function api(url, opts={}) {
  const r = await fetch(url, opts);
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
  currentTab=tab;
  $$('.panel').forEach(x=>x.classList.toggle('hidden',x.id!==tab));
  $$('[data-tab]').forEach(x=>x.classList.toggle('active',x.dataset.tab===tab));
  if(tab==='batches') loadBatches();
  if(tab==='database'){ loadDatabase(); loadSources(); }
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
      return `<article class="item quote-card"><div class="section-head"><div><h3>${esc(q.product_code)} ${q.product_name?`· ${esc(q.product_name)}`:''}</h3><span class="muted">${q.source_type==='manual'?'手动新增':'Excel 数据'} · ${esc(q.quote_date)}</span></div><div><button onclick="copyQuote(${q.id})">一键复制</button><button class="secondary" onclick="showHistory('${encodeURIComponent(q.product_code)}')">历史报价</button></div></div>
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

$('#uploadBtn').onclick=async()=>{
  const f=$('#excel').files[0];if(!f){toast('请先选择 Excel 文件',true);return;}
  const fd=new FormData();fd.append('file',f);
  try{const d=await api('/api/batches',{method:'POST',body:fd});$('#uploadMsg').textContent=d.duplicate?'检测到相同文件，未重复导入':`上传成功，新增 ${d.inserted} 条报价记录`;$('#excel').value='';loadBatches();}
  catch(e){toast(e.message,true)}
};
async function loadBatches(){
  try{const d=await api('/api/batches');$('#batchesList').innerHTML=d.map(b=>`<div class="item"><b>#${b.id} ${esc(b.filename)}</b><p class="muted">上传：${esc(b.uploaded_at)}｜当前报价：${b.actual_count} 条</p><button class="secondary" onclick="viewBatch(${b.id})">查看数据</button><button class="danger" onclick="hideBatch(${b.id})">删除上传记录（仅隐藏）</button><div id="batch-${b.id}"></div></div>`).join('')||'<p class="muted">暂无可见上传记录</p>';}
  catch(e){toast(e.message,true)}
}
window.hideBatch=async id=>{if(!confirm('仅隐藏这条上传记录，不会删除其报价数据。是否继续？'))return;try{await api('/api/batches/'+id,{method:'DELETE'});loadBatches();toast('上传记录已隐藏')}catch(e){toast(e.message,true)}};
window.viewBatch=async id=>{try{const d=await api('/api/batches/'+id+'/quotes');$('#batch-'+id).innerHTML=`<p class="muted">共 ${d.length} 条报价</p>`+d.slice(0,30).map(q=>`<p class="muted">${esc(q.product_code)}｜${esc(q.quote_date)}｜${esc(q.market_price)}｜${esc(q.raw_quote).slice(0,100)}</p>`).join('')}catch(e){toast(e.message,true)}};

$('#dbSearchBtn').onclick=()=>{dbPage=0;loadDatabase(0);};
$('#newQuoteBtn').onclick=()=>showQuoteForm();
$('#backupBtn').onclick=async()=>{try{await api('/api/database/backup',{method:'POST'});loadBackups();toast('数据库备份成功')}catch(e){toast('备份失败：'+e.message,true)}};
$('#selectAll').onchange = event => {
  $$('[data-row-id]').forEach(checkbox => { checkbox.checked = event.target.checked; });
  updateSelectionCount();
};
$('#dbRows').addEventListener('change', event => {
  if (event.target.matches('[data-row-id]')) updateSelectionCount();
});
function selectedQuoteIds() {
  return $$('[data-row-id]:checked').map(checkbox => Number(checkbox.dataset.rowId));
}
function updateSelectionCount() {
  const count = selectedQuoteIds().length;
  $('#selectedCount').textContent = `已选择 ${count} 条记录`;
  $('#bulkDeleteBtn').disabled = count === 0;
  $('#selectAll').checked = dbItems.length > 0 && count === dbItems.length;
}
$('#bulkDeleteBtn').onclick = async () => {
  const ids = selectedQuoteIds();
  if (!ids.length) { toast('请先勾选要删除的记录', true); return; }
  if (!confirm(`确定永久删除所选的 ${ids.length} 条报价记录？`)) return;
  try {
    const result = await api('/api/database/quotes/bulk-delete', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ids})
    });
    await loadDatabase();
    toast(`已删除 ${result.deleted} 条记录`);
  } catch (error) { toast('批量删除失败：' + error.message, true); }
};
async function loadDatabase(page=dbPage){
  try{
    page=Number.isFinite(Number(page))?Math.max(0,Math.floor(Number(page))):dbPage;
    const q=$('#dbSearch').value,source=$('#sourceFilter').value;
    const d=await api(`/api/database/quotes?q=${encodeURIComponent(q)}&source=${encodeURIComponent(source)}&limit=${DB_PAGE_SIZE}&offset=${page*DB_PAGE_SIZE}`);
    const pages=Math.max(1,Math.ceil(d.total/DB_PAGE_SIZE));
    if(page>=pages&&page>0){return loadDatabase(pages-1);}
    dbPage=page;dbPages=pages;dbItems=d.items;
    $('#dbRows').innerHTML=dbItems.map(r=>`<tr><td><input type="checkbox" data-row-id="${r.id}"></td><td>${r.id}</td><td>${esc(r.product_code)}</td><td>${esc(r.product_name)}</td><td>${esc(r.market_price)}</td><td>${esc(r.purchase_price)}</td><td>${esc(r.discount)}</td><td>${esc(r.discount_factor)}</td><td class="${Number(r.recommended_discount_factor)>0.9?'highlight':''}">${esc(r.recommended_discount)}</td><td class="${Number(r.recommended_discount_factor)>0.9?'highlight':''}">${esc(r.recommended_price)}</td><td>${esc(r.lead_time)}</td><td>${esc(r.quote_date)}</td><td>${r.source_type==='manual'?'手动':'Excel'}</td><td><button class="small secondary" onclick="editQuote(${r.id})">修改</button><button class="small danger" onclick="deleteQuote(${r.id})">删除</button></td></tr>`).join('')||'<tr><td colspan="14">暂无数据</td></tr>';
    $('#dbInfo').textContent=`第 ${dbPage+1} / ${pages} 页；共 ${d.total} 条，当前显示 ${d.shown} 条。`;
    renderPagination(pages);
    $('#selectAll').checked = false;
    updateSelectionCount();
  }catch(e){toast(e.message,true)}
}
function renderPagination(pages){
  dbPages=pages;
  const el=$('#pagination');if(!el)return;
  const prev=dbPage<=0,next=dbPage>=pages-1;
  el.innerHTML=`<button type="button" class="secondary" data-page-action="first" ${prev?'disabled':''} title="第一页" aria-label="第一页">«</button>
    <button type="button" class="secondary" data-page-action="prev" ${prev?'disabled':''} title="上一页" aria-label="上一页">‹</button>
    <span class="page-indicator">${dbPage+1} / ${pages}</span>
    <button type="button" class="secondary" data-page-action="next" ${next?'disabled':''} title="下一页" aria-label="下一页">›</button>
    <button type="button" class="secondary" data-page-action="last" ${next?'disabled':''} title="最后一页" aria-label="最后一页">»</button>`;
}
$('#pagination').addEventListener('click', event=>{
  const btn=event.target.closest('[data-page-action]');
  if(!btn||btn.disabled)return;
  const action=btn.dataset.pageAction;
  const target=action==='first'?0:action==='last'?dbPages-1:action==='prev'?dbPage-1:dbPage+1;
  loadDatabase(target);
});
function showQuoteForm(row={}){
  const isEdit=!!row.id;
  const fields=[['product_code','货号'],['product_name','名称'],['market_price','原价/市场价'],['purchase_price','采购价格'],['discount','折扣（如52折）'],['discount_factor','折扣系数（如0.52）'],['lead_time','货期'],['salesperson','报价人'],['quote_date','报价日期'],['quote_time','报价时间'],['raw_quote','原始报价聊天记录文本']];
  $('#editForm').classList.remove('hidden');
  $('#editForm').innerHTML=`<div class="section-head"><h3>${isEdit?'修改报价数据':'新增报价数据'}</h3><button class="secondary" onclick="closeQuoteForm()">关闭</button></div><div class="form-grid">${fields.map(([k,l])=>`<label>${l}${k==='raw_quote'?`<textarea name="${k}">${esc(row[k]||'')}</textarea>`:`<input name="${k}" value="${esc(row[k]||'')}">`}</label>`).join('')}</div><p class="muted">采购价格或折扣系数缺失时，系统按规则补算；两者均有值时保留原始值，不自动覆盖。</p><button id="saveQuoteBtn">保存</button>`;
  $('#saveQuoteBtn').onclick=async()=>{
    const data={};fields.forEach(([k])=>data[k]=$(`#editForm [name="${k}"]`).value);
    data.discount_factor=data.discount_factor===''?null:Number(data.discount_factor);
    data.source_type=isEdit?(row.source_type||'manual'):'manual';data.batch_id=isEdit?row.batch_id:null;
    try{await api(isEdit?`/api/database/quotes/${row.id}`:'/api/database/quotes',{method:isEdit?'PUT':'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});closeQuoteForm();loadDatabase();toast('保存成功')}catch(e){toast(e.message,true)}
  };
}
window.closeQuoteForm=()=>{$('#editForm').classList.add('hidden');$('#editForm').innerHTML=''};
window.editQuote=id=>{const row=dbItems.find(x=>x.id===id);if(row)showQuoteForm(row)};
window.deleteQuote=async id=>{if(!confirm('确定删除这条报价记录？删除前会自动备份数据库。'))return;try{await api('/api/database/quotes/'+id,{method:'DELETE'});loadDatabase();toast('记录已删除')}catch(e){toast(e.message,true)}};

async function loadSources(){
  try{const d=await api('/api/batches/all-sources');
    $('#sourceList').innerHTML=d.map(b=>`<div class="source-row"><div><b>#${b.id} ${esc(b.filename)}</b><div class="muted">${b.upload_visible?'上传记录可见':'上传记录已隐藏'}｜报价 ${b.actual_count} 条 ${b.data_purged_at?'｜数据已清空':''}</div></div><div>${b.upload_visible?'':`<button class="small secondary" onclick="restoreBatch(${b.id})">恢复上传记录</button>`}<button class="small danger" onclick="purgeBatch(${b.id},${b.actual_count})">永久删除该批次报价</button></div></div>`).join('')||'<p class="muted">暂无 Excel 来源</p>';
    $('#exportBatch').innerHTML=d.map(b=>`<option value="${b.id}">#${b.id} ${esc(b.filename)}（${b.actual_count}条）</option>`).join('');
  }catch(e){toast(e.message,true)}
}
window.restoreBatch=async id=>{try{await api(`/api/batches/${id}/restore`,{method:'POST'});loadSources();loadBatches();toast('已恢复上传记录')}catch(e){toast(e.message,true)}};
window.purgeBatch=async(id,count)=>{if(!confirm(`即将永久删除该批次的 ${count} 条报价数据。系统会先自动备份，来源记录保留。确认继续？`))return;try{const d=await api(`/api/batches/${id}/data`,{method:'DELETE'});loadSources();loadDatabase();toast(`已删除 ${d.deleted_quotes} 条报价`)}catch(e){toast('删除失败：'+e.message,true)}};
$('#exportScope').onchange=()=>$('#exportBatch').classList.toggle('hidden',$('#exportScope').value!=='batch');
$('#exportBtn').onclick=()=>{
  const scope=$('#exportScope').value;let url='/api/database/export?scope='+scope;
  if(scope==='filtered')url+='&q='+encodeURIComponent($('#dbSearch').value)+'&source='+encodeURIComponent($('#sourceFilter').value);
  if(scope==='batch'){
    if(!$('#exportBatch').value){toast('请先选择导出批次',true);return;}
    url+='&batch_id='+$('#exportBatch').value;
  }
  if(scope==='selected'){const ids=$$('[data-row-id]:checked').map(x=>x.dataset.rowId);if(!ids.length){toast('请先勾选要导出的数据',true);return;}url+='&ids='+ids.join(',');}
  // 直接交给浏览器/Qt WebEngine 发起下载，避免 blob 在桌面版中不触发 downloadRequested。
  const a=document.createElement('a');a.href=url;a.download='报价数据库导出.xlsx';document.body.appendChild(a);a.click();a.remove();
  toast('已发起导出，请在保存对话框中选择保存位置');
};
loadBatches();

async function loadBackups(){
  try{const d=await api('/api/database/backups');$('#backupList').innerHTML=d.map(b=>`<div class="source-row"><div><b>${esc(b.name)}</b><div class="muted">${esc(b.modified_at)}｜${(b.size/1024/1024).toFixed(2)} MB</div></div><div><button class="small danger" onclick="restoreBackup('${encodeURIComponent(b.name)}')">恢复此备份</button><button class="small danger" onclick="deleteBackup('${encodeURIComponent(b.name)}')">删除</button></div></div>`).join('')||'<p class="muted">暂无备份文件</p>';}catch(e){toast(e.message,true)}
}
window.restoreBackup=async encoded=>{const name=decodeURIComponent(encoded);if(!confirm(`确认恢复备份「${name}」？当前数据库会先自动备份，然后被该备份内容替换。`))return;try{await api('/api/database/restore/'+encodeURIComponent(name),{method:'POST'});await loadDatabase();await loadSources();toast('数据库恢复成功')}catch(e){toast('恢复失败：'+e.message,true)}};
window.deleteBackup=async encoded=>{const name=decodeURIComponent(encoded);if(!confirm(`确定删除备份「${name}」？只删除备份文件，不影响当前数据库。`))return;try{await api('/api/database/backups/'+encodeURIComponent(name),{method:'DELETE'});loadBackups();toast('备份已删除')}catch(e){toast('删除失败：'+e.message,true)}};
$('#sourcesBtn').onclick=async()=>{await loadSources();$('#sourcesModal').classList.remove('hidden');};
$('#backupsBtn').onclick=async()=>{await loadBackups();$('#backupsModal').classList.remove('hidden');};
$('#closeSourcesBtn').onclick=()=>$('#sourcesModal').classList.add('hidden');
$('#closeBackupsBtn').onclick=()=>$('#backupsModal').classList.add('hidden');
$('#sourcesModal').onclick=event=>{if(event.target.id==='sourcesModal')$('#sourcesModal').classList.add('hidden');};
$('#backupsModal').onclick=event=>{if(event.target.id==='backupsModal')$('#backupsModal').classList.add('hidden');};

/* ---------------- 界面设置与背景媒体 ---------------- */
let uiSettings = null;
let uiDraft = null;

function cloneSettings(value) { return JSON.parse(JSON.stringify(value)); }
function formatBytes(n) {
  n = Number(n) || 0;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}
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
  document.documentElement.style.setProperty('--page-bg-color', p.color);
  document.body.style.background = 'transparent';
}
function renderSettings() {
  if (!uiDraft) return;
  ['header', 'page'].forEach(area => {
    const cfg = uiDraft[area];
    const color = $(`[data-setting-color="${area}"]`);
    const opacity = $(`[data-setting-opacity="${area}"]`);
    const label = $(`[data-opacity-label="${area}"]`);
    if (color) { color.value = cfg.color; color.disabled = cfg.media.length > 0; }
    if (opacity) { opacity.value = String(cfg.opacity); opacity.disabled = false; }
    if (label) label.textContent = `${cfg.opacity}%`;
    const count = $(`[data-media-count="${area}"]`);
    if (count) count.textContent = `${cfg.media.length} / 3`;
    const upload = $(`[data-upload-area="${area}"]`);
    if (upload) {
      upload.disabled = cfg.media.length >= 3;
      const wrap = upload.closest('.upload-label');
      if (wrap) wrap.classList.toggle('disabled', cfg.media.length >= 3);
    }
    const list = $(`[data-media-list="${area}"]`);
    if (list) {
      list.innerHTML = cfg.media.map(item => `
        <div class="media-item ${item.id === cfg.active ? 'active' : ''}">
          ${item.type === 'video'
            ? `<video class="media-thumb" src="${esc(item.url)}" muted preload="metadata"></video>`
            : `<img class="media-thumb" src="${esc(item.url)}" alt="">`}
          <div class="media-meta"><span>${item.type === 'video' ? '视频' : '图片'} · ${formatBytes(item.size)}</span><span>${item.id === cfg.active ? '使用中' : ''}</span></div>
          <div class="media-actions"><button class="small secondary" data-media-use="${item.id}" data-area="${area}">设为背景</button><button class="small danger" data-media-delete="${item.id}" data-area="${area}">删除</button></div>
        </div>`).join('') || '<p class="muted">暂无媒体</p>';
    }
  });
}
async function loadUiSettings() {
  try {
    uiSettings = await api('/api/settings');
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
  } catch (e) {
    toast('界面设置加载失败：' + e.message, true);
  }
}
async function openSettings() {
  try {
    uiSettings = await api('/api/settings');
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
    $('#settingsModal').classList.remove('hidden');
  } catch (e) {
    toast('界面设置加载失败：' + e.message, true);
  }
}
function closeSettings() {
  $('#settingsModal').classList.add('hidden');
  if (uiSettings) {
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
  }
}
async function uploadUiMedia(area, input) {
  const file = input.files && input.files[0];
  if (!file) return;
  const fd = new FormData();
  fd.append('file', file);
  try {
    uiSettings = await api(`/api/settings/media/${area}`, { method: 'POST', body: fd });
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
    toast('媒体已上传');
  } catch (e) {
    toast('上传失败：' + e.message, true);
  } finally {
    input.value = '';
  }
}
async function deleteUiMedia(area, id) {
  if (!confirm('确定删除这个媒体文件？')) return;
  try {
    uiSettings = await api(`/api/settings/media/${area}/${id}`, { method: 'DELETE' });
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
    toast('媒体已删除');
  } catch (e) {
    toast('删除失败：' + e.message, true);
  }
}
$('#settingsBtn').onclick = openSettings;
$('#closeSettingsBtn').onclick = closeSettings;
$('#settingsModal').onclick = event => {
  if (event.target.id === 'settingsModal') closeSettings();
};
$$('[data-setting-color]').forEach(input => input.addEventListener('input', () => {
  uiDraft[input.dataset.settingColor].color = input.value;
  applyUiSettings(uiDraft);
}));
$$('[data-setting-opacity]').forEach(input => input.addEventListener('input', () => {
  const area = input.dataset.settingOpacity;
  uiDraft[area].opacity = Number(input.value) || 0;
  $(`[data-opacity-label="${area}"]`).textContent = `${uiDraft[area].opacity}%`;
  applyUiSettings(uiDraft);
}));
$$('[data-upload-area]').forEach(input => input.addEventListener('change', () => uploadUiMedia(input.dataset.uploadArea, input)));
$('#settingsModal').addEventListener('click', event => {
  const use = event.target.closest('[data-media-use]');
  if (use) {
    const area = use.dataset.area;
    uiDraft[area].active = use.dataset.mediaUse;
    renderSettings();
    applyUiSettings(uiDraft);
    return;
  }
  const del = event.target.closest('[data-media-delete]');
  if (del) deleteUiMedia(del.dataset.area, del.dataset.mediaDelete);
});
$('#saveSettingsBtn').onclick = async () => {
  try {
    const payload = {};
    ['header', 'page'].forEach(area => {
      payload[area] = {
        color: uiDraft[area].color,
        opacity: uiDraft[area].opacity,
        active: uiDraft[area].active,
      };
    });
    uiSettings = await api('/api/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
    toast('界面设置已保存');
  } catch (e) {
    toast('保存失败：' + e.message, true);
  }
};
$('#resetSettingsBtn').onclick = () => {
  ['header', 'page'].forEach(area => {
    uiDraft[area].color = area === 'header' ? '#172b45' : '#f3f6fa';
    uiDraft[area].opacity = 100;
    uiDraft[area].active = uiDraft[area].media[0] ? uiDraft[area].media[0].id : null;
  });
  renderSettings();
  applyUiSettings(uiDraft);
  $('#settingsMsg').textContent = '已恢复默认，点击“保存设置”生效';
};
loadUiSettings();

const backToTopBtn = $('#backToTopBtn');
if (backToTopBtn) {
  const updateBackToTop = () => backToTopBtn.classList.toggle('hidden', window.scrollY < 320);
  window.addEventListener('scroll', updateBackToTop, { passive: true });
  backToTopBtn.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
  updateBackToTop();
}
