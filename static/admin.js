/*
 * 管理后台交互：账号管理、数据库管理、数据分析、界面设置。
 * 所有数据操作都调用管理员 API；401 时自动跳转 /admin/login。
 */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

async function api(url, opts = {}) {
  // 管理列表必须绕过浏览器缓存，否则禁用/重置后表格可能仍显示旧数据。
  opts = { cache: 'no-store', ...opts };
  const r = await fetch(url, opts);
  if (r.status === 401) {
    window.location.href = '/admin/login?next=' + encodeURIComponent('/admin');
    throw Error('管理员登录已失效');
  }
  if (!r.ok) {
    let d = {};
    try { d = await r.json(); } catch {}
    throw Error(d.detail || '请求失败');
  }
  const type = r.headers.get('content-type') || '';
  return type.includes('application/json') ? r.json() : r.blob();
}
function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function toast(message, error = false) {
  const el = $('#toast');
  el.textContent = message;
  el.className = 'toast show' + (error ? ' error' : '');
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.className = 'toast', 2200);
}

/* ---------------- 后台导航 ---------------- */
let currentAdminTab = 'accounts';
function switchAdminTab(tab) {
  // 未保存的界面设置预览在离开时恢复为已保存值。
  if (currentAdminTab === 'settings' && tab !== 'settings' && uiSettings) {
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
  }
  currentAdminTab = tab;
  $$('.panel').forEach(x => x.classList.toggle('hidden', x.id !== tab));
  $$('[data-admin-tab]').forEach(x => x.classList.toggle('active', x.dataset.adminTab === tab));
  if (tab === 'accounts') loadAccounts();
  if (tab === 'database') { loadDatabase(); loadSources(); }
  if (tab === 'analytics') loadAnalytics(1);
  if (tab === 'settings') loadSettingsTab();
}
$$('[data-admin-tab]').forEach(b => b.addEventListener('click', () => switchAdminTab(b.dataset.adminTab)));

