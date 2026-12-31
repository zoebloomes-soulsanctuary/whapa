const $ = (id) => document.getElementById(id);
const messagesEl = $("messages");
const inputEl = $("input");
const sendBtn = $("sendBtn");
const convListEl = $("convList");
const chatTitleEl = $("chatTitle");

let state = { conversationId: null, conversations: [], busy: false, providers: [], provider: "" };

function providerLabel(id) {
  const p = state.providers.find((x) => x.id === id);
  return p ? p.label : "";
}

function selectedProvider() {
  const id = $("providerSelect").value;
  return id || state.provider || "";
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  return { ok: res.ok, status: res.status, data };
}

/* ---------- rendering ---------- */
function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function scrollToBottom() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function addBubble(role, text, extraClass = "", provider = "") {
  $("welcome")?.remove();
  const row = document.createElement("div");
  row.className = `msg-row ${role} ${extraClass}`.trim();
  const wrap = document.createElement("div");
  wrap.className = "bubble-wrap";
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  wrap.appendChild(bubble);
  const label = providerLabel(provider);
  if (role === "assistant" && label) {
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    meta.textContent = label;
    wrap.appendChild(meta);
  }
  row.appendChild(wrap);
  messagesEl.appendChild(row);
  scrollToBottom();
  return bubble;
}

function renderConversations() {
  convListEl.innerHTML = "";
  for (const c of state.conversations) {
    const item = document.createElement("div");
    item.className = "conv-item" + (c.id === state.conversationId ? " active" : "");
    item.setAttribute("role", "button");
    item.tabIndex = 0;
    const title = document.createElement("span");
    title.className = "conv-title";
    title.textContent = c.title;
    const del = document.createElement("button");
    del.className = "conv-del";
    del.textContent = "✕";
    del.setAttribute("aria-label", "Delete conversation");
    del.addEventListener("click", async (e) => {
      e.stopPropagation();
      await api(`/api/conversations/${c.id}`, { method: "DELETE" });
      if (state.conversationId === c.id) startNewChat();
      await loadConversations();
    });
    item.append(title, del);
    item.addEventListener("click", () => openConversation(c.id));
    item.addEventListener("keydown", (e) => { if (e.key === "Enter") openConversation(c.id); });
    convListEl.appendChild(item);
  }
}

async function loadConversations() {
  const { data } = await api("/api/conversations");
  state.conversations = data.conversations || [];
  renderConversations();
}

async function openConversation(id) {
  if (state.busy) return;
  const { ok, data } = await api(`/api/conversations/${id}/messages`);
  if (!ok) return;
  state.conversationId = id;
  const conv = state.conversations.find((c) => c.id === id);
  chatTitleEl.textContent = conv ? conv.title : "Chat";
  messagesEl.innerHTML = "";
  for (const m of data.messages) addBubble(m.role, m.content, "", m.provider || "");
  if (!data.messages.length) addBubble("assistant", "Hi! What would you like to work on today?");
  closeSidebar();
  renderConversations();
}

function startNewChat() {
  state.conversationId = null;
  chatTitleEl.textContent = "New chat";
  messagesEl.innerHTML = `
    <div class="welcome" id="welcome">
      <div class="welcome-mark">✦</div>
      <h2>Your personal coach for financial success</h2>
      <p>Focused on growing your income, launching your workbook and podcast, creating content, and finding collaborators. Pick which AI answers — they all share your profile, projects and chat history.</p>
      <div class="suggestions" id="suggestions">
        <button class="suggestion" data-text="Help me plan the next 30 days to launch my workbook.">Plan my workbook launch</button>
        <button class="suggestion" data-text="What's a realistic first step to grow my income this month?">Grow my income this month</button>
        <button class="suggestion" data-text="Help me outline my first 5 podcast episodes.">Outline my first podcast episodes</button>
        <button class="suggestion" data-text="Who should I look for as collaborators, and how do I reach out?">Find collaborators</button>
      </div>
    </div>`;
  bindSuggestions();
  renderConversations();
  closeSidebar();
}

function bindSuggestions() {
  document.querySelectorAll(".suggestion").forEach((b) => {
    b.addEventListener("click", () => sendMessage(b.dataset.text));
  });
}

