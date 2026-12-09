// SPDX-FileCopyrightText: 2026 HouHackathon-CHP
// SPDX-License-Identifier: Apache-2.0
import { manager, api, claims, sessionUser, portalHome, callbackPath } from './auth.js';
import './style.css';

const root = document.querySelector('#app');
const base = '/api/apps';
const names = { budget_review: 'Kiểm tra ngân sách', approval: 'Chờ phê duyệt', purchasing: 'Đang mua hàng',
  acceptance: 'Chờ nghiệm thu', overdue: 'Mua hàng quá hạn', completed: 'Hoàn tất', rejected: 'Từ chối', cancelled: 'Đã hủy',
  budget_approve: 'Thông qua ngân sách', budget_reject: 'Từ chối ngân sách', approve: 'Phê duyệt', reject: 'Từ chối',
  purchase: 'Đã mua và bàn giao', accept: 'Nghiệm thu và đóng', close_overdue: 'Đóng hồ sơ quá hạn', cancel: 'Hủy đề nghị',
  create: 'Tạo đề nghị', update: 'Cập nhật thông tin', purchase_requester: 'Người đề nghị', purchase_finance: 'Tài chính',
  purchase_approver: 'Người phê duyệt', purchase_buyer: 'Mua hàng', admin: 'Quản trị gói' };
const title = value => names[value] || value;
const state = { user: null, bundle: null, form: null, installed: null, packageStatus: 'loading', cases: [], detail: null, busy: false, error: '', notice: '', audit: null };
let createKey = null;
let ready = false;

function node(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) element.addEventListener(key.slice(2), value);
    else if (key === 'class') element.className = value;
    else if (value !== undefined && value !== null) element[key] = value;
  }
  for (const child of children.flat(Infinity)) if (child !== null && child !== undefined && child !== false) {
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}
const button = (text, action, secondary = false, disabled = false) => node('button', {
  class: secondary ? 'button secondary' : 'button', disabled: state.busy || disabled, onclick: () => void run(action), type: 'button',
}, text);
const panel = (heading, ...children) => node('section', { class: 'panel' }, node('h2', {}, heading), ...children);
const post = body => ({ method: 'POST', ...(body ? { body: JSON.stringify(body) } : {}) });
const call = (path, options) => api(path, state.user, options);
const roles = () => claims(state.user).realm_access?.roles || [];
const admin = () => roles().includes('admin');

