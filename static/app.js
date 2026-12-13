const STORAGE_KEY = 'nexa_ai_state_v3';

const DEFAULT_PROFILE = {
  name: '',
  role: '',
  city: '',
  color: '#6b7280',
};

const state = {
  view: 'landing',
  authTab: 'login',
  authUser: null,
  chats: [],
  activeChatId: null,
  searchQuery: '',
  responseMode: 'conversational',
  sessionTokens: 0,
  sessionCostUsd: 0,
  models: [],
  defaultModel: 'gemini-3.5-flash-lite',
  apiConfigured: true,
  abortController: null,
  profile: { ...DEFAULT_PROFILE },
  recognition: null,
};

const el = {
  landingView: document.querySelector('#landing-view'),
  authView: document.querySelector('#auth-view'),
  chatView: document.querySelector('#chat-view'),
  authTitle: document.querySelector('#auth-title'),
  authSubtitle: document.querySelector('#auth-subtitle'),
  authError: document.querySelector('#auth-error'),
  tabLogin: document.querySelector('#tab-login'),
  tabSignup: document.querySelector('#tab-signup'),
  loginForm: document.querySelector('#login-form'),
  signupForm: document.querySelector('#signup-form'),
  loginEmail: document.querySelector('#login-email'),
  loginPassword: document.querySelector('#login-password'),
  loginSubmitBtn: document.querySelector('#login-submit-btn'),
  signupName: document.querySelector('#signup-name'),
  signupEmail: document.querySelector('#signup-email'),
  signupPassword: document.querySelector('#signup-password'),
  signupCity: document.querySelector('#signup-city'),
  signupSubmitBtn: document.querySelector('#signup-submit-btn'),
  landingSignInBtn: document.querySelector('#landing-signin-btn'),
  landingSignUpBtn: document.querySelector('#landing-signup-btn'),
  landingProfileBtn: document.querySelector('#landing-profile-btn'),
  profileSignInBtn: document.querySelector('#profile-signin-btn'),
  profileLogoutBtn: document.querySelector('#profile-logout-btn'),
  chatMain: document.querySelector('#chat-main'),
  menuDrawer: document.querySelector('#menu-drawer'),
  menuBackdrop: document.querySelector('#menu-backdrop'),
  menuToggle: document.querySelector('#menu-toggle'),
  sidebarCollapseBtn: document.querySelector('#sidebar-collapse-btn'),
  toggleSearchBtn: document.querySelector('#toggle-search-btn'),
  chatSearchBox: document.querySelector('#chat-search-box'),
  chatSearchInput: document.querySelector('#chat-search-input'),
  settingsModal: document.querySelector('#settings-modal'),
  profileModal: document.querySelector('#profile-modal'),
  pinnedSection: document.querySelector('#pinned-section'),
  pinnedList: document.querySelector('#pinned-list'),
  chatList: document.querySelector('#chat-list'),
  chat: document.querySelector('#chat'),
  jumpToLatest: document.querySelector('#jump-to-latest'),
  welcome: document.querySelector('#welcome'),
  welcomeTitle: document.querySelector('#welcome-title'),
  emptyQuickChips: document.querySelector('#empty-quick-chips'),
  chatDisclaimer: document.querySelector('#chat-disclaimer'),
  form: document.querySelector('#chat-form'),
  prompt: document.querySelector('#prompt'),
  send: document.querySelector('#send'),
  stop: document.querySelector('#stop-stream'),
  plusBtn: document.querySelector('#plus-btn'),
  plusMenu: document.querySelector('#plus-menu'),
  plusLiveState: document.querySelector('#plus-live-state'),
  inlineModeToggle: document.querySelector('#inline-mode-toggle'),
  inlineModeLabel: document.querySelector('#inline-mode-label'),
  micBtn: document.querySelector('#mic-btn'),
  count: document.querySelector('#message-count'),
  modelSelect: document.querySelector('#model-select'),
  enableLiveTools: document.querySelector('#enable-live-tools'),
  activeModelLabel: document.querySelector('#active-model-label'),
  modePill: document.querySelector('#mode-pill'),
  instructions: document.querySelector('#instructions'),
  temperature: document.querySelector('#temperature'),
  temperatureVal: document.querySelector('#temperature-value'),
  topP: document.querySelector('#top-p'),
  topPVal: document.querySelector('#top-p-value'),
  maxTokens: document.querySelector('#max-tokens'),
  maxTokensVal: document.querySelector('#tokens-value'),
  historyWindow: document.querySelector('#history-window'),
  historyWindowVal: document.querySelector('#history-window-value'),
  budgetLimit: document.querySelector('#budget-limit'),
  budgetLimitVal: document.querySelector('#budget-limit-value'),
  budgetFill: document.querySelector('#budget-fill'),
  budgetNote: document.querySelector('#budget-note'),
  sessionTokens: document.querySelector('#session-tokens'),
  sessionCost: document.querySelector('#session-cost'),
  topbarUsage: document.querySelector('#topbar-usage'),
  statusBadge: document.querySelector('#status-badge'),
  statusText: document.querySelector('#status-text'),
  // Profile elements
  landingAvatar: document.querySelector('#landing-avatar'),
  landingProfileName: document.querySelector('#landing-profile-name'),
  menuProfileAvatar: document.querySelector('#menu-profile-avatar'),
  menuProfileName: document.querySelector('#menu-profile-name'),
  menuProfileMeta: document.querySelector('#menu-profile-meta'),
  profileForm: document.querySelector('#profile-form'),
  profileName: document.querySelector('#profile-name'),
  profileRole: document.querySelector('#profile-role'),
  profileCity: document.querySelector('#profile-city'),
  profilePreviewAvatar: document.querySelector('#profile-preview-avatar'),
  profilePreviewName: document.querySelector('#profile-preview-name'),
  profilePreviewSub: document.querySelector('#profile-preview-sub'),
};