/* ---------------- 账号管理 ---------------- */
let accountsCache = { users: [], admins: [] };
let userPage = 1;
let userPages = 1;
let userTotal = 0;
function accountName(kind, id) {
  const row = (accountsCache[kind] || []).find(x => Number(x.id) === Number(id));
  return row ? row.username : String(id);
}
function accountRows(rows, kind) {
  if (!rows.length) return `<tr><td colspan="6" class="muted">暂无账号</td></tr>`;
  return rows.map(a => {
    const approval = a.approval_status || 'approved';
    const statusHtml = approval === 'pending'
      ? '<span class="status-pending">待审核</span>'
      : approval === 'rejected'
        ? '<span class="status-rejected">已拒绝</span>'
        : a.is_active ? '<span class="status-on">启用</span>' : '<span class="status-off">已禁用</span>';
    let actions = `<button class="small" data-account-action="save" data-account-kind="${kind}" data-account-id="${a.id}">保存</button>`;
    if (kind === 'users' && approval === 'pending') {
      actions += `<button class="small" data-account-action="approve" data-account-kind="${kind}" data-account-id="${a.id}">通过</button>`;
      actions += `<button class="small danger" data-account-action="reject" data-account-kind="${kind}" data-account-id="${a.id}">拒绝</button>`;
    } else if (kind === 'users' && approval === 'rejected') {
      actions += `<button class="small" data-account-action="approve" data-account-kind="${kind}" data-account-id="${a.id}">通过</button>`;
    } else {
      actions += `<button class="small ${a.is_active ? 'secondary' : ''}" data-account-action="toggle" data-account-kind="${kind}" data-account-id="${a.id}" data-account-active="${a.is_active ? 'false' : 'true'}">${a.is_active ? '禁用' : '启用'}</button>`;
    }
    actions += `<button class="small secondary" data-account-action="reset" data-account-kind="${kind}" data-account-id="${a.id}">重置为123456</button>`;
    actions += `<button class="small danger" data-account-action="delete" data-account-kind="${kind}" data-account-id="${a.id}">删除</button>`;
    return `
    <tr class="${a.is_active ? '' : 'disabled-row'}">
      <td>${a.id}</td>
      <td><input id="acc-user-${kind}-${a.id}" class="account-input" value="${esc(a.username)}" autocomplete="off"></td>
      <td><input id="acc-pass-${kind}-${a.id}" class="account-input" value="${esc(a.password || '')}" placeholder="${a.password ? '' : '未记录，请重置'}" autocomplete="off"></td>
      <td>${statusHtml}</td>
      <td>${esc(a.created_at)}</td>
      <td>${actions}</td>
    </tr>`;
  }).join('');
}
function renderUserPager() {
  const pager = $('#userPager');
  if (!pager) return;
  pager.innerHTML = `
    <button type="button" data-page="1" ${userPage <= 1 ? 'disabled' : ''} title="第一页">«</button>
    <button type="button" data-page="${userPage - 1}" ${userPage <= 1 ? 'disabled' : ''} title="上一页">‹</button>
    <span class="page-indicator">${userPage} / ${userPages}</span>
    <button type="button" data-page="${userPage + 1}" ${userPage >= userPages ? 'disabled' : ''} title="下一页">›</button>
    <button type="button" data-page="${userPages}" ${userPage >= userPages ? 'disabled' : ''} title="最后一页">»</button>
    <input id="userPageInput" type="number" min="1" max="${userPages}" value="${userPage}" aria-label="指定页码">
    <button type="button" id="userGoBtn">跳转</button>
    <span class="muted">共 ${userTotal} 个用户</span>`;
}
async function loadAccounts(page = userPage) {
  try {
    const q = ($('#userSearch')?.value || '').trim();
    const status = $('#userStatus')?.value || 'all';
    const query = new URLSearchParams({
      user_page: String(page), user_page_size: '5', user_q: q,
      user_status: status, _t: String(Date.now()),
    });
    const d = await api('/api/admin/accounts?' + query.toString());
    accountsCache = { users: d.users || [], admins: d.admins || [] };
    userPage = Number(d.user_page) || 1;
    userPages = Number(d.user_pages) || 1;
    userTotal = Number(d.user_total) || 0;
    // 删除最后一页唯一账号后自动回到上一页。
    if (!accountsCache.users.length && userTotal > 0 && userPage > 1) {
      return loadAccounts(userPage - 1);
    }
    $('#usersRows').innerHTML = accountRows(d.users || [], 'users');
    $('#adminsRows').innerHTML = accountRows(d.admins || [], 'admins');
    renderUserPager();
  } catch (e) { toast(e.message, true); }
}
window.saveAccount = async (kind, id) => {
  const row = (accountsCache[kind] || []).find(x => Number(x.id) === Number(id));
  if (!row) return;
  const username = $(`#acc-user-${kind}-${id}`).value.trim();
  const password = $(`#acc-pass-${kind}-${id}`).value;
  const payload = {};
  if (username !== row.username) payload.username = username;
  if (password && password !== (row.password || '')) payload.password = password;
  if (!Object.keys(payload).length) { toast('没有需要保存的修改'); return; }
  try {
    await api(`/api/admin/${kind}/${id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    await loadAccounts(userPage);
    toast('账号已更新');
  } catch (e) { toast(e.message, true); }
};
window.toggleAccount = async (kind, id, active) => {
  const label = kind === 'users' ? '用户' : '管理员';
  if (!active && !confirm(`确定禁用该${label}？禁用后其现有会话立即失效。`)) return;
  try {
    await api(`/api/admin/${kind}/${id}/active`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ is_active: active }),
    });
    await loadAccounts(userPage);
    toast(active ? '账号已启用' : '账号已禁用');
  } catch (e) { toast(e.message, true); }
};
window.approveAccount = async (kind, id) => {
  try {
    await api(`/api/admin/${kind}/${id}/approve`, { method: 'POST' });
    await loadAccounts(userPage);
    toast('注册申请已通过');
  } catch (e) { toast(e.message, true); }
};
window.rejectAccount = async (kind, id) => {
  const name = accountName(kind, id);
  if (!confirm(`确定拒绝「${name}」的注册申请？`)) return;
  try {
    await api(`/api/admin/${kind}/${id}/reject`, { method: 'POST' });
    await loadAccounts(userPage);
    toast('注册申请已拒绝');
  } catch (e) { toast(e.message, true); }
};
window.resetAccountPassword = async (kind, id) => {
  const name = accountName(kind, id);
  if (!confirm(`确定把「${name}」的密码重置为 123456？`)) return;
  try {
    await api(`/api/admin/${kind}/${id}/password`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: '123456' }),
    });
    await loadAccounts(userPage);
    toast('密码已重置为 123456');
  } catch (e) { toast(e.message, true); }
};
window.deleteAccount = async (kind, id) => {
  const name = accountName(kind, id);
  if (!confirm(`确定永久删除账号「${name}」？该操作不可撤销。`)) return;
  try {
    await api(`/api/admin/${kind}/${id}`, { method: 'DELETE' });
    await loadAccounts(userPage);
    toast('账号已删除');
  } catch (e) { toast(e.message, true); }
};
// 账号表格在每次加载后重建，使用事件委托避免内联 onclick 受旧缓存/作用域影响。
document.addEventListener('click', event => {
  const button = event.target.closest('[data-account-action]');
  if (!button) return;
  event.preventDefault();
  const kind = button.dataset.accountKind;
  const id = Number(button.dataset.accountId);
  const action = button.dataset.accountAction;
  if (action === 'save') saveAccount(kind, id);
  if (action === 'toggle') toggleAccount(kind, id, button.dataset.accountActive === 'true');
  if (action === 'approve') approveAccount(kind, id);
  if (action === 'reject') rejectAccount(kind, id);
  if (action === 'reset') resetAccountPassword(kind, id);
  if (action === 'delete') deleteAccount(kind, id);
});
$('#userPager').addEventListener('click', event => {
  const pageBtn = event.target.closest('button[data-page]');
  if (pageBtn && !pageBtn.disabled) loadAccounts(Number(pageBtn.dataset.page));
  const goBtn = event.target.closest('#userGoBtn');
  if (goBtn) {
    const input = $('#userPageInput');
    const target = Math.max(1, Math.min(userPages, Number(input.value) || 1));
    loadAccounts(target);
  }
});
$('#userPager').addEventListener('keydown', event => {
  if (event.target.id === 'userPageInput' && event.key === 'Enter') {
    const target = Math.max(1, Math.min(userPages, Number(event.target.value) || 1));
    loadAccounts(target);
  }
});
$('#userSearchBtn').onclick = () => loadAccounts(1);
$('#userSearch').addEventListener('keydown', event => {
  if (event.key === 'Enter') loadAccounts(1);
});
$('#userStatus').addEventListener('change', () => loadAccounts(1));
$('#userResetFilterBtn').onclick = () => {
  $('#userSearch').value = '';
  $('#userStatus').value = 'all';
  loadAccounts(1);
};
$('#refreshAccountsBtn').onclick = () => loadAccounts(userPage);
$('#addAdminForm').onsubmit = async event => {
  event.preventDefault();
  const username = $('#newAdminUsername').value.trim();
  const password = $('#newAdminPassword').value;
  try {
    await api('/api/admin/admins', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password }),
    });
    $('#newAdminUsername').value = '';
    $('#newAdminPassword').value = '';
    await loadAccounts();
    toast('管理员已创建');
  } catch (e) { toast(e.message, true); }
};

/* ---------------- 数据库管理 ---------------- */
const DB_PAGE_SIZE = 20;
const DB_COLUMN_STORAGE = 'bj261211.database.columns.v1';
const DB_COLUMNS = [
  { key: 'id', label: 'ID', render: r => String(r.id) },
  { key: 'product_code', label: '货号', render: r => esc(r.product_code) },
  { key: 'product_name', label: '名称', render: r => esc(r.product_name) },
  { key: 'market_price', label: '原价', render: r => esc(r.market_price) },
  { key: 'purchase_price', label: '采购价', render: r => esc(r.purchase_price) },
  { key: 'discount', label: '折扣', render: r => esc(r.discount) },
  { key: 'discount_factor', label: '折扣系数', render: r => esc(r.discount_factor) },
  { key: 'recommended_discount', label: '推荐折扣', render: r => `<span class="${Number(r.recommended_discount_factor) > 0.9 ? 'highlight' : ''}">${esc(r.recommended_discount)}</span>` },
  { key: 'recommended_price', label: '推荐价格', render: r => `<span class="${Number(r.recommended_discount_factor) > 0.9 ? 'highlight' : ''}">${esc(r.recommended_price)}</span>` },
  { key: 'lead_time', label: '货期', render: r => esc(r.lead_time) },
  { key: 'quote_date', label: '报价日期', render: r => esc(r.quote_date) },
  { key: 'quote_time', label: '报价时间', render: r => esc(r.quote_time) },
  { key: 'salesperson', label: '报价人', render: r => esc(r.salesperson) },
  { key: 'uploaded_by', label: '上传人', render: r => esc(r.uploaded_by || '') },
  { key: 'uploaded_at', label: '上传时间', render: r => esc(r.uploaded_at || '') },
  { key: 'source', label: '来源', render: r => r.source_type === 'manual' ? '手动' : 'Excel' },
  { key: 'batch', label: '来源批次', render: r => esc(r.batch_filename || (r.source_type === 'manual' ? '手动新增' : '—')) },
];
let dbItems = [];
let dbPage = 0;
let dbPages = 1;
let visibleColumns = loadVisibleColumns();
function loadVisibleColumns() {
  const all = DB_COLUMNS.map(c => c.key);
  const raw = localStorage.getItem(DB_COLUMN_STORAGE);
  if (!raw) return new Set(all);
  try {
    const saved = JSON.parse(raw);
    if (!Array.isArray(saved)) return new Set(all);
    return new Set(saved.filter(key => all.includes(key)));
  } catch { return new Set(all); }
}
function saveVisibleColumns() {
  // 按固定列顺序保存，勾选顺序不影响表格顺序。
  const keys = DB_COLUMNS.filter(c => visibleColumns.has(c.key)).map(c => c.key);
  localStorage.setItem(DB_COLUMN_STORAGE, JSON.stringify(keys));
}
function renderColumnOptions() {
  $('#columnOptions').innerHTML = DB_COLUMNS.map(c =>
    `<label class="check"><input type="checkbox" data-db-column="${c.key}" ${visibleColumns.has(c.key) ? 'checked' : ''}> ${c.label}</label>`
  ).join('');
  $$('[data-db-column]').forEach(input => input.addEventListener('change', () => {
    if (input.checked) visibleColumns.add(input.dataset.dbColumn);
    else visibleColumns.delete(input.dataset.dbColumn);
    saveVisibleColumns();
    renderDbHead();
    renderDbRows();
  }));
}
function renderDbHead() {
  const cols = DB_COLUMNS.filter(c => visibleColumns.has(c.key));
  $('#dbHeadRow').innerHTML = `<th class="select-col"><input type="checkbox" id="selectAll" title="全选当前页"></th>`
    + cols.map(c => `<th>${esc(c.label)}</th>`).join('')
    + '<th>操作</th>';
}
function renderDbRows() {
  const cols = DB_COLUMNS.filter(c => visibleColumns.has(c.key));
  $('#dbRows').innerHTML = dbItems.map(r => `
    <tr>
      <td class="select-col"><input type="checkbox" data-row-id="${r.id}"></td>
      ${cols.map(c => `<td>${c.render(r)}</td>`).join('')}
      <td class="row-actions"><button class="small secondary" onclick="editQuote(${r.id})">修改</button><button class="small danger" onclick="deleteQuote(${r.id})">删除</button></td>
    </tr>`).join('') || `<tr><td colspan="${cols.length + 2}" class="muted">暂无数据</td></tr>`;
  updateSelectionCount();
}
renderColumnOptions();
renderDbHead();

function selectedQuoteIds() {
  return $$('[data-row-id]:checked').map(checkbox => Number(checkbox.dataset.rowId));
}
function updateSelectionCount() {
  const count = selectedQuoteIds().length;
  $('#selectedCount').textContent = `已选择 ${count} 条记录`;
  $('#bulkDeleteBtn').disabled = count === 0;
  const selectAll = $('#selectAll');
  if (selectAll) selectAll.checked = dbItems.length > 0 && count === dbItems.length;
}
$('#dbTable').addEventListener('change', event => {
  if (event.target.id === 'selectAll') {
    $$('[data-row-id]').forEach(checkbox => { checkbox.checked = event.target.checked; });
    updateSelectionCount();
  } else if (event.target.matches('[data-row-id]')) {
    updateSelectionCount();
  }
});
$('#dbSearchBtn').onclick = () => { dbPage = 0; loadDatabase(0); };
$('#newQuoteBtn').onclick = () => showQuoteForm();

async function loadDatabase(page = dbPage) {
  try {
    page = Number.isFinite(Number(page)) ? Math.max(0, Math.floor(Number(page))) : dbPage;
    const q = $('#dbSearch').value, source = $('#sourceFilter').value;
    const d = await api(`/api/database/quotes?q=${encodeURIComponent(q)}&source=${encodeURIComponent(source)}&limit=${DB_PAGE_SIZE}&offset=${page * DB_PAGE_SIZE}`);
    const pages = Math.max(1, Math.ceil(d.total / DB_PAGE_SIZE));
    if (page >= pages && page > 0) return loadDatabase(pages - 1);
    dbPage = page; dbPages = pages; dbItems = d.items;
    renderDbHead();
    renderDbRows();
    $('#dbInfo').textContent = `第 ${dbPage + 1} / ${pages} 页；共 ${d.total} 条，当前显示 ${d.shown} 条。`;
    renderPagination(pages);
  } catch (e) { toast(e.message, true); }
}
function renderPagination(pages) {
  dbPages = pages;
  const el = $('#pagination');
  if (!el) return;
  const prev = dbPage <= 0, next = dbPage >= pages - 1;
  el.innerHTML = `<button type="button" class="secondary" data-page-action="first" ${prev ? 'disabled' : ''} title="第一页" aria-label="第一页">«</button>
    <button type="button" class="secondary" data-page-action="prev" ${prev ? 'disabled' : ''} title="上一页" aria-label="上一页">‹</button>
    <span class="page-indicator">${dbPage + 1} / ${pages}</span>
    <button type="button" class="secondary" data-page-action="next" ${next ? 'disabled' : ''} title="下一页" aria-label="下一页">›</button>
    <button type="button" class="secondary" data-page-action="last" ${next ? 'disabled' : ''} title="最后一页" aria-label="最后一页">»</button>`;
}
$('#pagination').addEventListener('click', event => {
  const btn = event.target.closest('[data-page-action]');
  if (!btn || btn.disabled) return;
  const action = btn.dataset.pageAction;
  const target = action === 'first' ? 0 : action === 'last' ? dbPages - 1 : action === 'prev' ? dbPage - 1 : dbPage + 1;
  loadDatabase(target);
});

/* ---------------- 按批次/全部删除报价记录 ---------------- */
async function loadBatchDeleteOptions() {
  const d = await api('/api/batches/all-sources');
  const select = $('#batchDeleteSelect');
  select.innerHTML = d.map(b => `<option value="${b.id}">#${b.id} ${esc(b.filename)}（${b.actual_count} 条报价）</option>`).join('');
  select.disabled = !d.length;
  $('#batchDeleteConfirm').disabled = !d.length;
  $('#batchDeleteMsg').textContent = d.length ? '' : '暂无可删除的 Excel 上传批次';
}
$('#batchDeleteBtn').onclick = async () => {
  try {
    await loadBatchDeleteOptions();
    $('#batchDeleteModal').classList.remove('hidden');
  } catch (e) { toast(e.message, true); }
};
$('#closeBatchDeleteBtn').onclick = () => $('#batchDeleteModal').classList.add('hidden');
$('#batchDeleteModal').onclick = event => {
  if (event.target.id === 'batchDeleteModal') $('#batchDeleteModal').classList.add('hidden');
};
$('#batchDeleteConfirm').onclick = async () => {
  const select = $('#batchDeleteSelect');
  const batchId = select.value;
  const label = select.options[select.selectedIndex]?.textContent || `#${batchId}`;
  if (!batchId) { toast('请选择批次', true); return; }
  if (!confirm(`即将永久删除「${label}」的全部报价记录。系统会先自动备份，来源批次保留。确认继续？`)) return;
  try {
    const d = await api(`/api/database/quotes/batch/${batchId}`, { method: 'DELETE' });
    $('#batchDeleteModal').classList.add('hidden');
    await loadDatabase(0);
    await loadSources();
    toast(`已删除该批次 ${d.deleted} 条报价记录`);
  } catch (e) { toast('删除失败：' + e.message, true); }
};
$('#deleteAllBtn').onclick = async () => {
  if (!confirm('即将永久删除数据库中的全部报价记录。系统会先自动备份，批次来源保留。是否继续？')) return;
  if (!confirm('再次确认：删除全部报价记录？此操作不可恢复，只能通过备份恢复。')) return;
  try {
    const d = await api('/api/database/quotes/all', { method: 'DELETE' });
    await loadDatabase(0);
    await loadSources();
    toast(`已删除全部 ${d.deleted} 条报价记录`);
  } catch (e) { toast('删除失败：' + e.message, true); }
};

function showQuoteForm(row = {}) {
  const isEdit = !!row.id;
  const fields = [['product_code', '货号'], ['product_name', '名称'], ['market_price', '原价/市场价'], ['purchase_price', '采购价格'], ['discount', '折扣（如52折）'], ['discount_factor', '折扣系数（如0.52）'], ['lead_time', '货期'], ['salesperson', '报价人'], ['quote_date', '报价日期'], ['quote_time', '报价时间'], ['raw_quote', '原始报价聊天记录文本']];
  $('#editForm').classList.remove('hidden');
  $('#editForm').innerHTML = `<div class="section-head"><h3>${isEdit ? '修改报价数据' : '新增报价数据'}</h3><button class="secondary" onclick="closeQuoteForm()">关闭</button></div><div class="form-grid">${fields.map(([k, l]) => `<label>${l}${k === 'raw_quote' ? `<textarea name="${k}">${esc(row[k] || '')}</textarea>` : `<input name="${k}" value="${esc(row[k] || '')}">`}</label>`).join('')}</div><p class="muted">采购价格或折扣系数缺失时，系统按规则补算；两者均有值时保留原始值，不自动覆盖。${isEdit ? '编辑不会改变上传人和上传时间。' : '手动新增记录的上传人记为当前管理员，上传时间为当前时间。'}</p><button id="saveQuoteBtn">保存</button>`;
  $('#saveQuoteBtn').onclick = async () => {
    const data = {};
    fields.forEach(([k]) => data[k] = $(`#editForm [name="${k}"]`).value);
    data.discount_factor = data.discount_factor === '' ? null : Number(data.discount_factor);
    data.source_type = isEdit ? (row.source_type || 'manual') : 'manual';
    data.batch_id = isEdit ? row.batch_id : null;
    try {
      await api(isEdit ? `/api/database/quotes/${row.id}` : '/api/database/quotes', {
        method: isEdit ? 'PUT' : 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
      });
      closeQuoteForm();
      loadDatabase();
      toast('保存成功');
    } catch (e) { toast(e.message, true); }
  };
}
window.closeQuoteForm = () => { $('#editForm').classList.add('hidden'); $('#editForm').innerHTML = ''; };
window.editQuote = id => { const row = dbItems.find(x => x.id === id); if (row) showQuoteForm(row); };
window.deleteQuote = async id => {
  if (!confirm('确定删除这条报价记录？删除前会自动备份数据库。')) return;
  try { await api('/api/database/quotes/' + id, { method: 'DELETE' }); loadDatabase(); toast('记录已删除'); }
  catch (e) { toast(e.message, true); }
};
$('#bulkDeleteBtn').onclick = async () => {
  const ids = selectedQuoteIds();
  if (!ids.length) { toast('请先勾选要删除的记录', true); return; }
  if (!confirm(`确定永久删除所选的 ${ids.length} 条报价记录？删除前会自动备份。`)) return;
  try {
    const result = await api('/api/database/quotes/bulk-delete', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids }),
    });
    await loadDatabase();
    toast(`已删除 ${result.deleted} 条记录`);
  } catch (error) { toast('批量删除失败：' + error.message, true); }
};