async function refresh() {
  state.packageStatus = 'loading';
  try {
    const installed = await call(`${base}/packages`);
    state.installed = installed.find(item => item.id === 'procurement') || null;
    state.packageStatus = state.installed ? (state.installed.enabled ? 'enabled' : 'disabled') : 'unavailable';
  } catch (error) {
    state.packageStatus = 'error'; state.installed = null; state.form = null;
    throw error;
  }
  const [cases, form] = await Promise.all([call(`${base}/cases?package=procurement&limit=200`),
    state.installed?.enabled ? call(`${base}/packages/procurement/models/request/form`) : null]);
  state.cases = cases; state.form = form;
}
function packageLabel() {
  return { loading: 'Đang kiểm tra…', error: 'Không đọc được trạng thái', disabled: 'Đã vô hiệu hóa',
    unavailable: admin() ? 'Chưa cài cho đơn vị này' : 'Chưa được cấp quyền hoặc chưa cài',
    enabled: `Đang bật · ${state.installed?.version}` }[state.packageStatus];
}
async function open(id) { state.detail = await call(`${base}/cases/${encodeURIComponent(id)}`); }
async function run(work) {
  if (state.busy) return;
  state.busy = true; state.error = ''; state.notice = ''; render();
  try { await work(); } catch (error) { state.error = error.message || String(error); }
  finally { state.busy = false; render(); }
}
async function install() {
  await call(`${base}/packages/validate`, post(state.bundle));
  await call(`${base}/packages`, post(state.bundle));
  await refresh(); state.notice = 'Gói đã được kích hoạt. Core giữ nguyên mã và container đang chạy.';
}
function fields(form, values = {}) {
  return Object.entries(form.fields).map(([key, field]) => {
    const required = field.required !== false;
    const multiline = field.type === 'string' && field.max_length > 500;
    const control = field.choices ? node('select', { name: key, required, disabled: state.busy },
      node('option', { value: '' }, 'Chọn một giá trị'), field.choices.map(value => node('option', { value }, value)))
      : node(multiline ? 'textarea' : 'input', {
        name: key, ...(!multiline ? { type: field.type === 'boolean' ? 'checkbox' : field.type === 'string' ? 'text' : 'number' } : {}),
        required, maxLength: field.max_length, disabled: state.busy,
        ...(field.type === 'number' ? { step: 'any' } : {}),
      });
    if (field.type === 'boolean') control.checked = values[key] === true;
    else control.value = values[key] ?? '';
    return node('label', {}, `${field.label}${required ? ' *' : ''}`, control);
  });
}
function values(form, element) {
  const data = new FormData(element), payload = {};
  for (const [key, field] of Object.entries(form.fields)) {
    const value = data.get(key);
    if (field.type === 'boolean') payload[key] = value === 'on';
    else if (value !== null && value !== '') payload[key] = field.type === 'string' ? String(value) : Number(value);
  }
  return payload;
}
function createForm() {
  const form = state.form;
  return node('form', { onsubmit: event => {
    event.preventDefault(); const payload = values(form, event.currentTarget);
    createKey ||= crypto.randomUUID();
    void run(async () => {
      const item = await call(`${base}/packages/procurement/models/request/cases`, {
        ...post({ payload }), headers: { 'Idempotency-Key': createKey },
      });
      createKey = null; await refresh(); await open(item.id); state.notice = 'Đề nghị đã chuyển sang bước kiểm tra ngân sách.';
    });
  } }, ...fields(form), node('button', { class: 'button', disabled: state.busy, type: 'submit' }, 'Gửi đề nghị mua sắm'));
}
function detailPanel() {
  const item = state.detail;
  if (!item) return panel('Chi tiết đề nghị', node('p', { class: 'muted' }, 'Chọn một đề nghị để xem hồ sơ, lịch sử và bước xử lý được cấp quyền.'));
  const content = [node('div', { class: 'section-heading' }, node('span', { class: 'badge' }, title(item.state)),
    button('Làm mới hồ sơ', async () => { await open(item.id); await refresh(); }, true)),
  node('p', { class: 'meta' }, `${item.id} · phiên bản gói ${item.version}`),
  node('dl', {}, Object.entries(item.payload).map(([key, value]) => node('div', {}, node('dt', {}, item.form.fields[key]?.label || key), node('dd', {}, String(value))))),
  node('h3', {}, 'Bước xử lý hiện tại'),
  (item.bpmn?.tasks || []).map(task => node('div', { class: 'task' }, node('strong', {}, task.name),
    node('div', { class: 'actions' }, (task.allowed_actions || []).map(action => button(title(action), async () => {
      await call(`${base}/cases/${item.id}/actions/${action}?task_id=${encodeURIComponent(task.id)}`, post());
      await open(item.id); await refresh(); state.notice = 'Đã ghi nhận thao tác vào quy trình và audit của Core.';
    }))), !(task.allowed_actions || []).length && node('p', { class: 'muted' }, 'Bước này dành cho vai trò khác hoặc không cho người tạo tự duyệt.'))),
  item.bpmn?.completed && node('p', { class: 'notice' }, 'Quy trình đã kết thúc.'),
  node('details', {}, node('summary', {}, 'Lịch sử xử lý'), node('ol', { class: 'history' }, (item.history || []).map(event => node('li', {},
    node('strong', {}, title(event.action)), node('span', {}, `${event.actor} · ${new Date(event.created_at).toLocaleString('vi-VN')}`))))),
  node('details', {}, node('summary', {}, 'Lịch sử BPMN từ engine'), node('pre', {}, JSON.stringify(item.engine_history || [], null, 2)))];
  if (item.permissions?.edit) content.push(node('details', {}, node('summary', {}, 'Cập nhật nhà cung cấp và kết quả giao nhận'),
    node('form', { onsubmit: event => {
      event.preventDefault(); const payload = values(item.form, event.currentTarget);
      void run(async () => { await call(`${base}/cases/${item.id}`, { method: 'PATCH', body: JSON.stringify({ payload }) }); await open(item.id); await refresh(); });
    } }, ...fields(item.form, item.payload), node('button', { class: 'button', disabled: state.busy, type: 'submit' }, 'Lưu thông tin'))));
  return panel(item.payload.item || 'Chi tiết đề nghị', content);
}
function adminPanel() {
  return panel('Vòng đời gói', node('p', { class: 'muted' }, 'Cài hoặc vô hiệu hóa gói qua API Core; giữ lại hồ sơ và lịch sử đã phát sinh.'),
    node('div', { class: 'actions' }, button(state.installed?.enabled ? 'Cài lại / kiểm tra gói' : 'Cài và kích hoạt gói', install),
      button('Vô hiệu hóa gói', async () => {
        await call(`${base}/packages/procurement/disable`, post()); await refresh();
        state.notice = 'Đã chặn tạo đề nghị mới. Hồ sơ đang xử lý vẫn được tiếp tục và truy lịch sử.';
      }, true, !state.installed?.enabled),
      button('Kiểm chứng & xuất lịch sử', async () => {
        const snapshot = await call('/api/analytics/exports', post());
        state.audit = await call(`/api/analytics/exports/${snapshot.id}/verify`);
        state.notice = 'Bản chụp lịch sử đã được kiểm tra chữ ký và chuỗi băm.';
      }, true)),
    state.audit && node('details', { open: true }, node('summary', {}, 'Kết quả kiểm chứng từ Core'), node('pre', {}, JSON.stringify(state.audit, null, 2))));
}
function render() {
  const authenticated = state.user && !state.user.expired;
  const ownRoles = roles().filter(role => role.startsWith('purchase_') || role === 'admin');
  const canCreate = authenticated && state.installed?.enabled && state.form && (admin() || state.installed.models.request.create_roles.some(role => roles().includes(role)));
  const header = node('header', {}, node('a', { class: 'brand', href: portalHome }, node('span', { class: 'mark' }, 'P'),
    node('span', {}, 'ProcureFlow', node('small', {}, 'MUA SẮM NỘI BỘ'))),
    node('div', { class: 'actions' }, authenticated && node('div', { class: 'identity' },
      node('strong', {}, state.user.profile.preferred_username || state.user.profile.name || 'Thành viên'),
      node('span', {}, ownRoles.map(title).join(' · ') || 'Chưa được cấp vai trò mua sắm')),
    authenticated ? button('Đăng xuất', () => manager.signoutRedirect(), true) : button('Đăng nhập', () => manager.signinRedirect())));
  const hero = node('section', { class: 'hero' }, node('div', {}, node('div', { class: 'eyebrow' }, 'NGHIỆP VỤ ĐỘC LẬP TRÊN DX-OS'),
    node('h1', {}, 'Một đề nghị.', node('br'), 'Rõ từng bước duyệt.'),
    node('p', {}, 'Từ nhu cầu của bộ phận đến ngân sách, mua hàng và nghiệm thu. Quy trình được cài bằng gói khai báo và thực thi trên Core.')),
    node('ol', { class: 'steps' }, ['Lập đề nghị', 'Kiểm tra ngân sách', 'Phê duyệt', 'Mua hàng', 'Nghiệm thu'].map((step, i) => node('li', {}, node('span', {}, `0${i + 1}`), step))));
  const content = !authenticated ? panel('Bắt đầu với đúng vai trò', node('p', {}, 'Đăng nhập tài khoản đề nghị, tài chính, phê duyệt hoặc mua hàng. Quản trị viên cài gói trước khi lập đề nghị đầu tiên.'),
    button('Đăng nhập bằng DX-OS', () => manager.signinRedirect())) : [
    node('div', { class: 'metrics' }, [['Đề nghị hiển thị', state.cases.length], ['Đang xử lý', state.cases.filter(c => !['completed', 'rejected', 'cancelled'].includes(c.state)).length],
      ['Gói nghiệp vụ', packageLabel()]].map(([label, value]) => node('div', {}, node('span', {}, label), node('strong', {}, value)))),
    state.packageStatus === 'unavailable' && node('p', { class: 'notice' }, admin()
      ? 'Đơn vị hiện tại chưa có gói mua sắm. Bạn có thể cài gói ở bên dưới.'
      : 'Gói mua sắm được cấp theo đơn vị và vai trò. Nhờ quản trị viên kiểm tra quyền của bạn và cài gói cho đơn vị nếu cần.'),
    admin() && adminPanel(),
    node('div', { class: 'workspace' }, node('div', { class: 'column' }, canCreate && panel('Đề nghị mới', createForm()),
      panel('Danh sách đề nghị', button('Làm mới danh sách', refresh, true),
        !state.cases.length && node('p', { class: 'muted' }, 'Chưa có đề nghị thuộc phạm vi truy cập.'),
        state.cases.map(item => node('button', { class: `case ${state.detail?.id === item.id ? 'selected' : ''}`, disabled: state.busy, onclick: () => void run(() => open(item.id)) },
          node('strong', {}, item.payload.item || item.id), node('span', {}, title(item.state)), node('small', {}, `${item.payload.department} · ${item.payload.budget_band}`))))), detailPanel())];
  const main = node('main', {}, hero,
    state.error && node('div', { class: 'error', role: 'alert' }, state.error),
    state.notice && node('div', { class: 'notice', role: 'status' }, state.notice), content,
    node('footer', {}, 'ProcureFlow 1.0 · Gói mua sắm độc lập · Core cung cấp định danh, dữ liệu, workflow và audit'));
  root.replaceChildren(header, main);
}