function createChatObject() {
  return {
    id: `chat_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
    title: 'New chat',
    pinned: false,
    messages: [],
    updatedAt: Date.now(),
  };
}

function getActiveChat() {
  let chat = state.chats.find((c) => c.id === state.activeChatId);
  if (!chat) {
    chat = createChatObject();
    state.chats.unshift(chat);
    state.activeChatId = chat.id;
  }
  return chat;
}

function saveState() {
  try {
    const payload = {
      chats: state.chats.slice(0, 30),
      activeChatId: state.activeChatId,
      sessionTokens: state.sessionTokens,
      sessionCostUsd: state.sessionCostUsd,
      budgetLimit: Number(el.budgetLimit.value),
      model: el.modelSelect.value,
      responseMode: state.responseMode,
      enableLiveTools: el.enableLiveTools.checked,
      instructions: el.instructions.value,
      temperature: Number(el.temperature.value),
      topP: Number(el.topP.value),
      maxTokens: Number(el.maxTokens.value),
      historyWindow: Number(el.historyWindow.value),
      profile: state.profile,
    };
    localStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
  } catch {
    // Ignore storage quota errors.
  }
}

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return;
    const saved = JSON.parse(raw);
    if (Array.isArray(saved.chats) && saved.chats.length > 0) {
      state.chats = saved.chats.map((c) => ({ pinned: false, ...c }));
      state.activeChatId = saved.activeChatId || saved.chats[0].id;
    }
    if (typeof saved.sessionTokens === 'number') state.sessionTokens = saved.sessionTokens;
    if (typeof saved.sessionCostUsd === 'number') state.sessionCostUsd = saved.sessionCostUsd;
    if (saved.responseMode === 'structured' || saved.responseMode === 'conversational') {
      state.responseMode = saved.responseMode;
    }
    if (typeof saved.enableLiveTools === 'boolean') {
      el.enableLiveTools.checked = saved.enableLiveTools;
    }
    if (typeof saved.instructions === 'string' && saved.instructions.trim()) {
      el.instructions.value = saved.instructions;
    }
    if (typeof saved.temperature === 'number') el.temperature.value = String(saved.temperature);
    if (typeof saved.topP === 'number') el.topP.value = String(saved.topP);
    if (typeof saved.maxTokens === 'number') el.maxTokens.value = String(saved.maxTokens);
    if (typeof saved.historyWindow === 'number') el.historyWindow.value = String(saved.historyWindow);
    if (typeof saved.budgetLimit === 'number') el.budgetLimit.value = String(saved.budgetLimit);
    if (typeof saved.model === 'string') state.defaultModel = saved.model;
    if (saved.profile && typeof saved.profile === 'object') {
      state.profile = { ...DEFAULT_PROFILE, ...saved.profile };
    }
  } catch {
    // Start clean if saved state is malformed.
  }
}

function getInitials(name) {
  const clean = (name || '').trim();
  if (!clean) return 'Y';
  const parts = clean.split(/\s+/).slice(0, 2);
  return parts.map((p) => p[0].toUpperCase()).join('');
}

function applyProfileUI() {
  const name = state.profile.name.trim();
  const role = state.profile.role.trim();
  const city = state.profile.city.trim();
  const color = state.profile.color || DEFAULT_PROFILE.color;
  const initials = getInitials(name);
  const signedIn = Boolean(state.authUser);

  document.documentElement.style.setProperty('--user-avatar', color);

  el.landingSignInBtn.hidden = signedIn;
  el.landingSignUpBtn.hidden = signedIn;
  el.landingProfileBtn.hidden = !signedIn;
  el.profileSignInBtn.hidden = signedIn;
  el.profileLogoutBtn.hidden = !signedIn;

  el.landingAvatar.textContent = initials;
  el.landingProfileName.textContent = name || 'Profile';

  el.menuProfileAvatar.textContent = initials;
  el.menuProfileName.textContent = name || 'Guest User';
  const planLabel = signedIn ? (state.authUser.email || 'Member') : 'Guest';
  const metaParts = [role || planLabel, city].filter(Boolean);
  el.menuProfileMeta.textContent = metaParts.join(' · ');

  el.welcomeTitle.textContent = name
    ? `What's on the agenda today, ${name}?`
    : "What's on the agenda today?";

  el.profileName.value = state.profile.name;
  el.profileRole.value = state.profile.role;
  el.profileCity.value = state.profile.city;
  updateProfileModalPreview();
}

function updateProfileModalPreview() {
  const name = el.profileName.value.trim();
  const role = el.profileRole.value.trim();
  const city = el.profileCity.value.trim();
  const activeSwatch = document.querySelector('#avatar-colors .swatch.active');
  const color = activeSwatch ? activeSwatch.dataset.color : state.profile.color;

  el.profilePreviewAvatar.textContent = getInitials(name);
  el.profilePreviewAvatar.style.background = color;
  el.profilePreviewName.textContent = name || 'Guest User';
  el.profilePreviewSub.textContent = [role, city || 'Auto-detected location'].filter(Boolean).join(' · ');
}

function setAuthTab(tabName) {
  state.authTab = tabName === 'signup' ? 'signup' : 'login';
  const isSignup = state.authTab === 'signup';
  el.tabLogin.classList.toggle('active', !isSignup);
  el.tabSignup.classList.toggle('active', isSignup);
  el.tabLogin.setAttribute('aria-selected', String(!isSignup));
  el.tabSignup.setAttribute('aria-selected', String(isSignup));
  el.loginForm.hidden = isSignup;
  el.signupForm.hidden = !isSignup;
  el.authError.hidden = true;
  el.authTitle.textContent = isSignup ? 'Create your account' : 'Welcome back';
  el.authSubtitle.textContent = isSignup
    ? 'Sign up for Nexa AI to save your profile, city, and chat workspace.'
    : 'Sign in to sync your profile, location, and Nexa AI workspace.';
}

function showView(viewName, pushHistory = true) {
  if (viewName === 'login' || viewName === 'signup') {
    state.view = viewName;
    setAuthTab(viewName);
  } else {
    state.view = viewName === 'chat' ? 'chat' : 'landing';
  }

  const isChat = state.view === 'chat';
  const isAuth = state.view === 'login' || state.view === 'signup';

  el.landingView.hidden = isChat || isAuth;
  el.authView.hidden = !isAuth;
  el.chatView.hidden = !isChat;

  if (pushHistory) {
    const targetPath = isChat ? '/chat' : (isAuth ? `/${state.view}` : '/');
    if (window.location.pathname !== targetPath) {
      window.history.pushState({ view: state.view }, '', targetPath);
    }
  }

  if (isChat) {
    scrollToBottom();
    el.prompt.focus();
  } else if (isAuth) {
    if (state.authTab === 'signup') el.signupName.focus();
    else el.loginEmail.focus();
  }
}

function isMobileViewport() {
  return window.matchMedia('(max-width: 900px)').matches;
}

function openMenu() {
  if (isMobileViewport()) {
    el.menuDrawer.classList.add('open');
    el.menuBackdrop.hidden = false;
  } else {
    el.chatView.classList.remove('sidebar-collapsed');
  }
  el.menuToggle.setAttribute('aria-expanded', 'true');
}

function closeMenu() {
  if (isMobileViewport()) {
    el.menuDrawer.classList.remove('open');
    el.menuBackdrop.hidden = true;
  } else {
    el.chatView.classList.add('sidebar-collapsed');
  }
  el.menuToggle.setAttribute('aria-expanded', 'false');
}

function openSettingsModal() {
  if (isMobileViewport()) closeMenu();
  el.plusMenu.hidden = true;
  el.settingsModal.hidden = false;
}

function closeSettingsModal() {
  el.settingsModal.hidden = true;
}

function openProfileModal() {
  if (isMobileViewport()) closeMenu();
  el.plusMenu.hidden = true;
  el.profileName.value = state.profile.name;
  el.profileRole.value = state.profile.role;
  el.profileCity.value = state.profile.city;
  document.querySelectorAll('#avatar-colors .swatch').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.color === state.profile.color);
  });
  updateProfileModalPreview();
  el.profileModal.hidden = false;
  el.profileName.focus();
}