$('#exportScope').onchange = () => $('#exportBatch').classList.toggle('hidden', $('#exportScope').value !== 'batch');
$('#exportBtn').onclick = () => {
  const scope = $('#exportScope').value;
  let url = '/api/database/export?scope=' + scope;
  if (scope === 'filtered') url += '&q=' + encodeURIComponent($('#dbSearch').value) + '&source=' + encodeURIComponent($('#sourceFilter').value);
  if (scope === 'batch') {
    if (!$('#exportBatch').value) { toast('请先选择导出批次', true); return; }
    url += '&batch_id=' + $('#exportBatch').value;
  }
  if (scope === 'selected') {
    const ids = $$('[data-row-id]:checked').map(x => x.dataset.rowId);
    if (!ids.length) { toast('请先勾选要导出的数据', true); return; }
    url += '&ids=' + ids.join(',');
  }
  const a = document.createElement('a');
  a.href = url; a.download = '报价数据库导出.xlsx';
  document.body.appendChild(a); a.click(); a.remove();
  toast('已发起导出，请在保存对话框中选择保存位置');
};

async function loadSources() {
  try {
    const d = await api('/api/batches/all-sources');
    $('#sourceList').innerHTML = d.map(b => `<div class="source-row"><div><b>#${b.id} ${esc(b.filename)}</b><div class="muted">${b.upload_visible ? '上传记录可见' : '上传记录已隐藏'}｜上传人：${esc(b.uploaded_by || '未知')}｜上传时间：${esc(b.uploaded_at || '')}｜报价 ${b.actual_count} 条 ${b.data_purged_at ? '｜数据已清空' : ''}</div></div><div>${b.upload_visible ? '' : `<button class="small secondary" onclick="restoreBatch(${b.id})">恢复上传记录</button>`}<button class="small danger" onclick="purgeBatch(${b.id},${b.actual_count})">永久删除该批次报价</button></div></div>`).join('') || '<p class="muted">暂无 Excel 来源</p>';
    $('#exportBatch').innerHTML = d.map(b => `<option value="${b.id}">#${b.id} ${esc(b.filename)}（${b.actual_count}条）</option>`).join('');
  } catch (e) { toast(e.message, true); }
}
window.restoreBatch = async id => { try { await api(`/api/batches/${id}/restore`, { method: 'POST' }); loadSources(); toast('已恢复上传记录'); } catch (e) { toast(e.message, true); } };
window.purgeBatch = async (id, count) => {
  if (!confirm(`即将永久删除该批次的 ${count} 条报价数据。系统会先自动备份，来源记录保留。确认继续？`)) return;
  try { const d = await api(`/api/batches/${id}/data`, { method: 'DELETE' }); loadSources(); loadDatabase(); toast(`已删除 ${d.deleted_quotes} 条报价`); }
  catch (e) { toast('删除失败：' + e.message, true); }
};
$('#sourcesBtn').onclick = async () => { await loadSources(); $('#sourcesModal').classList.remove('hidden'); };
$('#closeSourcesBtn').onclick = () => $('#sourcesModal').classList.add('hidden');
$('#sourcesModal').onclick = event => { if (event.target.id === 'sourcesModal') $('#sourcesModal').classList.add('hidden'); };

