const tg = window.Telegram && window.Telegram.WebApp ? window.Telegram.WebApp : null;
if (tg) { tg.ready(); tg.expand(); }

// Укажите адрес вашего запущенного бэкенда (Railway / Render / туннель)
const API_BASE = window.CHRONICLE_API_BASE || "";
const INIT_DATA = tg ? tg.initData || "" : "";
const STORAGE_KEY = "chronicle_local_state_v1";

let chronicleData = null;
let state = {
  xp: 0,
  streak: 0,
  tickets: 1,
  completed_quests: [],
  custom_quests: [],
};

function loadLocalFallback() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) state = { ...state, ...JSON.parse(raw) };
  } catch (_) {}
}

function saveLocalFallback() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch (_) {}
}

async function apiFetch(path, options = {}) {
  if (!API_BASE) return null;
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  if (INIT_DATA) headers["X-Telegram-Init-Data"] = INIT_DATA;
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

function renderStats() {
  document.getElementById("stat-xp").textContent = `XP: ${state.xp || 0}`;
  document.getElementById("stat-streak").textContent = `Серия: ${state.streak || 0}`;
  document.getElementById("stat-tickets").textContent = `Билеты: ${state.tickets || 0}`;
}

function renderQuests() {
  const month = (chronicleData && chronicleData.months && chronicleData.months[0]) || { quests: [] };
  const list = document.getElementById("quest-list");
  list.innerHTML = "";
  const doneSet = new Set(state.completed_quests || []);

  (month.quests || []).forEach((q) => {
    const li = document.createElement("li");
    li.className = "quest-item";
    const isDone = doneSet.has(q.id);
    li.innerHTML = `<div><strong>${q.title}</strong><div class="quote">${q.description} (+${q.xp} XP)</div></div>`;
    const btn = document.createElement("button");
    btn.textContent = isDone ? "Готово" : "Закрыть";
    btn.disabled = isDone;
    btn.onclick = () => completeQuest(q.id, q.xp || 100);
    li.appendChild(btn);
    list.appendChild(li);
  });

  const customList = document.getElementById("custom-quest-list");
  customList.innerHTML = "";
  (state.custom_quests || []).forEach((cq) => {
    const li = document.createElement("li");
    li.className = "quest-item";
    li.innerHTML = `<div>${cq.is_done ? "✅" : "⬜"} <strong>${cq.title}</strong> (+${cq.xp} XP)</div>`;
    customList.appendChild(li);
  });
}

async function completeQuest(questId, xpGain) {
  try {
    const data = await apiFetch("/quest/done", {
      method: "POST",
      body: JSON.stringify({ quest_id: questId }),
    });
    if (data && data.state) {
      state = { ...state, ...data.state };
      saveLocalFallback();
      renderStats();
      renderQuests();
      return;
    }
  } catch (_) {}

  if (!state.completed_quests.includes(questId)) {
    state.completed_quests.push(questId);
    state.xp += xpGain;
    state.streak += 1;
    state.tickets += 1;
    saveLocalFallback();
    renderStats();
    renderQuests();
  }
}

async function pickSlot(slot) {
  const slotsEls = document.querySelectorAll(".card-slot");
  const resultBox = document.getElementById("ritual-result");

  try {
    const data = await apiFetch("/ritual/pick", {
      method: "POST",
      body: JSON.stringify({ slot }),
    });
    if (data && data.reward && data.state) {
      (data.slots || []).forEach((item, idx) => {
        if (slotsEls[idx]) {
          slotsEls[idx].classList.add("revealed");
          slotsEls[idx].textContent = item.label;
        }
      });
      state = { ...state, ...data.state };
      saveLocalFallback();
      renderStats();
      resultBox.textContent = `Награда: ${data.reward.label} — ${data.reward.description}`;
      return;
    }
  } catch (err) {
    if (String(err).includes("409")) {
      resultBox.textContent = "Билеты ритуала закончились. Закрой задание, чтобы получить билет.";
      return;
    }
  }

  if ((state.tickets || 0) <= 0) {
    resultBox.textContent = "Билеты ритуала закончились (офлайн-режим).";
    return;
  }
  state.tickets -= 1;
  state.xp += 150;
  saveLocalFallback();
  renderStats();
  slotsEls[slot].classList.add("revealed");
  slotsEls[slot].textContent = "+150 XP";
  resultBox.textContent = "Награда: +150 XP (офлайн-режим).";
}

function setupNav() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(btn.dataset.tab).classList.add("active");
    });
  });

  document.querySelectorAll(".card-slot").forEach((el) => {
    el.addEventListener("click", () => pickSlot(Number(el.dataset.slot)));
  });
}

async function init() {
  loadLocalFallback();
  setupNav();

  try {
    const res = await fetch("../data/chronicle.json");
    if (res.ok) chronicleData = await res.json();
  } catch (_) {}

  const month = (chronicleData && chronicleData.months && chronicleData.months[0]) || null;
  if (month) {
    document.getElementById("char-name").textContent = month.character_name || "Сигрид Буревестница";
    document.getElementById("quote-line").textContent = (month.quotes && month.quotes.morning) || "";
  }

  try {
    const remoteState = await apiFetch("/state");
    if (remoteState) {
      state = { ...state, ...remoteState };
      saveLocalFallback();
    }
  } catch (_) {}

  renderStats();
  renderQuests();
}

init();