function closeProfileModal() {
  el.profileModal.hidden = true;
}

function setStatus(mode, text) {
  el.statusBadge.classList.remove('streaming', 'error');
  if (mode === 'streaming' || mode === 'error') {
    el.statusBadge.classList.add(mode);
  }
  el.statusText.textContent = text;
}

function escapeHtml(text) {
  return String(text)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
}

function getApiErrorMessage(payload, fallback) {
  if (typeof payload?.detail === 'string') return payload.detail;
  if (typeof payload?.message === 'string') return payload.message;
  if (Array.isArray(payload?.detail)) {
    const first = payload.detail[0] || {};
    const field = Array.isArray(first.loc) ? first.loc.at(-1) : '';
    const message = first.msg || 'Invalid input.';
    return field ? `${String(field).replaceAll('_', ' ')}: ${message}` : message;
  }
  return fallback;
}

function formatInlineMarkdown(text) {
  let out = escapeHtml(text);
  out = out.replace(/`([^`]+)`/g, '<code>$1</code>');
  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  out = out.replace(/\*([^*]+)\*/g, '<em>$1</em>');
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  return out;
}

function renderMarkdown(markdown) {
  if (!markdown) return '';
  const segments = String(markdown).split(/```([a-zA-Z0-9_-]*)\n([\s\S]*?)```/g);
  const htmlParts = [];

  for (let i = 0; i < segments.length; i += 3) {
    const plain = segments[i] || '';
    const lang = segments[i + 1];
    const code = segments[i + 2];

    if (plain.trim()) {
      const blocks = plain.trim().split(/\n{2,}/);
      for (const block of blocks) {
        const lines = block.split('\n');
        if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
          const items = lines.map((l) => `<li>${formatInlineMarkdown(l.replace(/^\s*[-*]\s+/, ''))}</li>`).join('');
          htmlParts.push(`<ul>${items}</ul>`);
        } else if (lines.every((l) => /^\s*\d+\.\s+/.test(l))) {
          const items = lines.map((l) => `<li>${formatInlineMarkdown(l.replace(/^\s*\d+\.\s+/, ''))}</li>`).join('');
          htmlParts.push(`<ol>${items}</ol>`);
        } else {
          const renderedLines = lines.map((line) => {
            if (/^###\s+/.test(line)) return `<h3>${formatInlineMarkdown(line.replace(/^###\s+/, ''))}</h3>`;
            if (/^##\s+/.test(line)) return `<h2>${formatInlineMarkdown(line.replace(/^##\s+/, ''))}</h2>`;
            if (/^#\s+/.test(line)) return `<h1>${formatInlineMarkdown(line.replace(/^#\s+/, ''))}</h1>`;
            return formatInlineMarkdown(line);
          });
          htmlParts.push(`<p>${renderedLines.join('<br />')}</p>`);
        }
      }
    }

    if (typeof code === 'string') {
      const safeLang = escapeHtml(lang || 'code');
      const safeCode = escapeHtml(code.replace(/\n$/, ''));
      htmlParts.push(
        `<div class="code-block"><div class="code-header"><span>${safeLang}</span><button type="button" class="copy-code">Copy</button></div><pre><code>${safeCode}</code></pre></div>`
      );
    }
  }

  return htmlParts.join('');
}

function renderStructuredCard(structured) {
  const confidence = ['low', 'medium', 'high'].includes(structured.confidence) ? structured.confidence : 'high';
  const keyPoints = Array.isArray(structured.key_points) ? structured.key_points : [];
  const actionItems = Array.isArray(structured.action_items) ? structured.action_items : [];
  const followUps = Array.isArray(structured.follow_ups) ? structured.follow_ups : [];

  const keyPointsHtml = keyPoints.length
    ? `<div class="structured-section"><h4>Key points</h4><ul>${keyPoints.map((p) => `<li>${formatInlineMarkdown(p)}</li>`).join('')}</ul></div>`
    : '';
  const actionsHtml = actionItems.length
    ? `<div class="structured-section"><h4>Action items</h4><ul>${actionItems.map((a) => `<li>${formatInlineMarkdown(a)}</li>`).join('')}</ul></div>`
    : '';
  const followUpsHtml = followUps.length
    ? `<div class="structured-section"><h4>Follow-up prompts</h4><div class="followups">${followUps.map((f) => `<button type="button" class="followup-chip" data-followup="${escapeHtml(f)}">${escapeHtml(f)}</button>`).join('')}</div></div>`
    : '';

  return `
    <div class="structured-card">
      <div class="structured-top">
        <strong>Structured Response</strong>
        <span class="confidence-badge ${confidence}">Confidence: ${escapeHtml(confidence)}</span>
      </div>
      <div>${renderMarkdown(structured.summary || '')}</div>
      ${keyPointsHtml}
      ${actionsHtml}
      ${followUpsHtml}
      <details class="raw-json-details">
        <summary>View raw JSON</summary>
        <pre>${escapeHtml(JSON.stringify(structured, null, 2))}</pre>
      </details>
    </div>
  `;
}