async function loadBackups() {
  try {
    const d = await api('/api/database/backups');
    $('#backupList').innerHTML = d.map(b => `<div class="source-row"><div><b>${esc(b.name)}</b><div class="muted">${esc(b.modified_at)}｜${(b.size / 1024 / 1024).toFixed(2)} MB</div></div><div><button class="small danger" onclick="restoreBackup('${encodeURIComponent(b.name).replace(/'/g, '%27')}')">恢复此备份</button><button class="small danger" onclick="deleteBackup('${encodeURIComponent(b.name).replace(/'/g, '%27')}')">删除</button></div></div>`).join('') || '<p class="muted">暂无备份文件</p>';
  } catch (e) { toast(e.message, true); }
}
$('#backupBtn').onclick = async () => {
  try { await api('/api/database/backup', { method: 'POST' }); loadBackups(); toast('数据库备份成功'); }
  catch (e) { toast('备份失败：' + e.message, true); }
};
window.restoreBackup = async encoded => {
  const name = decodeURIComponent(encoded);
  if (!confirm(`确认恢复备份「${name}」？当前数据库会先自动备份，然后被该备份内容替换。`)) return;
  try {
    await api('/api/database/restore/' + encodeURIComponent(name), { method: 'POST' });
    await loadDatabase(); await loadSources();
    toast('数据库恢复成功');
  } catch (e) { toast('恢复失败：' + e.message, true); }
};
window.deleteBackup = async encoded => {
  const name = decodeURIComponent(encoded);
  if (!confirm(`确定删除备份「${name}」？只删除备份文件，不影响当前数据库。`)) return;
  try { await api('/api/database/backups/' + encodeURIComponent(name), { method: 'DELETE' }); loadBackups(); toast('备份已删除'); }
  catch (e) { toast('删除失败：' + e.message, true); }
};
$('#backupsBtn').onclick = async () => { await loadBackups(); $('#backupsModal').classList.remove('hidden'); };
$('#closeBackupsBtn').onclick = () => $('#backupsModal').classList.add('hidden');
$('#backupsModal').onclick = event => { if (event.target.id === 'backupsModal') $('#backupsModal').classList.add('hidden'); };

