const socket = io();
socket.emit('lehrer_join');
socket.emit('watch_schueler', { schueler_id: window.STUDENT_ID });

const answerList = document.getElementById('answerList');
const chatLog = document.getElementById('chatLog');
const requestBox = document.getElementById('requestBox');
const detailProgress = document.getElementById('detailProgress');
const detailStatus = document.getElementById('detailStatus');

function escapeHtml(value) {
  return String(value ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#039;');
}

function renderAnswers(answers) {
  if (!answers.length) {
    answerList.innerHTML = '<p>Noch keine Antworten gespeichert.</p>';
    return;
  }
  answerList.innerHTML = answers.map((a) => `
    <article>
      <strong>${escapeHtml(a.label)}</strong>
      <p>${escapeHtml(a.value)}</p>
      <small>${escapeHtml(a.updated_at)}</small>
    </article>
  `).join('');
}

function renderChat(messages) {
  if (!messages.length) {
    chatLog.innerHTML = '<p>Noch keine Chatnachrichten.</p>';
    return;
  }
  chatLog.innerHTML = messages.map((m) => `
    <article class="${escapeHtml(m.role)}">
      <strong>${m.role === 'essam' ? 'Essam' : 'Schüler'}</strong>
      <p>${escapeHtml(m.message)}</p>
      <small>${escapeHtml(m.created_at)}</small>
    </article>
  `).join('');
  chatLog.scrollTop = chatLog.scrollHeight;
}

function renderRequest(requests) {
  if (!requests.length) {
    requestBox.innerHTML = '<p>Noch keine Freigabe angefragt.</p>';
    return;
  }
  const r = requests[0];
  requestBox.innerHTML = `
    <p>${escapeHtml(r.reason).replaceAll('\n', '<br>')}</p>
    <span class="status-pill ${escapeHtml(r.status)}">${escapeHtml(r.status)}</span>
  `;
}

function renderStudent(s) {
  detailProgress.textContent = `${s.required_done}/${window.REQUIRED_COUNT}`;
  detailStatus.textContent = s.chat_status;
  renderAnswers(s.answers || []);
  renderChat(s.chat || []);
  renderRequest(s.requests || []);
}

socket.on('student_detail_update', (data) => {
  if (data && data.id === window.STUDENT_ID) renderStudent(data);
});

socket.on('chat_live', async () => {
  const res = await fetch(`/api/lehrer/student/${window.STUDENT_ID}`);
  if (res.ok) renderStudent(await res.json());
});

async function decide(decision) {
  const res = await fetch(`/api/lehrer/chat/${window.STUDENT_ID}/${decision}`, {
    method: 'POST',
    headers: { 'X-Lehrer-Token': window.LEHRER_TOKEN }
  });
  if (res.ok) {
    const data = await fetch(`/api/lehrer/student/${window.STUDENT_ID}`);
    if (data.ok) renderStudent(await data.json());
  }
}

document.getElementById('approveBtn')?.addEventListener('click', () => decide('approve'));
document.getElementById('denyBtn')?.addEventListener('click', () => decide('deny'));