function syncSettingOutputs() {
  el.temperatureVal.value = el.temperature.value;
  el.topPVal.value = el.topP.value;
  el.maxTokensVal.value = el.maxTokens.value;
  el.historyWindowVal.value = el.historyWindow.value;
  el.budgetLimitVal.value = `$${Number(el.budgetLimit.value).toFixed(2)}`;

  const isStructured = state.responseMode === 'structured';
  document.querySelectorAll('.mode-btn').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.mode === state.responseMode);
  });
  el.modePill.textContent = isStructured ? 'Structured JSON' : 'Streaming';
  el.inlineModeToggle.classList.toggle('active', isStructured);
  el.inlineModeLabel.textContent = isStructured ? 'Structured' : 'Think';
  el.plusLiveState.textContent = el.enableLiveTools.checked ? 'On' : 'Off';

  const selectedModel = state.models.find((m) => m.id === el.modelSelect.value);
  if (selectedModel) {
    el.activeModelLabel.textContent = selectedModel.label;
  } else if (el.modelSelect.value) {
    el.activeModelLabel.textContent = el.modelSelect.value;
  }
}

function updateUsageUI() {
  const budget = Math.max(0.01, Number(el.budgetLimit.value));
  const pct = Math.min(100, Math.round((state.sessionCostUsd / budget) * 100));

  el.sessionTokens.textContent = state.sessionTokens.toLocaleString();
  el.sessionCost.textContent = `$${state.sessionCostUsd.toFixed(4)}`;
  el.topbarUsage.textContent = `${state.sessionTokens.toLocaleString()} tokens · $${state.sessionCostUsd.toFixed(4)}`;

  el.budgetFill.style.width = `${pct}%`;
  el.budgetFill.classList.remove('warn', 'over');
  if (state.sessionCostUsd >= budget) {
    el.budgetFill.classList.add('over');
    el.budgetNote.textContent = `Budget limit reached (${pct}%). Raise cap or reset usage.`;
  } else if (pct >= 80) {
    el.budgetFill.classList.add('warn');
    el.budgetNote.textContent = `${pct}% of session budget used (approaching limit).`;
  } else {
    el.budgetNote.textContent = `${pct}% of session budget used`;
  }
}

function updateMessageCount() {
  const count = getActiveChat().messages.length;
  el.count.textContent = `${count} message${count === 1 ? '' : 's'}`;
}

function buildChatRowElement(chat) {
  const row = document.createElement('div');
  row.className = `chat-item${chat.id === state.activeChatId ? ' active' : ''}`;

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'recent-chat';
  btn.title = chat.title;
  btn.textContent = chat.title;
  btn.addEventListener('click', () => {
    if (state.abortController) return;
    state.activeChatId = chat.id;
    showView('chat');
    renderConversation();
    renderChatList();
    if (isMobileViewport()) closeMenu();
    saveState();
  });

  const actions = document.createElement('div');
  actions.className = 'chat-row-actions';

  const pinBtn = document.createElement('button');
  pinBtn.type = 'button';
  pinBtn.className = 'row-action-btn';
  pinBtn.title = chat.pinned ? 'Unpin chat' : 'Pin chat';
  pinBtn.textContent = chat.pinned ? '★' : '☆';
  pinBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    chat.pinned = !chat.pinned;
    renderChatList();
    saveState();
  });

  const delBtn = document.createElement('button');
  delBtn.type = 'button';
  delBtn.className = 'row-action-btn delete';
  delBtn.title = 'Delete chat';
  delBtn.setAttribute('aria-label', `Delete ${chat.title}`);
  delBtn.textContent = '✕';
  delBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (state.abortController) return;
    state.chats = state.chats.filter((c) => c.id !== chat.id);
    if (state.activeChatId === chat.id) {
      state.activeChatId = state.chats[0]?.id || null;
    }
    renderConversation();
    renderChatList();
    saveState();
  });

  actions.append(pinBtn, delBtn);
  row.append(btn, actions);
  return row;
}

function renderChatList() {
  el.pinnedList.innerHTML = '';
  el.chatList.innerHTML = '';

  const q = state.searchQuery.trim().toLowerCase();
  const visible = state.chats.filter((c) => {
    if (c.messages.length === 0 && c.id !== state.activeChatId) return false;
    if (!q) return true;
    return c.title.toLowerCase().includes(q);
  });

  const pinned = visible.filter((c) => c.pinned);
  const recents = visible.filter((c) => !c.pinned);

  el.pinnedSection.hidden = pinned.length === 0;
  for (const chat of pinned) {
    el.pinnedList.append(buildChatRowElement(chat));
  }

  if (!recents.length) {
    const empty = document.createElement('p');
    empty.className = 'empty-history';
    empty.textContent = q ? 'No matching chats.' : 'No recent chats yet.';
    el.chatList.append(empty);
  } else {
    for (const chat of recents) {
      el.chatList.append(buildChatRowElement(chat));
    }
  }
}

function scrollToBottom() {
  el.chat.scrollTop = el.chat.scrollHeight;
  el.jumpToLatest.hidden = true;
}

function updateJumpToLatest() {
  const distanceFromBottom = el.chat.scrollHeight - el.chat.scrollTop - el.chat.clientHeight;
  el.jumpToLatest.hidden = distanceFromBottom < 120;
}

function renderMessageMeta(container, usage) {
  const meta = document.createElement('div');
  meta.className = 'message-meta';
  if (Array.isArray(usage.tools_used) && usage.tools_used.length > 0) {
    const uniqueTools = [...new Set(usage.tools_used)];
    for (const toolName of uniqueTools) {
      const pill = document.createElement('span');
      pill.className = 'tool-pill';
      pill.textContent = `⚡ ${toolName.replaceAll('_', ' ')}`;
      meta.append(pill);
    }
  }
  const trimmedNote = usage.trimmed_messages > 0
    ? ` · trimmed ${usage.trimmed_messages} older msg${usage.trimmed_messages === 1 ? '' : 's'}`
    : '';
  const summary = document.createElement('span');
  summary.textContent = `${usage.prompt_tokens} in / ${usage.output_tokens} out tokens · $${Number(usage.estimated_cost_usd).toFixed(6)}${trimmedNote}`;
  meta.append(summary);
  container.append(meta);
}