/* ---------------- 数据分析 ---------------- */
let anCurrentPage = 1;
let anTotalPages = 1;
function analyticsParams(page) {
  const params = new URLSearchParams();
  params.set('query_text', $('#anQueryText').value.trim());
  params.set('query_type', $('#anType').value);
  params.set('has_result', $('#anHasResult').value);
  params.set('queried_by', $('#anQueriedBy').value.trim());
  params.set('start', $('#anStart').value);
  params.set('end', $('#anEnd').value);
  params.set('sort', $('#anSort').value);
  params.set('page', String(page));
  params.set('page_size', '20');
  return params;
}
function formatRate(value) {
  const number = Number(value) || 0;
  return `${number.toFixed(2).replace(/\.00$/, '').replace(/(\.\d)0$/, '$1')}%`;
}
async function loadAnalytics(page = 1) {
  try {
    const d = await api('/api/admin/analytics?' + analyticsParams(page).toString());
    anCurrentPage = d.page;
    anTotalPages = d.pages;
    $('#statTotal').textContent = d.summary.total_queries;
    $('#statUsers').textContent = d.summary.total_users;
    $('#statNoResult').textContent = d.summary.no_result_count;
    $('#statRate').textContent = formatRate(d.summary.no_result_rate);
    $('#anRows').innerHTML = d.items.map(row => `<tr>
      <td class="analytics-text">${esc(row.query_text)}</td>
      <td>${esc(row.query_type_label)}</td>
      <td>${row.query_count}</td>
      <td>${row.has_result_count}</td>
      <td>${row.no_result_count}</td>
      <td>${esc(row.last_queried_at || '')}</td>
      <td>${row.user_count}</td>
    </tr>`).join('') || '<tr><td colspan="7" class="muted">当前筛选条件下暂无查询日志</td></tr>';
    $('#anInfo').textContent = `第 ${d.page} / ${d.pages} 页；共 ${d.total} 组汇总，当前显示 ${d.items.length} 组。`;
    renderAnalyticsPagination(d.page, d.pages);
  } catch (e) { toast(e.message, true); }
}
function renderAnalyticsPagination(page, pages) {
  const prev = page <= 1, next = page >= pages;
  $('#anPagination').innerHTML = `<button type="button" class="secondary" data-an-page="first" ${prev ? 'disabled' : ''} title="第一页" aria-label="第一页">«</button>
    <button type="button" class="secondary" data-an-page="prev" ${prev ? 'disabled' : ''} title="上一页" aria-label="上一页">‹</button>
    <span class="page-indicator">${page} / ${pages}</span>
    <button type="button" class="secondary" data-an-page="next" ${next ? 'disabled' : ''} title="下一页" aria-label="下一页">›</button>
    <button type="button" class="secondary" data-an-page="last" ${next ? 'disabled' : ''} title="最后一页" aria-label="最后一页">»</button>
    <span class="page-jump">跳至 <input type="number" id="anPageInput" min="1" max="${pages}" value="${page}"> 页 <button type="button" class="secondary" id="anJumpBtn">跳转</button></span>`;
}
$('#anPagination').addEventListener('click', event => {
  const btn = event.target.closest('[data-an-page]');
  if (btn && !btn.disabled) {
    const action = btn.dataset.anPage;
    const target = action === 'first' ? 1 : action === 'last' ? anTotalPages : action === 'prev' ? anCurrentPage - 1 : anCurrentPage + 1;
    loadAnalytics(target);
    return;
  }
  if (event.target.id === 'anJumpBtn') {
    const raw = Number($('#anPageInput').value);
    if (!Number.isInteger(raw) || raw < 1 || raw > anTotalPages) { toast('请输入有效页码', true); return; }
    loadAnalytics(raw);
  }
});
$('#anPagination').addEventListener('keydown', event => {
  if (event.target.id === 'anPageInput' && event.key === 'Enter') {
    event.preventDefault();
    $('#anJumpBtn').click();
  }
});
$('#anApplyBtn').onclick = () => loadAnalytics(1);
$('#anRefreshBtn').onclick = () => loadAnalytics(anCurrentPage);
$('#anSort').onchange = () => loadAnalytics(1);
$('#anResetBtn').onclick = () => {
  $('#anQueryText').value = '';
  $('#anType').value = '';
  $('#anHasResult').value = '';
  $('#anQueriedBy').value = '';
  $('#anStart').value = '';
  $('#anEnd').value = '';
  $('#anSort').value = 'count_desc';
  loadAnalytics(1);
};
$$('#analytics input').forEach(input => input.addEventListener('keydown', event => {
  if (event.key === 'Enter') { event.preventDefault(); loadAnalytics(1); }
}));
$('#anExportBtn').onclick = async () => {
  const params = analyticsParams(anCurrentPage);
  params.delete('page');
  params.delete('page_size');
  try {
    const response = await fetch('/api/admin/analytics/export?' + params.toString());
    if (!response.ok) {
      let d = {};
      try { d = await response.json(); } catch {}
      throw Error(d.detail || '导出失败');
    }
    const blob = await response.blob();
    const link = document.createElement('a');
    const url = URL.createObjectURL(blob);
    link.href = url;
    link.download = '查询分析导出.xlsx';
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast('已发起导出，请在保存对话框中选择位置');
  } catch (e) { toast(e.message, true); }
};