async function boot() {
  if (location.pathname === callbackPath && window.self !== window.top) {
    await manager.signinSilentCallback(); return;
  }
  render();
  try {
    if (location.pathname === callbackPath) { state.user = await manager.signinRedirectCallback(); history.replaceState({}, '', portalHome); }
    else state.user = await sessionUser(true);
    const response = await fetch(`${portalHome}procurement.bundle.json`);
    if (!response.ok) throw new Error('Chưa build gói nghiệp vụ. Chạy npm run dev từ repo.');
    state.bundle = await response.json();
    if (state.user && !state.user.expired) await refresh();
  } catch (error) { state.error = error.message || String(error); }
  ready = true;
  render();
}
manager.events.addUserLoaded(user => {
  const changed = state.user && (state.user.profile.sub !== user.profile.sub || claims(state.user).tenant_id !== claims(user).tenant_id);
  state.user = user;
  if (ready && changed) {
    state.cases = []; state.detail = null; state.form = null; state.installed = null; state.audit = null; createKey = null;
    void run(refresh);
  }
});
manager.events.addUserUnloaded(() => {
  state.user = null; state.cases = []; state.detail = null; state.form = null; state.installed = null; state.audit = null;
  if (ready) render();
});
async function resumeSession() {
  if (!ready || !state.user || document.hidden) return;
  try { state.user = await sessionUser(); if (!state.user) render(); }
  catch { /* A temporary network failure does not end the login session. */ }
}
window.addEventListener('focus', () => void resumeSession());
document.addEventListener('visibilitychange', () => void resumeSession());
void boot();
