const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function api(url, opts = {}) {
  const r = await fetch(url, opts);
  if (r.status === 401) { location.href = '/admin'; throw new Error('login'); }
  return r.json();
}
const postJSON = (url, body) => api(url, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});

// ---- 탭 ----
document.querySelectorAll('.a-nav [data-tab]').forEach(b => b.onclick = () => {
  document.querySelectorAll('.a-nav [data-tab]').forEach(x => x.classList.toggle('on', x === b));
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('hidden', t.id !== 'tab-' + b.dataset.tab));
  ({today: loadAttendance, students: loadStudents, settings: loadSettings})[b.dataset.tab]();
});

// ---- 출결 기록 ----
const today = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
$('#att-date').value = today();
$('#att-date').onchange = loadAttendance;
$('#att-reload').onclick = loadAttendance;

async function loadAttendance() {
  const d = await api('/api/admin/attendance?date=' + $('#att-date').value);
  const ins = new Set(d.rows.filter(r => r.kind === '입실').map(r => r.student_id));
  const latest = {};  // 학생별 마지막 기록 (rows는 최근 것부터)
  for (const r of d.rows) if (!(r.student_id in latest)) latest[r.student_id] = r;
  const outNow = Object.values(latest).filter(r => r.kind === '외출');
  const fails = d.rows.filter(r => r.sms_status === '실패').length;
  $('#att-summary').textContent = `입실 ${ins.size}명` +
    (outNow.length ? ` · 지금 외출 중 ${outNow.length}명 (${outNow.map(r => r.name).join(', ')})` : '') +
    ` · 기록 ${d.rows.length}건` + (fails ? ` · 문자 실패 ${fails}건` : '');
  const TAG = {'입실': 'in', '퇴실': 'out', '외출': 'outing', '외출복귀': 'in'};
  $('#att-body').innerHTML = d.rows.map(r => `
    <tr>
      <td>${esc(r.at.slice(11, 16))}</td>
      <td><span class="tag ${TAG[r.kind] || ''}">${esc(r.kind)}</span></td>
      <td>${esc(r.name)}</td><td>${esc(r.school)}</td><td>${esc(r.reason)}</td><td>${esc(r.parent_phone)}</td>
      <td><span class="tag ${r.sms_status === '성공' ? 'ok' : r.sms_status === '실패' ? 'fail' : ''}" title="${esc(r.sms_detail)}">${esc(r.sms_status)}</span>
          <small class="muted">${esc(r.sms_detail)}</small></td>
    </tr>`).join('') || '<tr><td colspan="7" class="empty">기록이 없어요</td></tr>';
}

// ---- 학생 명단 ----
let students = [];
async function loadStudents() {
  const d = await api('/api/admin/students' + ($('#stu-all').checked ? '?all=1' : ''));
  students = d.students;
  drawStudents();
}
function drawStudents() {
  const q = $('#stu-search').value.trim();
  const list = students.filter(s => !q || [s.name, s.school, s.student_phone, s.parent_phone, s.code].join(' ').includes(q));
  $('#stu-count').textContent = `${list.length}명`;
  $('#stu-body').innerHTML = list.map(s => `
    <tr class="${s.active ? '' : 'inactive'}">
      <td>${esc(s.name)}</td><td>${esc(s.school)}</td>
      <td>${esc(s.student_phone)}</td><td>${esc(s.parent_phone) || '<span class="warn">없음</span>'}</td>
      <td>${esc(s.code)} ${s.dup_code ? '<span class="tag warn" title="같은 고유번호 학생이 있어 입력 뒤 이름을 고르게 돼요">겹침</span>' : ''}</td>
      <td class="actions">
        <button data-edit="${s.id}">수정</button>
        <button data-active="${s.id}" data-to="${s.active ? 0 : 1}">${s.active ? '빼기' : '되살리기'}</button>
      </td>
    </tr>`).join('') || '<tr><td colspan="6" class="empty">등록된 학생이 없어요. 엑셀로 올려 주세요.</td></tr>';
}
$('#stu-search').oninput = drawStudents;
$('#stu-all').onchange = loadStudents;
$('#stu-body').onclick = async e => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.edit) openStudent(students.find(s => s.id == b.dataset.edit));
  if (b.dataset.active) {
    const s = students.find(x => x.id == b.dataset.active);
    if (b.dataset.to === '0' && !confirm(`${s.name} 학생을 명단에서 뺄까요? (기록은 남아요)`)) return;
    await postJSON(`/api/admin/students/${b.dataset.active}/active`, {active: b.dataset.to === '1'});
    loadStudents();
  }
};
$('#stu-add').onclick = () => openStudent(null);