/* ---------- chat ---------- */
async function sendMessage(textOverride) {
  const text = (textOverride ?? inputEl.value).trim();
  if (!text || state.busy) return;
  state.busy = true;
  sendBtn.disabled = true;
  inputEl.value = "";
  autoGrow();

  addBubble("user", text);
  const typing = addBubble("assistant", "Thinking…", "typing");

  try {
    const { ok, data } = await api("/api/chat", {
      method: "POST",
      body: { message: text, conversation_id: state.conversationId, provider: selectedProvider() },
    });
    typing.parentElement.remove();
    if (data.conversation_id && !state.conversationId) state.conversationId = data.conversation_id;
    if (ok) {
      addBubble("assistant", data.reply, "", data.provider || "");
    } else {
      addBubble("assistant", data.error || "Something went wrong. Please try again.", "error");
    }
    await loadConversations();
    const conv = state.conversations.find((c) => c.id === state.conversationId);
    if (conv) chatTitleEl.textContent = conv.title;
  } catch (err) {
    typing.parentElement.remove();
    addBubble("assistant", "Could not reach the server. Please try again.", "error");
  } finally {
    state.busy = false;
    sendBtn.disabled = false;
    inputEl.focus();
  }
}

function autoGrow() {
  inputEl.style.height = "auto";
  inputEl.style.height = Math.min(inputEl.scrollHeight, 160) + "px";
}

/* ---------- profile ---------- */
async function loadProfile() {
  const { data } = await api("/api/profile");
  for (const k of ["name", "income_goal", "workbook", "podcast", "notes"]) {
    $("p_" + k).value = data[k] || "";
  }
}

async function saveProfile() {
  const body = {};
  for (const k of ["name", "income_goal", "workbook", "podcast", "notes"]) {
    body[k] = $("p_" + k).value;
  }
  await api("/api/profile", { method: "POST", body });
  $("saveNote").textContent = "Saved ✓";
  setTimeout(() => ($("saveNote").textContent = ""), 2000);
}

/* ---------- sidebar (mobile) ---------- */
function closeSidebar() { $("sidebar").classList.remove("open"); }

/* ---------- events ---------- */
$("composer").addEventListener("submit", (e) => { e.preventDefault(); sendMessage(); });
inputEl.addEventListener("input", autoGrow);
inputEl.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(); }
});
$("newChatBtn").addEventListener("click", () => { if (!state.busy) startNewChat(); });
$("menuBtn").addEventListener("click", () => $("sidebar").classList.toggle("open"));
$("profileBtn").addEventListener("click", () => { $("profileOverlay").hidden = false; });
$("profileClose").addEventListener("click", () => { $("profileOverlay").hidden = true; });
$("profileOverlay").addEventListener("click", (e) => { if (e.target.id === "profileOverlay") $("profileOverlay").hidden = true; });
$("profileSave").addEventListener("click", saveProfile);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") $("profileOverlay").hidden = true;
});

/* ---------- AI providers ---------- */
async function loadProviders() {
  const { data } = await api("/api/status");
  state.providers = data.providers || [];
  if (data.ai_configured === false) $("keyBanner").hidden = false;

  const select = $("providerSelect");
  const saved = localStorage.getItem("coach_provider") || "";
  select.innerHTML = "";
  const configured = state.providers.filter((p) => p.configured);
  const unconfigured = state.providers.filter((p) => !p.configured);

  for (const p of configured) {
    const opt = document.createElement("option");
    opt.value = p.id;
    opt.textContent = `${p.label} · ${p.strength}`;
    select.appendChild(opt);
  }
  if (unconfigured.length) {
    const grp = document.createElement("optgroup");
    grp.label = "Not connected yet — add a key on the Secrets page";
    for (const p of unconfigured) {
      const opt = document.createElement("option");
      opt.value = p.id;
      opt.disabled = true;
      opt.textContent = `${p.label} · ${p.strength} (needs ${p.key_env})`;
      grp.appendChild(opt);
    }
    select.appendChild(grp);
  }
  if (configured.some((p) => p.id === saved)) select.value = saved;
  state.provider = configured.length ? select.value : "";
}

$("providerSelect").addEventListener("change", () => {
  state.provider = $("providerSelect").value;
  localStorage.setItem("coach_provider", state.provider);
});

/* ---------- init ---------- */
(async function init() {
  bindSuggestions();
  await loadProviders();
  await Promise.all([loadConversations(), loadProfile()]);
})();