function addAssistantActions(article, container, content) {
  const actions = document.createElement('div');
  actions.className = 'assistant-actions';

  const copy = document.createElement('button');
  copy.type = 'button';
  copy.title = 'Copy response';
  copy.setAttribute('aria-label', 'Copy response');
  copy.textContent = 'Copy';
  copy.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(content);
      copy.textContent = 'Copied';
      setTimeout(() => { copy.textContent = 'Copy'; }, 1400);
    } catch {
      copy.textContent = 'Unable to copy';
      setTimeout(() => { copy.textContent = 'Copy'; }, 1400);
    }
  });

  const regenerate = document.createElement('button');
  regenerate.type = 'button';
  regenerate.title = 'Regenerate response';
  regenerate.setAttribute('aria-label', 'Regenerate response');
  regenerate.textContent = 'Regenerate';
  regenerate.addEventListener('click', () => {
    if (state.abortController) return;
    const active = getActiveChat();
    const lastAssistantIndex = active.messages.map((message) => message.role).lastIndexOf('assistant');
    if (lastAssistantIndex < 0) return;
    active.messages.splice(lastAssistantIndex, 1);
    article.remove();
    saveState();
    sendConversationTurn(active);
  });

  actions.append(copy, regenerate);
  container.append(actions);
}

function setEmptyLayoutState(isEmpty) {
  el.chatMain.classList.toggle('empty-state', isEmpty);
  el.welcome.hidden = !isEmpty;
  el.emptyQuickChips.hidden = !isEmpty;
  el.chatDisclaimer.hidden = isEmpty;
}

function createMessageElement(msg, pending = false) {
  setEmptyLayoutState(false);

  const article = document.createElement('article');
  article.className = `message ${msg.role}`;

  const avatar = document.createElement('div');
  avatar.className = 'avatar';
  avatar.textContent = msg.role === 'user' ? getInitials(state.profile.name) : 'N';

  const body = document.createElement('div');
  body.className = 'message-body';

  const bubble = document.createElement('div');
  bubble.className = `bubble${pending ? ' typing' : ''}${msg.error ? ' error-bubble' : ''}`;

  if (msg.role === 'user') {
    bubble.textContent = msg.content;
  } else if (msg.structured) {
    bubble.innerHTML = renderStructuredCard(msg.structured);
  } else if (pending && !msg.content) {
    bubble.textContent = 'Nexa AI is connecting…';
  } else {
    bubble.innerHTML = renderMarkdown(msg.content);
  }

  body.append(bubble);

  if (msg.usage) {
    renderMessageMeta(body, msg.usage);
  } else if (msg.error) {
    const meta = document.createElement('div');
    meta.className = 'message-meta';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'retry-btn';
    retry.textContent = '↻ Retry';
    retry.addEventListener('click', () => retryLastUserMessage(article));
    meta.append(retry);
    body.append(meta);
  }

  if (msg.role === 'assistant' && !pending && !msg.error && msg.content) {
    addAssistantActions(article, body, msg.content);
  }

  article.append(avatar, body);
  el.chat.append(article);
  scrollToBottom();
  return { article, bubble, body };
}

function renderConversation() {
  el.chat.querySelectorAll('.message').forEach((node) => node.remove());
  const active = getActiveChat();
  if (!active.messages.length) {
    setEmptyLayoutState(true);
  } else {
    setEmptyLayoutState(false);
    for (const msg of active.messages) {
      createMessageElement(msg, false);
    }
  }
  updateMessageCount();
}

function resizePrompt() {
  el.prompt.style.height = 'auto';
  el.prompt.style.height = `${Math.min(el.prompt.scrollHeight, 160)}px`;
}

function startNewChat() {
  if (state.abortController) return;
  showView('chat');
  const current = getActiveChat();
  if (current.messages.length === 0) {
    if (isMobileViewport()) closeMenu();
    el.prompt.focus();
    return;
  }
  const fresh = createChatObject();
  state.chats.unshift(fresh);
  state.activeChatId = fresh.id;
  renderConversation();
  renderChatList();
  saveState();
  if (isMobileViewport()) closeMenu();
  el.prompt.focus();
}

function openFreshAuthenticatedChat() {
  const fresh = createChatObject();
  state.chats = [fresh];
  state.activeChatId = fresh.id;
  state.sessionTokens = 0;
  state.sessionCostUsd = 0;
  renderConversation();
  renderChatList();
  updateUsageUI();
  saveState();
}

function clearCurrentChat() {
  if (state.abortController) return;
  const current = getActiveChat();
  current.messages = [];
  current.title = 'New chat';
  current.updatedAt = Date.now();
  renderConversation();
  renderChatList();
  saveState();
  if (isMobileViewport()) closeMenu();
  el.prompt.focus();
}

function retryLastUserMessage(errorArticle) {
  if (state.abortController) return;
  const active = getActiveChat();
  if (!active.messages.length) return;
  errorArticle.remove();
  sendConversationTurn(active);
}

function setStreamingUI(isStreaming) {
  el.send.hidden = isStreaming;
  el.send.disabled = isStreaming;
  el.stop.hidden = !isStreaming;
  if (isStreaming) {
    setStatus('streaming', state.responseMode === 'structured' ? 'Structuring…' : 'Streaming…');
  } else {
    setStatus(state.apiConfigured ? 'online' : 'error', state.apiConfigured ? 'Online' : 'API Key Missing');
  }
}

const STREAM_RECONNECT_ATTEMPTS = 2;

function waitForStreamReconnect(attempt) {
  return new Promise((resolve) => window.setTimeout(resolve, 700 * (2 ** attempt)));
}

