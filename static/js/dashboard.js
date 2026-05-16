const socket = io();
socket.emit('lehrer_join');

const tbody = document.getElementById('studentRows');
const studentCount = document.getElementById('studentCount');
const tokenCount = document.getElementById('tokenCount');

function statusLabel(status) {
  const labels = {
    locked: 'gesperrt',
    pending: 'wartet',
    allowed: 'frei',
    denied: 'abgelehnt'
  };
  return labels[status] || status;
}

function rowHtml(s) {
  return `
    <tr data-student-id="${s.id}">
      <td>${escapeHtml(s.pseudonym)}</td>
      <td>${escapeHtml(s.klasse)}</td>
      <td>${s.required_done}/${window.REQUIRED_COUNT}</td>
      <td><span class="status-pill ${s.chat_status}">${statusLabel(s.chat_status)}</span></td>
      <td>${escapeHtml(s.last_active)}</td>
      <td><a class="small-btn" href="/schueler/${s.id}">Öffnen</a></td>
    </tr>`;
}

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function upsertStudent(s) {
  tbody.querySelector('.empty-row')?.remove();
  const existing = tbody.querySelector(`[data-student-id="${s.id}"]`);
  if (existing) {
    existing.outerHTML = rowHtml(s);
  } else {
    tbody.insertAdjacentHTML('afterbegin', rowHtml(s));
  }
  studentCount.textContent = tbody.querySelectorAll('tr[data-student-id]').length;
}

socket.on('initial_students', (data) => {
  tbody.innerHTML = '';
  data.students.forEach(upsertStudent);
  studentCount.textContent = data.students.length;
  tokenCount.textContent = `${data.token_today} / ${data.token_limit}`;
  if (!data.students.length) {
    tbody.innerHTML = '<tr class="empty-row"><td colspan="6">Noch keine Schüler angemeldet.</td></tr>';
  }
});

socket.on('neuer_schueler', upsertStudent);
socket.on('student_update', upsertStudent);
socket.on('token_update', (data) => {
  tokenCount.textContent = `${data.today} / ${data.limit}`;
});
socket.on('classroom_reset', () => {
  tbody.innerHTML = '<tr class="empty-row"><td colspan="6">Noch keine Schüler angemeldet.</td></tr>';
  studentCount.textContent = '0';
});

document.getElementById('resetBtn')?.addEventListener('click', async () => {
  const ok = window.confirm('Wirklich alle Unterrichtsdaten löschen?');
  if (!ok) return;
  await fetch('/api/lehrer/reset', {
    method: 'POST',
    headers: { 'X-Lehrer-Token': window.LEHRER_TOKEN }
  });
  window.location.reload();
});
