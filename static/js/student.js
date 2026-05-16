const state = window.ESSAM_STATE || {};
const requiredCount = state.requiredCount || 5;
const studentToken = state.studentToken || '';
const socket = io();
socket.emit('schueler_join', { token: studentToken });

let chatStatus = state.chatStatus || 'locked';
let chatEnded = Boolean(state.chatEnded);
let tippAnimation = null;
let soundscapeStarted = false;

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

function setActiveTab(name) {
  $$('.tab-btn').forEach((btn) => btn.classList.toggle('active', btn.dataset.tab === name));
  $$('.tab-panel').forEach((panel) => panel.classList.toggle('active', panel.id === `tab-${name}`));
  if (name === 'chat') {
    startSoundscape();
    refreshChatStatus();
  } else {
    pauseSoundscape();
  }
}

function startSoundscape() {
  const audio = $('#soundscape');
  if (!audio) return;
  if (!audio.src) {
    audio.src = audio.dataset.src;
  }
  audio.volume = 0.45;
  soundscapeStarted = true;
  audio.play().catch(() => {
    soundscapeStarted = false;
  });
}

function pauseSoundscape() {
  const audio = $('#soundscape');
  if (!audio || !soundscapeStarted) return;
  audio.pause();
}

$$('.tab-btn').forEach((btn) => {
  btn.addEventListener('click', () => setActiveTab(btn.dataset.tab));
});

$('#jumpChatBtn')?.addEventListener('click', () => setActiveTab('chat'));

window.addEventListener('scroll', () => {
  const max = document.documentElement.scrollHeight - window.innerHeight;
  const scrolled = max > 0 ? (window.pageYOffset / max) * 100 : 0;
  $('#scrollProgress').style.width = `${scrolled}%`;
});

function currentRequiredDone() {
  return $$('[data-required="true"]').filter((el) => el.value.trim().length > 0).length;
}

function updateProgress(done = currentRequiredDone()) {
  $('#progressText').textContent = `${done}/${requiredCount} Pflichtfragen ausgefüllt`;
  $('#progressFill').style.width = `${Math.round((done / requiredCount) * 100)}%`;
  updateGate(done);
}

function updateGate(done = currentRequiredDone()) {
  const gateTitle = $('#gateTitle');
  const gateText = $('#gateText');
  const requestBtn = $('#requestChatBtn');
  const chatInput = $('#chat-input');
  const sendBtn = $('#sendChatBtn');

  if (chatEnded) {
    gateTitle.textContent = 'Das Gespräch ist beendet';
    gateText.textContent = 'Die Arbeit ruft Essam zurück zur Baustelle.';
    requestBtn.disabled = true;
    chatInput.disabled = true;
    sendBtn.disabled = true;
    return;
  }

  if (chatStatus === 'allowed') {
    gateTitle.textContent = 'Gespräch freigegeben';
    gateText.textContent = 'Du kannst Essam jetzt deine vorbereiteten Fragen stellen.';
    requestBtn.disabled = true;
    requestBtn.innerHTML = '<i class="fas fa-check"></i> Freigegeben';
    chatInput.disabled = false;
    sendBtn.disabled = false;
    return;
  }

  chatInput.disabled = true;
  sendBtn.disabled = true;

  if (chatStatus === 'pending') {
    gateTitle.textContent = 'Freigabe angefragt';
    gateText.textContent = 'Warte kurz, bis deine Lehrkraft das Interview freigibt.';
    requestBtn.disabled = true;
    requestBtn.innerHTML = '<i class="fas fa-hourglass-half"></i> Anfrage läuft';
    return;
  }

  if (chatStatus === 'denied') {
    gateTitle.textContent = 'Freigabe abgelehnt';
    gateText.textContent = 'Überarbeite deine vorbereiteten Fragen und frage danach erneut nach.';
    requestBtn.disabled = done < requiredCount;
    requestBtn.innerHTML = '<i class="fas fa-hand-paper"></i> Freigabe erneut anfragen';
    return;
  }

  gateTitle.textContent = 'Gespräch noch gesperrt';
  gateText.textContent = done >= requiredCount
    ? 'Deine Pflichtfragen sind fertig. Frage jetzt die Chatfreigabe an.'
    : 'Fülle zuerst alle fünf vorbereitenden Fragen aus.';
  requestBtn.disabled = done < requiredCount;
  requestBtn.innerHTML = '<i class="fas fa-hand-paper"></i> Freigabe anfragen';
}