function openStudent(s) {
  const f = $('#stu-form');
  f.reset();
  $('#stu-dialog-title').textContent = s ? '학생 수정' : '학생 추가';
  for (const k of ['id', 'name', 'school', 'student_phone', 'parent_phone', 'code']) f.elements[k].value = s ? (s[k] ?? '') : '';
  $('#stu-dialog').showModal();
}
$('#stu-dialog').addEventListener('close', async () => {
  if ($('#stu-dialog').returnValue !== 'save') return;
  const f = $('#stu-form');
  const body = Object.fromEntries(new FormData(f));
  const d = await postJSON('/api/admin/students', body);
  if (!d.ok) { alert(d.message); return; }
  loadStudents();
});

$('#import-form').onsubmit = async e => {
  e.preventDefault();
  const fd = new FormData(e.target);
  if (!fd.get('file')?.name) return alert('엑셀 파일을 골라 주세요.');
  if (fd.get('replace') && !confirm('엑셀에 없는 학생은 명단에서 빠져요. 계속할까요?')) return;
  const d = await api('/api/admin/import', {method: 'POST', body: fd});
  const box = $('#import-result');
  if (!d.ok) { box.innerHTML = `<p class="error">${esc(d.message)}</p>`; return; }
  box.innerHTML = `<p class="good">새로 ${d.added}명 · 고침 ${d.updated}명${d.removed ? ` · 뺌 ${d.removed}명` : ''}</p>` +
    (d.warnings.length ? `<ul class="warn">${d.warnings.map(w => `<li>${esc(w)}</li>`).join('')}</ul>` : '');
  e.target.reset();
  loadStudents();
};

// ---- 설정 ----
const CHECKS = ['confirm_enabled', 'aligo_testmode'];
// '다시 누르면' 고르기 ↔ 저장값 두 개 (외출 켜짐, 퇴실 켜짐)
const MODES = {both: ['1', '1'], out: ['0', '1'], outing: ['1', '0'], none: ['0', '0']};
function setMode(outing, checkout) {
  const m = Object.keys(MODES).find(k => MODES[k][0] === outing && MODES[k][1] === checkout) || 'both';
  document.querySelectorAll('[name=inside_mode]').forEach(r => r.checked = r.value === m);
  showReasons();
}
function getMode() { return document.querySelector('[name=inside_mode]:checked')?.value || 'both'; }
function showReasons() { $('#reasons-box').classList.toggle('hidden', !['both', 'outing'].includes(getMode())); }
document.querySelectorAll('[name=inside_mode]').forEach(r => r.onchange = showReasons);
let savedProvider = 'test';
async function loadSettings() {
  const d = await api('/api/admin/settings');
  const f = $('#set-form');
  for (const [k, v] of Object.entries(d.settings)) {
    const el = f.elements[k]; if (!el) continue;
    if (k === 'sms_provider') f.querySelectorAll('[name=sms_provider]').forEach(r => r.checked = r.value === v);
    else if (el.type === 'checkbox') el.checked = v === '1';
    else if (k !== 'admin_pin') el.value = v;
  }
  savedProvider = d.settings.sms_provider;
  setMode(d.settings.outing_enabled, d.settings.checkout_enabled);
  showProvider();
  loadPhone();
}
function provider() { return $('#set-form').querySelector('[name=sms_provider]:checked')?.value || 'test'; }
function showProvider() {
  const p = provider();
  document.querySelectorAll('.prov').forEach(l => l.classList.toggle('on', l.querySelector('input').checked));
  document.querySelectorAll('.prov-fields').forEach(x => x.classList.toggle('hidden', x.dataset.for !== p));
}
$('#set-form').querySelectorAll('[name=sms_provider]').forEach(r => r.onchange = showProvider);
$('#set-form').onsubmit = async e => {
  e.preventDefault();
  const f = e.target;
  const body = Object.fromEntries(new FormData(f));
  for (const k of CHECKS) body[k] = f.elements[k].checked ? '1' : '0';
  [body.outing_enabled, body.checkout_enabled] = MODES[getMode()];
  delete body.inside_mode;
  const d = await postJSON('/api/admin/settings', body);
  if (d.ok) savedProvider = body.sms_provider;
  $('#set-msg').textContent = d.ok ? '저장했어요 ✓' : d.message;
  f.elements.admin_pin.value = '';
  setTimeout(() => $('#set-msg').textContent = '', 2500);
};
$('#test-send').onclick = async () => {
  if (provider() !== savedProvider) return $('#test-msg').textContent = '발송 방식을 바꿨으면 먼저 [저장]을 눌러 주세요.';
  $('#test-msg').textContent = '보내는 중…';
  const d = await postJSON('/api/admin/test-sms', {to: $('#test-to').value});
  $('#test-msg').textContent = (d.ok ? '✓ ' : '✗ ') + d.message + (d.text ? ` — "${d.text}"` : '');
};