async function sendConversationTurn(activeChat) {
  const assistantUi = createMessageElement({ role: 'assistant', content: '' }, true);
  const controller = new AbortController();
  state.abortController = controller;
  setStreamingUI(true);

  let streamedText = '';
  let finalStructured = null;
  let finalUsage = null;
  let streamError = null;
  let stoppedByUser = false;

  const requestBody = {
    messages: activeChat.messages.map(({ role, content }) => ({ role, content })),
    system_instruction: el.instructions.value.trim(),
    model: el.modelSelect.value || state.defaultModel,
    temperature: Number(el.temperature.value),
    top_p: Number(el.topP.value),
    max_tokens: Number(el.maxTokens.value),
    history_window: Number(el.historyWindow.value),
    response_mode: state.responseMode,
    enable_live_tools: el.enableLiveTools.checked,
    client_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || '',
    client_city: state.profile.city.trim(),
    user_name: state.profile.name.trim(),
    session_spent_usd: state.sessionCostUsd,
    budget_limit_usd: Number(el.budgetLimit.value),
  };

  for (let attempt = 0; attempt <= STREAM_RECONNECT_ATTEMPTS; attempt += 1) {
    let receivedText = false;
    let shouldReconnect = false;
    try {
      const response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(requestBody),
      signal: controller.signal,
      });

      if (!response.ok || !response.body) {
        let detailMsg = 'Unable to connect to Nexa AI stream.';
        try {
          const errJson = await response.json();
          detailMsg = errJson.detail?.message || errJson.detail || detailMsg;
        } catch {
          // Ignore JSON parse failure.
        }
        const requestError = new Error(detailMsg);
        requestError.retryable = response.status >= 500 || response.status === 429;
        throw requestError;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let receivedDone = false;

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });

        const frames = buffer.split('\n\n');
        buffer = frames.pop() || '';

        for (const frame of frames) {
        if (!frame.trim()) continue;
        let eventType = 'message';
        const dataLines = [];
        for (const line of frame.split('\n')) {
          if (line.startsWith('event:')) {
            eventType = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataLines.push(line.slice(5).trim());
          }
        }
        if (!dataLines.length) continue;
        const payload = JSON.parse(dataLines.join('\n'));

        if (eventType === 'meta') {
          if (payload.response_mode === 'structured') {
            assistantUi.bubble.textContent = 'Generating structured JSON response…';
          } else {
            assistantUi.bubble.textContent = '';
          }
        } else if (eventType === 'tool') {
          if (payload.status === 'running' && !streamedText) {
            const label = String(payload.name || 'live_tool').replaceAll('_', ' ');
            assistantUi.bubble.textContent = `⚡ Fetching ${label}…`;
            scrollToBottom();
          }
        } else if (eventType === 'delta') {
          receivedText = true;
          streamedText += payload.text || '';
          assistantUi.bubble.innerHTML = renderMarkdown(streamedText);
          scrollToBottom();
        } else if (eventType === 'done') {
          receivedDone = true;
          streamedText = payload.answer || streamedText;
          finalStructured = payload.structured || null;
          finalUsage = payload.usage || null;
        } else if (eventType === 'error') {
          const streamEventError = new Error(payload.message || 'Streaming interrupted.');
          streamEventError.retryable = Boolean(payload.retryable);
          throw streamEventError;
        }
      }
    }

      if (!receivedDone && !receivedText) {
        const disconnectedError = new Error('The Gemini stream was interrupted before a response arrived.');
        disconnectedError.retryable = true;
        throw disconnectedError;
      }
      break;
    } catch (error) {
      if (error.name === 'AbortError') {
        stoppedByUser = true;
        break;
      }
      shouldReconnect = Boolean(error.retryable) && !receivedText && attempt < STREAM_RECONNECT_ATTEMPTS;
      if (!shouldReconnect) {
        streamError = error.message || 'Something went wrong. Please try again.';
        break;
      }
      assistantUi.bubble.textContent = `Reconnecting to Gemini… (${attempt + 1}/${STREAM_RECONNECT_ATTEMPTS})`;
      await waitForStreamReconnect(attempt);
    }
  }

  {
    state.abortController = null;
    assistantUi.bubble.classList.remove('typing');
    setStreamingUI(false);
  }

  if (streamError) {
    assistantUi.bubble.classList.add('error-bubble');
    assistantUi.bubble.textContent = streamError;
    const meta = document.createElement('div');
    meta.className = 'message-meta';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'retry-btn';
    retry.textContent = '↻ Retry';
    retry.addEventListener('click', () => retryLastUserMessage(assistantUi.article));
    meta.append(retry);
    assistantUi.body.append(meta);
    setStatus('error', 'Error');
    scrollToBottom();
    return;
  }

  const finalAnswer = streamedText.trim() || (stoppedByUser ? '_Generation stopped by user._' : '');
  if (!finalAnswer) {
    assistantUi.article.remove();
    return;
  }

  if (finalStructured) {
    assistantUi.bubble.innerHTML = renderStructuredCard(finalStructured);
  } else {
    assistantUi.bubble.innerHTML = renderMarkdown(finalAnswer);
  }

  const assistantMsg = {
    role: 'assistant',
    content: finalAnswer,
    structured: finalStructured,
    usage: finalUsage,
  };
  activeChat.messages.push(assistantMsg);
  activeChat.updatedAt = Date.now();

  if (finalUsage) {
    state.sessionTokens += Number(finalUsage.total_tokens || 0);
    state.sessionCostUsd += Number(finalUsage.estimated_cost_usd || 0);
    updateUsageUI();
    renderMessageMeta(assistantUi.body, finalUsage);
  } else if (stoppedByUser) {
    const meta = document.createElement('div');
    meta.className = 'message-meta';
    meta.textContent = 'Stopped early';
    assistantUi.body.append(meta);
  }

  addAssistantActions(assistantUi.article, assistantUi.body, finalAnswer);

  updateMessageCount();
  renderChatList();
  saveState();
  scrollToBottom();
  el.prompt.focus();
}

async function submitPromptText(text) {
  const content = text.trim();
  if (!content || state.abortController) return;
  showView('chat');

  const active = getActiveChat();
  if (active.messages.length === 0) {
    active.title = content.length > 36 ? `${content.slice(0, 36)}…` : content;
  }
  const userMsg = { role: 'user', content };
  active.messages.push(userMsg);
  active.updatedAt = Date.now();

  createMessageElement(userMsg, false);
  updateMessageCount();
  renderChatList();
  saveState();

  el.prompt.value = '';
  resizePrompt();
  await sendConversationTurn(active);
}

async function loadAuthSession() {
  try {
    const res = await fetch('/api/auth/me');
    if (!res.ok) return;
    const data = await res.json();
    if (data.authenticated && data.user) {
      state.authUser = data.user;
      state.profile = {
        name: data.user.name || '',
        role: data.user.role || '',
        city: data.user.city || '',
        color: data.user.color || '#1d4ed8',
      };
      applyProfileUI();
      renderConversation();
      saveState();
    } else {
      state.authUser = null;
      applyProfileUI();
    }
  } catch {
    // Keep guest/local profile if offline.
  }
}

async function loadServerConfig() {
  try {
    const res = await fetch('/api/config');
    if (!res.ok) throw new Error('Config request failed');
    const cfg = await res.json();
    state.models = Array.isArray(cfg.models) ? cfg.models : [];
    state.apiConfigured = Boolean(cfg.apiConfigured ?? cfg.api_configured);

    el.modelSelect.innerHTML = '';
    for (const model of state.models) {
      const option = document.createElement('option');
      option.value = model.id;
      option.textContent = `${model.label} ($${model.input_per_1m}/$${model.output_per_1m} per 1M)`;
      el.modelSelect.append(option);
    }

    const preferred = state.defaultModel || cfg.default_model;
    if ([...el.modelSelect.options].some((o) => o.value === preferred)) {
      el.modelSelect.value = preferred;
    } else if (cfg.default_model) {
      el.modelSelect.value = cfg.default_model;
    }

    if (!localStorage.getItem(STORAGE_KEY) && cfg.default_budget_usd) {
      el.budgetLimit.value = String(cfg.default_budget_usd);
    }

    setStatus(state.apiConfigured ? 'online' : 'error', state.apiConfigured ? 'Online' : 'API Key Missing');
  } catch {
    setStatus('error', 'Server Offline');
  } finally {
    syncSettingOutputs();
    updateUsageUI();
  }
}