function debounce(fn, wait = 450) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

function authHeaders(extra = {}) {
  return {
    ...extra,
    'X-Schueler-Token': studentToken
  };
}

async function readJson(res) {
  const text = await res.text();
  try {
    return text ? JSON.parse(text) : {};
  } catch {
    return { error: 'Der Server hat keine gültige JSON-Antwort geliefert. Bitte Schülerseite neu laden.' };
  }
}

async function saveField(fieldKey, value) {
  const res = await fetch('/api/answers', {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ field_key: fieldKey, value })
  });
  if (!res.ok) return;
  const data = await readJson(res);
  updateProgress(data.required_done);
}

const debouncedSave = debounce((el) => saveField(el.dataset.field, el.value));

$$('[data-field]').forEach((el) => {
  el.addEventListener('input', () => {
    updateProgress();
    debouncedSave(el);
  });
});

$('#requestChatBtn')?.addEventListener('click', async () => {
  const res = await fetch('/api/chat/request', {
    method: 'POST',
    headers: authHeaders()
  });
  const data = await readJson(res);
  if (!res.ok) {
    $('#gateText').textContent = data.error || 'Die Freigabe konnte nicht angefragt werden.';
    return;
  }
  chatStatus = data.status;
  updateGate();
});

function zeigeTextWortFuerWort(text, callback) {
  const speechBubble = $('#speech-bubble');
  const words = String(text || '').split(' ');
  let i = 0;
  speechBubble.textContent = '';
  speechBubble.classList.add('sichtbar');
  if (tippAnimation) clearInterval(tippAnimation);
  tippAnimation = setInterval(() => {
    if (i < words.length) {
      speechBubble.textContent += `${words[i]} `;
      i += 1;
    } else {
      clearInterval(tippAnimation);
      if (callback) callback();
    }
  }, 95);
}

async function sendChat() {
  const input = $('#chat-input');
  const text = input.value.trim();
  if (!text || chatStatus !== 'allowed' || chatEnded) return;
  input.value = '';
  zeigeTextWortFuerWort('Ich denke über deine Frage nach...');
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    body: JSON.stringify({ message: text })
  });
  const data = await readJson(res);
  if (!res.ok) {
    zeigeTextWortFuerWort(data.error || 'Entschuldigung, es gab ein Verbindungsproblem.');
    return;
  }
  chatEnded = Boolean(data.ended);
  zeigeTextWortFuerWort(data.reply);
  updateGate();
}

$('#sendChatBtn')?.addEventListener('click', sendChat);
$('#chat-input')?.addEventListener('keydown', (event) => {
  if (event.key === 'Enter') {
    event.preventDefault();
    sendChat();
  }
});

async function refreshChatStatus() {
  const res = await fetch('/api/chat/status', { headers: authHeaders() });
  if (!res.ok) return;
  const data = await readJson(res);
  chatStatus = data.status;
  chatEnded = Boolean(data.ended);
  updateProgress(data.required_done);
}

socket.on('ki_entscheidung', (data) => {
  chatStatus = data.status;
  updateGate();
  if (chatStatus === 'allowed') {
    zeigeTextWortFuerWort('Hallo! Ich bin Essam. Was möchtest du über mein Leben und meine Arbeit an der großen Pyramide wissen?');
  } else {
    zeigeTextWortFuerWort('Deine Lehrkraft möchte, dass du deine Fragen noch einmal prüfst.');
  }
});

socket.on('classroom_reset', () => {
  window.location.href = '/';
});

window.addEventListener('load', () => {
  updateProgress(state.requiredDone);
  zeigeTextWortFuerWort('Hallo! Ich bin Essam. Bereite deine Fragen gut vor, dann sprechen wir über mein Leben an der großen Pyramide.');
});