// ---- 업무폰 연결 상태 ----
let lastQrKey = '';
async function loadPhone() {
  const d = await api('/api/admin/phone');
  $('#phone-url').textContent = d.url;
  $('#phone-token').textContent = d.token;
  if (lastQrKey !== d.url + d.token) {  // 주소·코드가 바뀔 때만 QR 다시 받기
    lastQrKey = d.url + d.token;
    $('#phone-qr').src = '/api/admin/phone/qr.svg?k=' + encodeURIComponent(lastQrKey);
  }
  const st = $('#phone-state');
  const fresh = d.seconds_ago !== null && d.seconds_ago < 30;
  st.className = 'phone-state ' + (fresh ? 'ok' : 'off');
  st.textContent = fresh ? `● 업무폰 연결됨 ${d.info ? '(' + d.info + ')' : ''}`
    : d.last_seen ? `○ 업무폰 연결 끊김 — 마지막 ${d.last_seen.slice(5, 16)}` : '○ 아직 업무폰이 연결된 적 없어요';
  if (d.pending) st.textContent += ` · 보낼 문자 ${d.pending}건 대기`;
  const ks = $('#kiosk-state');
  ks.className = 'phone-state ' + (d.kiosks.length ? 'ok' : 'off');
  ks.textContent = d.kiosks.length ? `● 입퇴실 화면 ${d.kiosks.length}대 연결됨 (${d.kiosks.join(', ')})` : '○ 입퇴실 화면을 띄운 폰·태블릿이 없어요';
}
async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (e) {}
  const ta = document.createElement('textarea');  // 창(pywebview)에서 clipboard API가 막힐 때
  ta.value = text; document.body.appendChild(ta); ta.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch (e) {}
  ta.remove(); return ok;
}
document.querySelectorAll('[data-copy]').forEach(b => b.onclick = async () => {
  const ok = await copyText($('#' + b.dataset.copy).textContent);
  b.textContent = ok ? '복사됨 ✓' : '복사 실패';
  setTimeout(() => b.textContent = '복사', 1500);
});
$('#phone-new-token').onclick = async () => {
  if (!confirm('연결 코드를 바꾸면 연결해 둔 폰·태블릿 모두 QR을 다시 찍어야 해요. 바꿀까요?')) return;
  await postJSON('/api/admin/phone/new-token', {});
  loadPhone();
};
setInterval(() => { if (!$('#tab-settings').classList.contains('hidden')) loadPhone(); }, 5000);

// ---- 프로그램 새 판 (exe) ----
async function loadUpdate() {
  const d = await api('/api/admin/update');
  const box = $('#update-ready');
  if (!d.ready) { box.classList.add('hidden'); return; }
  box.classList.remove('hidden');
  box.innerHTML = `새 판 ${esc(d.ready)} 받아 둠 <button type="button" class="small" id="restart-now">지금 다시 켜기</button>`;
  box.title = d.notes || '';
  $('#restart-now').onclick = async () => {
    if (!confirm('프로그램을 껐다가 새 판으로 다시 켤까요? (몇 초 걸려요)')) return;
    await postJSON('/api/admin/restart', {});
    document.body.innerHTML = '<p style="padding:40px;font-size:18px">새 판으로 다시 켜는 중… 잠시 뒤 창이 다시 떠요.</p>';
  };
}
loadUpdate();
setInterval(loadUpdate, 10 * 60 * 1000);

loadAttendance();
setInterval(() => { if (!$('#tab-today').classList.contains('hidden')) loadAttendance(); }, 15000);