document.querySelector('#landing-signin-btn').addEventListener('click', () => showView('login'));
document.querySelector('#landing-signup-btn').addEventListener('click', () => showView('signup'));
document.querySelector('#auth-back-home').addEventListener('click', () => showView('landing'));
document.querySelector('#auth-guest-btn').addEventListener('click', () => showView('chat'));

el.tabLogin.addEventListener('click', () => showView('login'));
el.tabSignup.addEventListener('click', () => showView('signup'));

document.querySelectorAll('.toggle-pw-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    const target = document.getElementById(btn.dataset.target);
    if (!target) return;
    const isPassword = target.type === 'password';
    target.type = isPassword ? 'text' : 'password';
    btn.textContent = isPassword ? 'Hide' : 'Show';
  });
});

el.loginForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  el.authError.hidden = true;
  el.loginSubmitBtn.disabled = true;
  el.loginSubmitBtn.textContent = 'Signing in…';
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        email: el.loginEmail.value.trim(),
        password: el.loginPassword.value,
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(getApiErrorMessage(data, 'Unable to sign in.'));
    state.authUser = data.user;
    state.profile = {
      name: data.user.name || '',
      role: data.user.role || '',
      city: data.user.city || '',
      color: data.user.color || '#1d4ed8',
    };
    el.loginPassword.value = '';
    applyProfileUI();
    openFreshAuthenticatedChat();
    showView('chat');
  } catch (err) {
    el.authError.textContent = err.message || 'Sign in failed.';
    el.authError.hidden = false;
  } finally {
    el.loginSubmitBtn.disabled = false;
    el.loginSubmitBtn.textContent = 'Sign In';
  }
});

el.signupForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  el.authError.hidden = true;
  el.signupSubmitBtn.disabled = true;
  el.signupSubmitBtn.textContent = 'Creating account…';
  try {
    const res = await fetch('/api/auth/signup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: el.signupName.value.trim(),
        email: el.signupEmail.value.trim(),
        password: el.signupPassword.value,
        city: el.signupCity.value.trim(),
      }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(getApiErrorMessage(data, 'Unable to create account.'));
    state.authUser = data.user;
    state.profile = {
      name: data.user.name || '',
      role: data.user.role || '',
      city: data.user.city || '',
      color: data.user.color || '#1d4ed8',
    };
    el.signupPassword.value = '';
    applyProfileUI();
    openFreshAuthenticatedChat();
    showView('chat');
  } catch (err) {
    el.authError.textContent = err.message || 'Sign up failed.';
    el.authError.hidden = false;
  } finally {
    el.signupSubmitBtn.disabled = false;
    el.signupSubmitBtn.textContent = 'Create Account';
  }
});

el.profileSignInBtn.addEventListener('click', () => {
  closeProfileModal();
  showView('login');
});

el.profileLogoutBtn.addEventListener('click', async () => {
  try {
    await fetch('/api/auth/logout', { method: 'POST' });
  } catch {
    // Ignore network error during logout.
  }
  state.authUser = null;
  state.profile = { ...DEFAULT_PROFILE };
  applyProfileUI();
  renderConversation();
  saveState();
  closeProfileModal();
  showView('login');
});

// Landing & Navigation Listeners
document.querySelector('#landing-launch-btn').addEventListener('click', () => showView('chat'));
document.querySelector('#hero-start-chat').addEventListener('click', () => showView('chat'));
document.querySelector('#hero-structured-chat').addEventListener('click', () => {
  state.responseMode = 'structured';
  syncSettingOutputs();
  saveState();
  showView('chat');
});
document.querySelector('#landing-open-settings').addEventListener('click', () => {
  showView('chat');
  openSettingsModal();
});
document.querySelector('#landing-profile-btn').addEventListener('click', openProfileModal);
document.querySelector('#back-to-landing').addEventListener('click', () => showView('landing'));
document.querySelector('#nav-home').addEventListener('click', () => {
  if (isMobileViewport()) closeMenu();
  showView('landing');
});

document.querySelectorAll('[data-landing-prompt]').forEach((btn) => {
  btn.addEventListener('click', () => {
    submitPromptText(btn.dataset.landingPrompt);
  });
});

// Sidebar & Hamburger Menu
el.menuToggle.addEventListener('click', openMenu);
el.sidebarCollapseBtn.addEventListener('click', () => {
  if (isMobileViewport()) {
    closeMenu();
  } else {
    el.chatView.classList.toggle('sidebar-collapsed');
  }
});
el.menuBackdrop.addEventListener('click', closeMenu);

el.toggleSearchBtn.addEventListener('click', () => {
  el.chatSearchBox.hidden = !el.chatSearchBox.hidden;
  if (!el.chatSearchBox.hidden) {
    el.chatSearchInput.focus();
  } else {
    state.searchQuery = '';
    el.chatSearchInput.value = '';
    renderChatList();
  }
});

el.chatSearchInput.addEventListener('input', (e) => {
  state.searchQuery = e.target.value;
  renderChatList();
});

// Modals (Settings & Profile)
document.querySelector('#open-settings-btn').addEventListener('click', openSettingsModal);
document.querySelector('#topbar-model-btn').addEventListener('click', openSettingsModal);
document.querySelector('#close-settings-btn').addEventListener('click', closeSettingsModal);
document.querySelector('#settings-done-btn').addEventListener('click', closeSettingsModal);
el.settingsModal.addEventListener('click', (e) => {
  if (e.target === el.settingsModal) closeSettingsModal();
});

document.querySelector('#open-profile-btn').addEventListener('click', openProfileModal);
document.querySelector('#close-profile-btn').addEventListener('click', closeProfileModal);
el.profileModal.addEventListener('click', (e) => {
  if (e.target === el.profileModal) closeProfileModal();
});

document.querySelectorAll('#avatar-colors .swatch').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#avatar-colors .swatch').forEach((s) => s.classList.remove('active'));
    btn.classList.add('active');
    updateProfileModalPreview();
  });
});