/* ---------------- 界面设置 ---------------- */
let uiSettings = null;
let uiDraft = null;
const TITLE_FONTS = {
  system: '-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif',
  hei: '"PingFang SC","Microsoft YaHei",sans-serif',
  song: '"Songti SC","SimSun",serif',
  kai: '"Kaiti SC","KaiTi",serif',
};
const DEFAULT_TITLE = { color: '#ffffff', size: 23, font: 'system' };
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
    node.muted = true; node.autoplay = true; node.loop = true; node.playsInline = true; node.preload = 'metadata';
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
  const title = settings.title || DEFAULT_TITLE;
  const root = document.documentElement;
  root.style.setProperty('--title-color', title.color || DEFAULT_TITLE.color);
  root.style.setProperty('--title-size', `${Number(title.size) || DEFAULT_TITLE.size}px`);
  root.style.setProperty('--title-font', title.font_css || TITLE_FONTS[title.font] || TITLE_FONTS.system);
  root.style.setProperty('--page-bg-color', p.color);
  document.body.style.background = 'transparent';
  const icon = document.getElementById('appIcon');
  if (icon) icon.href = settings.icon_url || 'data:,';
  const preview = $('#iconPreview');
  if (preview) {
    if (settings.icon_url) { preview.src = settings.icon_url; preview.classList.remove('hidden'); }
    else { preview.removeAttribute('src'); preview.classList.add('hidden'); }
  }
  const iconStatus = $('#iconStatus');
  if (iconStatus) iconStatus.textContent = settings.icon_url ? '当前图标已启用' : '未设置图标';
  const deleteIconBtn = $('#deleteIconBtn');
  if (deleteIconBtn) deleteIconBtn.disabled = !settings.icon_url;
}
function renderSettings() {
  if (!uiDraft) return;
  const title = uiDraft.title || DEFAULT_TITLE;
  const titleColor = $('[data-title-color]');
  const titleSize = $('[data-title-size]');
  const titleSizeLabel = $('[data-title-size-label]');
  const titleFont = $('[data-title-font]');
  if (titleColor) titleColor.value = title.color;
  if (titleSize) titleSize.value = String(title.size);
  if (titleSizeLabel) titleSizeLabel.textContent = `${title.size}px`;
  if (titleFont) titleFont.value = title.font;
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
async function loadSettingsTab() {
  try {
    uiSettings = await api('/api/settings');
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
  } catch (e) { toast('界面设置加载失败：' + e.message, true); }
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
  } catch (e) { toast('删除失败：' + e.message, true); }
}
$$('[data-setting-color]').forEach(input => input.addEventListener('input', () => {
  uiDraft[input.dataset.settingColor].color = input.value;
  applyUiSettings(uiDraft);
}));
$('[data-title-color]').addEventListener('input', input => {
  uiDraft.title.color = input.target.value;
  applyUiSettings(uiDraft);
});
$('[data-title-size]').addEventListener('input', input => {
  uiDraft.title.size = Number(input.target.value) || DEFAULT_TITLE.size;
  $('[data-title-size-label]').textContent = `${uiDraft.title.size}px`;
  applyUiSettings(uiDraft);
});
$('[data-title-font]').addEventListener('change', input => {
  uiDraft.title.font = input.target.value;
  applyUiSettings(uiDraft);
});
$$('[data-setting-opacity]').forEach(input => input.addEventListener('input', () => {
  const area = input.dataset.settingOpacity;
  uiDraft[area].opacity = Number(input.value) || 0;
  $(`[data-opacity-label="${area}"]`).textContent = `${uiDraft[area].opacity}%`;
  applyUiSettings(uiDraft);
}));
$$('[data-upload-area]').forEach(input => input.addEventListener('change', () => uploadUiMedia(input.dataset.uploadArea, input)));
$('#settings').addEventListener('click', event => {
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
    const payload = { title: { ...uiDraft.title } };
    ['header', 'page'].forEach(area => {
      payload[area] = { color: uiDraft[area].color, opacity: uiDraft[area].opacity, active: uiDraft[area].active };
    });
    uiSettings = await api('/api/settings', {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    uiDraft = cloneSettings(uiSettings);
    renderSettings();
    applyUiSettings(uiDraft);
    toast('界面设置已保存');
  } catch (e) { toast('保存失败：' + e.message, true); }
};
$('#resetSettingsBtn').onclick = () => {
  uiDraft.title = { ...DEFAULT_TITLE };
  ['header', 'page'].forEach(area => {
    uiDraft[area].color = area === 'header' ? '#172b45' : '#f3f6fa';
    uiDraft[area].opacity = 100;
    uiDraft[area].active = uiDraft[area].media[0] ? uiDraft[area].media[0].id : null;
  });
  renderSettings();
  applyUiSettings(uiDraft);
  $('#settingsMsg').textContent = '已恢复默认，点击“保存设置”生效';
};

async function uploadIcon(input) {
  const file = input.files && input.files[0];
  if (!file) return;
  if (file.size > 512 * 1024) { toast('图标最大 512KB', true); input.value = ''; return; }
  const fd = new FormData();
  fd.append('file', file);
  try {
    uiSettings = await api('/api/settings/icon', { method: 'POST', body: fd });
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
    toast('图标已更新');
  } catch (e) {
    toast('图标上传失败：' + e.message, true);
  } finally {
    input.value = '';
  }
}
$('#iconFile').addEventListener('change', event => uploadIcon(event.target));
$('#deleteIconBtn').onclick = async () => {
  if (!confirm('确定删除当前软件图标？')) return;
  try {
    uiSettings = await api('/api/settings/icon', { method: 'DELETE' });
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
    toast('图标已删除');
  } catch (e) { toast('删除图标失败：' + e.message, true); }
};

/* ---------------- 初始加载 ---------------- */
(async function init() {
  try {
    uiSettings = await api('/api/settings');
    uiDraft = cloneSettings(uiSettings);
    applyUiSettings(uiDraft);
  } catch (e) { /* 主题失败不影响后台功能 */ }
  loadAccounts();
})();

const backToTopBtn = $('#backToTopBtn');
if (backToTopBtn) {
  const updateBackToTop = () => backToTopBtn.classList.toggle('hidden', window.scrollY < 320);
  window.addEventListener('scroll', updateBackToTop, { passive: true });
  backToTopBtn.onclick = () => window.scrollTo({ top: 0, behavior: 'smooth' });
  updateBackToTop();
}