[el.profileName, el.profileRole, el.profileCity].forEach((inp) => {
  inp.addEventListener('input', updateProfileModalPreview);
});

el.profileForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const activeSwatch = document.querySelector('#avatar-colors .swatch.active');
  state.profile = {
    name: el.profileName.value.trim(),
    role: el.profileRole.value.trim(),
    city: el.profileCity.value.trim(),
    color: activeSwatch ? activeSwatch.dataset.color : DEFAULT_PROFILE.color,
  };
  if (state.authUser) {
    try {
      const res = await fetch('/api/auth/profile', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(state.profile),
      });
      if (res.ok) {
        const data = await res.json();
        state.authUser = data.user;
      }
    } catch {
      // Keep local update if server unreachable.
    }
  }
  applyProfileUI();
  renderConversation();
  saveState();
  closeProfileModal();
});

document.querySelector('#profile-reset-btn').addEventListener('click', () => {
  state.profile = { ...DEFAULT_PROFILE };
  document.querySelectorAll('#avatar-colors .swatch').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.color === DEFAULT_PROFILE.color);
  });
  applyProfileUI();
  renderConversation();
  saveState();
});

// Composer "+" Menu & Inline Mode Toggle & Voice Input
el.plusBtn.addEventListener('click', (e) => {
  e.stopPropagation();
  el.plusMenu.hidden = !el.plusMenu.hidden;
});

document.querySelector('#plus-live-tools').addEventListener('click', () => {
  el.enableLiveTools.checked = !el.enableLiveTools.checked;
  syncSettingOutputs();
  saveState();
  el.plusMenu.hidden = true;
});

document.querySelector('#plus-open-settings').addEventListener('click', openSettingsModal);
document.querySelector('#plus-open-profile').addEventListener('click', openProfileModal);

document.addEventListener('click', (e) => {
  if (!el.plusMenu.hidden && !el.plusMenu.contains(e.target) && e.target !== el.plusBtn) {
    el.plusMenu.hidden = true;
  }
});

el.inlineModeToggle.addEventListener('click', () => {
  state.responseMode = state.responseMode === 'structured' ? 'conversational' : 'structured';
  syncSettingOutputs();
  saveState();
});

el.micBtn.addEventListener('click', () => {
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRec) {
    el.prompt.placeholder = 'Voice input unavailable in this browser — type your message...';
    el.prompt.focus();
    return;
  }
  if (state.recognition) {
    state.recognition.stop();
    return;
  }
  const recognition = new SpeechRec();
  recognition.lang = 'en-US';
  recognition.interimResults = true;
  state.recognition = recognition;
  el.micBtn.classList.add('listening');

  recognition.onresult = (event) => {
    const transcript = [...event.results].map((r) => r[0].transcript).join('');
    el.prompt.value = transcript;
    resizePrompt();
  };
  recognition.onend = () => {
    state.recognition = null;
    el.micBtn.classList.remove('listening');
    el.prompt.focus();
  };
  recognition.onerror = () => {
    state.recognition = null;
    el.micBtn.classList.remove('listening');
  };
  recognition.start();
});

// Chat & Settings Listeners
el.form.addEventListener('submit', (event) => {
  event.preventDefault();
  submitPromptText(el.prompt.value);
});

el.stop.addEventListener('click', () => {
  if (state.abortController) {
    state.abortController.abort();
  }
});

el.prompt.addEventListener('input', resizePrompt);
el.prompt.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    el.form.requestSubmit();
  }
});

document.addEventListener('keydown', (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault();
    startNewChat();
  } else if (event.key === 'Escape') {
    if (!el.plusMenu.hidden) el.plusMenu.hidden = true;
    else if (!el.settingsModal.hidden) closeSettingsModal();
    else if (!el.profileModal.hidden) closeProfileModal();
    else if (el.menuDrawer.classList.contains('open')) closeMenu();
  }
});

function getRouteViewFromPath(pathname) {
  if (pathname === '/chat') return 'chat';
  if (pathname === '/login') return 'login';
  if (pathname === '/signup') return 'signup';
  return 'landing';
}

window.addEventListener('popstate', () => {
  showView(getRouteViewFromPath(window.location.pathname), false);
});

document.querySelector('#new-chat').addEventListener('click', startNewChat);
document.querySelector('#sidebar-clear-chat').addEventListener('click', clearCurrentChat);
document.querySelector('#clear-chat').addEventListener('click', clearCurrentChat);
document.querySelector('#clear-all-chats').addEventListener('click', () => {
  if (state.abortController) return;
  state.chats = [createChatObject()];
  state.activeChatId = state.chats[0].id;
  renderConversation();
  renderChatList();
  saveState();
});

document.querySelector('#reset-usage').addEventListener('click', () => {
  state.sessionTokens = 0;
  state.sessionCostUsd = 0;
  updateUsageUI();
  saveState();
});

document.querySelectorAll('.mode-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    state.responseMode = btn.dataset.mode;
    syncSettingOutputs();
    saveState();
  });
});

[el.modelSelect, el.enableLiveTools, el.instructions, el.temperature, el.topP, el.maxTokens, el.historyWindow, el.budgetLimit].forEach((input) => {
  input.addEventListener('input', () => {
    syncSettingOutputs();
    updateUsageUI();
    saveState();
  });
});

document.querySelectorAll('[data-prompt]').forEach((btn) => {
  btn.addEventListener('click', () => {
    submitPromptText(btn.dataset.prompt);
  });
});

el.chat.addEventListener('click', async (event) => {
  const copyBtn = event.target.closest('.copy-code');
  if (copyBtn) {
    const code = copyBtn.closest('.code-block')?.querySelector('code')?.textContent || '';
    try {
      await navigator.clipboard.writeText(code);
      copyBtn.textContent = 'Copied';
      setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1400);
    } catch {
      copyBtn.textContent = 'Failed';
    }
    return;
  }

  const followupBtn = event.target.closest('[data-followup]');
  if (followupBtn) {
    submitPromptText(followupBtn.dataset.followup);
  }
});

el.chat.addEventListener('scroll', updateJumpToLatest, { passive: true });
el.jumpToLatest.addEventListener('click', scrollToBottom);

// Boot
loadState();
applyProfileUI();
renderConversation();
renderChatList();
syncSettingOutputs();
updateUsageUI();
loadServerConfig();
loadAuthSession();
showView(getRouteViewFromPath(window.location.pathname), false);
