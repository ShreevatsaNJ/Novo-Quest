/**
 * NovaQuest — UI talks to FastAPI. Easiest: run `python nova.py` in Backend and open http://localhost:8000/
 */
(function () {
  const SESSION_KEY = 'novaquest_session';

  /** Base URL for API (no trailing slash). Empty = same host as the page (correct when served by nova.py). */
  function getApiBase() {
    const meta = document.querySelector('meta[name="novaquest-api-base"]');
    const fromMeta = meta && meta.getAttribute('content') != null ? meta.getAttribute('content').trim() : '';
    if (fromMeta) return fromMeta.replace(/\/$/, '');

    const { protocol, hostname, port } = window.location;
    if (protocol === 'file:') return 'http://127.0.0.1:8000';
    const isLocal = hostname === 'localhost' || hostname === '127.0.0.1';
    if (isLocal && port && port !== '8000') return 'http://127.0.0.1:8000';
    return '';
  }

  function toast(msg) {
    const stack = document.getElementById('toasts');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = 'toast';
    el.textContent = msg;
    stack.appendChild(el);
    requestAnimationFrame(() => el.classList.add('toast-visible'));
    setTimeout(() => {
      el.classList.remove('toast-visible');
      setTimeout(() => el.remove(), 300);
    }, 3200);
  }

  function escapeHtml(s) {
    const d = document.createElement('div');
    d.textContent = s == null ? '' : String(s);
    return d.innerHTML;
  }

  async function callBackend(endpoint, body = null) {
    try {
      const options = {
        method: body ? 'POST' : 'GET',
        headers: { 'Content-Type': 'application/json' },
      };
      if (body) options.body = JSON.stringify(body);
      const base = getApiBase();
      const response = await fetch(`${base}/api/${endpoint}`, options);
      let data = {};
      try {
        data = await response.json();
      } catch (_) {
        data = {};
      }
      if (!response.ok) {
        let msg = 'Request failed';
        if (typeof data.detail === 'string') msg = data.detail;
        else if (Array.isArray(data.detail)) {
          msg = data.detail.map((e) => e.msg || JSON.stringify(e)).join('; ');
        } else if (data.message) msg = data.message;
        toast(msg);
        return null;
      }
      return data;
    } catch (e) {
      console.error(e);
      toast(
        'Could not reach the API. Start the server: cd Backend → python nova.py. ' +
          'Then open http://localhost:8000/ (or keep the backend running if you use Live Server).'
      );
      return null;
    }
  }

  function getSession() {
    try {
      const raw = sessionStorage.getItem(SESSION_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }

  function setSession(data) {
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(data));
  }

  function clearSession() {
    sessionStorage.removeItem(SESSION_KEY);
  }

  function applySessionToHeader(u) {
    if (!u || typeof u !== 'object') return;
    const nameEl = document.querySelector('.profile-copy span');
    const levelEl = document.querySelector('.profile-copy small');
    const av = document.querySelector('.profile .avatar');
    const uid = typeof u.user_id === 'string' ? u.user_id : '';
    const fromEmail = uid.includes('@') ? uid.split('@')[0] : uid;
    const label = (u.display_name && String(u.display_name).trim()) || fromEmail || 'Learner';
    if (nameEl) nameEl.textContent = label;
    if (levelEl) levelEl.textContent = 'Level ' + (u.level ?? 1);
    if (av) {
      const initials = label
        .split(/\s+/)
        .filter(Boolean)
        .slice(0, 2)
        .map((w) => w[0])
        .join('')
        .toUpperCase();
      av.textContent = initials || 'NQ';
    }
  }

  function showAuth() {
    const auth = document.getElementById('auth');
    const app = document.getElementById('app');
    if (auth) auth.hidden = false;
    if (app) app.hidden = true;
  }

  function showApp() {
    const auth = document.getElementById('auth');
    const app = document.getElementById('app');
    if (auth) auth.hidden = true;
    if (app) app.hidden = false;
  }

  function switchAuthPanel(panelId) {
    document.querySelectorAll('.auth-panel').forEach((p) => {
      const on = p.id === panelId;
      p.hidden = !on;
      p.classList.toggle('active-auth-panel', on);
    });
    document.querySelectorAll('.auth-error').forEach((e) => {
      e.textContent = '';
    });
  }

  function showSection(sectionId) {
    document.querySelectorAll('.app-section').forEach((sec) => {
      const on = sec.id === sectionId;
      sec.hidden = !on;
      sec.classList.toggle('active-section', on);
    });
    document.querySelectorAll('.nav-item').forEach((btn) => {
      const on = btn.dataset.section === sectionId;
      btn.classList.toggle('active', on);
    });
    const navBtn = document.querySelector(`.nav-item[data-section="${sectionId}"]`);
    const kicker = document.getElementById('section-kicker');
    if (kicker && navBtn && navBtn.dataset.title) kicker.textContent = navBtn.dataset.title;
  }

  // ---------- Boot ----------
  const existing = getSession();
  if (existing && existing.user_id) {
    showApp();
    applySessionToHeader(existing);
  } else {
    showAuth();
  }

  document.getElementById('continue-guest')?.addEventListener('click', () => {
    const guest = {
      user_id: 'guest@novaquest.local',
      display_name: 'Guest',
      level: 1,
      experience_points: 0,
      rank_title: 'Initiate',
      strong_topics: ['Algorithms', 'Reading'],
      weak_topics: ['Physics', 'Calculus'],
    };
    setSession(guest);
    applySessionToHeader(guest);
    showApp();
    showSection('dashboard-section');
    toast('Guest mode: sign in anytime for duo matchmaking and saved progress.');
  });

  document.querySelectorAll('[data-auth-switch]').forEach((btn) => {
    btn.addEventListener('click', () => switchAuthPanel(btn.getAttribute('data-auth-switch')));
  });

  document.querySelectorAll('[data-auth-entry]').forEach((btn) => {
    btn.addEventListener('click', () => showAuth());
  });

  document.querySelectorAll('[data-forgot-password]').forEach((el) => {
    el.addEventListener('click', (e) => {
      e.preventDefault();
      toast('Password reset is not enabled in this demo.');
    });
  });

  document.getElementById('logout-button')?.addEventListener('click', () => {
    clearSession();
    showAuth();
    toast('Logged out.');
  });

  const loginForm = document.getElementById('login-form');
  if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = document.getElementById('login-error');
      const email = document.getElementById('login-email')?.value.trim() || '';
      const password = document.getElementById('login-password')?.value || '';
      if (err) err.textContent = '';
      const data = await callBackend('auth/login', { email, password });
      if (!data) return;
      setSession(data);
      applySessionToHeader(data);
      showApp();
      showSection('dashboard-section');
      toast('Welcome back!');
    });
  }

  const signupForm = document.getElementById('signup-form');
  if (signupForm) {
    signupForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = document.getElementById('signup-error');
      const name = document.getElementById('signup-name')?.value.trim() || '';
      const email = document.getElementById('signup-email')?.value.trim() || '';
      const password = document.getElementById('signup-password')?.value || '';
      const confirm = document.getElementById('signup-confirm-password')?.value || '';
      if (err) err.textContent = '';
      if (password !== confirm) {
        if (err) err.textContent = 'Passwords do not match.';
        return;
      }
      const data = await callBackend('auth/signup', { name, email, password });
      if (!data) return;
      setSession(data);
      applySessionToHeader(data);
      showApp();
      showSection('dashboard-section');
      toast('Account created. You are signed in.');
    });
  }

  document.querySelectorAll('.nav-item[data-section]').forEach((btn) => {
    btn.addEventListener('click', () => showSection(btn.dataset.section));
  });

  document.querySelectorAll('[data-open-section]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const id = btn.getAttribute('data-open-section');
      if (id) showSection(id);
    });
  });

  // ---------- Lore ----------
  document.getElementById('explain-button')?.addEventListener('click', async () => {
    const hobby = document.getElementById('interest-select')?.value || 'learning';
    const concept = document.getElementById('topic-input')?.value.trim() || 'your topic';
    const out = document.getElementById('lore-output');
    if (!out) return;
    out.innerHTML = '<p class="muted small">Generating…</p>';
    const result = await callBackend('lore/translate', { concept, hobby });
    if (!result) {
      out.textContent = 'Something went wrong. Try again.';
      return;
    }
    const parts = [];
    parts.push(`<p class="muted small">${escapeHtml(hobby)} · NovaQuest</p>`);
    if (result.metaphor) parts.push(`<p><strong>Metaphor:</strong> ${escapeHtml(result.metaphor)}</p>`);
    if (result.explanation) {
      const expl = escapeHtml(result.explanation).replace(/\n/g, '<br>');
      parts.push(`<p class="muted"><strong>Explanation:</strong><br>${expl}</p>`);
    }
    if (Array.isArray(result.key_points) && result.key_points.length) {
      parts.push(`<p><strong>Key points</strong></p>`);
      parts.push(
        `<ul>${result.key_points.map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul>`
      );
    }
    if (result.example) {
      parts.push(`<p><strong>Example:</strong> ${escapeHtml(result.example)}</p>`);
    }
    if (Array.isArray(result.common_misconceptions) && result.common_misconceptions.length) {
      parts.push(`<p><strong>Common misconceptions</strong></p>`);
      parts.push(
        `<ul>${result.common_misconceptions.map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul>`
      );
    }
    if (Array.isArray(result.quick_check) && result.quick_check.length) {
      parts.push(`<p><strong>Quick check</strong></p>`);
      parts.push(
        `<ul>${result.quick_check.map((x) => `<li>${escapeHtml(x)}</li>`).join('')}</ul>`
      );
    }
    out.innerHTML = parts.join('');
  });

  // ---------- Boss battle (topic first, then Socratic exchange) ----------
  let bossHp = 100;
  let bossTopic = '';
  let bossDuelStarted = false;
  let bossChatHistory = [];

  const bossTopicInput = document.getElementById('boss-topic');
  const bossStartDuelBtn = document.getElementById('boss-start-duel');
  const bossChangeTopicBtn = document.getElementById('boss-change-topic');
  const bossQuestionEl = document.getElementById('boss-question');
  const bossFeedbackEl = document.getElementById('boss-feedback');
  const bossAnswerInput = document.getElementById('boss-answer');
  const bossSubmitBtn = document.getElementById('boss-submit');

  function setBossArgUiEnabled(on) {
    if (bossAnswerInput) {
      bossAnswerInput.disabled = !on;
      bossAnswerInput.setAttribute('aria-disabled', on ? 'false' : 'true');
      // Some browsers/extensions can behave oddly if only the property is changed;
      // keep the attribute in sync.
      if (on) bossAnswerInput.removeAttribute('disabled');
      else bossAnswerInput.setAttribute('disabled', 'disabled');
    }
    if (bossSubmitBtn) {
      bossSubmitBtn.disabled = !on;
      if (on) bossSubmitBtn.removeAttribute('disabled');
      else bossSubmitBtn.setAttribute('disabled', 'disabled');
    }
  }

  function updateBossHealth() {
    const bar = document.getElementById('boss-health-bar');
    const val = document.getElementById('boss-health-value');
    if (bar) bar.style.width = bossHp + '%';
    if (val) val.textContent = Math.max(0, Math.round(bossHp)) + '%';
  }

  const chatWindow = document.querySelector('.chat-window');

  function appendBossChat(text, isBoss) {
    if (!chatWindow) return;
    const div = document.createElement('div');
    div.className = `chat-bubble ${isBoss ? 'question' : 'answer'}`;
    div.textContent = text;
    chatWindow.appendChild(div);
    chatWindow.scrollTop = chatWindow.scrollHeight;
  }

  function resetBossBattleUi() {
    bossTopic = '';
    bossDuelStarted = false;
    bossChatHistory = [];
    if (bossTopicInput) {
      bossTopicInput.value = '';
      bossTopicInput.disabled = false;
    }
    if (bossStartDuelBtn) bossStartDuelBtn.hidden = false;
    if (bossChangeTopicBtn) bossChangeTopicBtn.hidden = true;
    
    if (chatWindow) {
      chatWindow.innerHTML = '';
      appendBossChat('Pick a topic above. The Boss will argue with you Socratically on that subject.', true);
    }
    if (bossAnswerInput) bossAnswerInput.value = '';
    bossHp = 100;
    updateBossHealth();
    setBossArgUiEnabled(false);
  }

  // Ensure the UI starts in a consistent "topic-first" state.
  resetBossBattleUi();

  bossStartDuelBtn?.addEventListener('click', () => {
    const t = bossTopicInput?.value.trim() || '';
    if (!t) {
      toast('Enter a topic to debate first.');
      return;
    }
    bossTopic = t;
    bossDuelStarted = true;
    if (bossTopicInput) bossTopicInput.disabled = true;
    if (bossStartDuelBtn) bossStartDuelBtn.hidden = true;
    if (bossChangeTopicBtn) bossChangeTopicBtn.hidden = false;
    
    if (chatWindow) {
      chatWindow.innerHTML = '';
      appendBossChat(`Topic: “${bossTopic}”. What is your opening claim? Say what you believe and at least one reason.`, true);
    }
    setBossArgUiEnabled(true);
    bossAnswerInput?.focus();
  });

  bossTopicInput?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      bossStartDuelBtn?.click();
    }
  });

  bossChangeTopicBtn?.addEventListener('click', () => {
    resetBossBattleUi();
    toast('Pick a new topic to start over.');
  });

  async function submitBossAnswer() {
    if (!bossDuelStarted || !bossTopic) {
      toast('Enter a topic and tap Start duel first.');
      return;
    }
    const input = bossAnswerInput;
    const arg = input?.value.trim() || '';
    if (!arg) {
      toast('Write an answer first.');
      return;
    }
    
    appendBossChat(arg, false);
    if (input) input.value = '';
    
    setBossArgUiEnabled(false);
    
    const thinkingBubble = document.createElement('div');
    thinkingBubble.className = 'chat-bubble question';
    thinkingBubble.textContent = 'Boss is thinking…';
    if (chatWindow) {
        chatWindow.appendChild(thinkingBubble);
        chatWindow.scrollTop = chatWindow.scrollHeight;
    }

    const sess = getSession();
    const userId = sess?.user_id || 'guest@novaquest.local';
    try {
      const result = await callBackend('socratic/battle', {
        user_id: userId,
        boss_id: 'oracle_boss',
        topic: bossTopic,
        argument: arg,
        history: bossChatHistory
      });
      
      if (chatWindow && thinkingBubble.parentNode) {
          chatWindow.removeChild(thinkingBubble);
      }
      
      bossChatHistory.push({ role: 'user', text: arg });

      if (!result) return;

      appendBossChat(result.boss_rebuttal, true);
      bossChatHistory.push({ role: 'boss', text: result.boss_rebuttal });

      const dmg = result.boss_health_impact;
      if (typeof dmg === 'number') bossHp = Math.max(0, Math.min(100, bossHp + dmg));
      updateBossHealth();

      if (result.is_defeated) {
        toast('Boss defeated! +' + result.xp_gained + ' XP');
        bossHp = 100;
        updateBossHealth();
        appendBossChat(`Round won on “${bossTopic}”. Keep refining your position — answer the Boss’s latest point.`, true);
      }

      if (sess && typeof result.current_level === 'number') {
        sess.level = result.current_level;
        sess.experience_points = result.total_xp;
        sess.rank_title = result.rank_title;
        setSession(sess);
        applySessionToHeader(sess);
      }
    } finally {
      if (chatWindow && thinkingBubble.parentNode) {
          chatWindow.removeChild(thinkingBubble);
      }
      setBossArgUiEnabled(true);
      bossAnswerInput?.focus();
    }
  }

  document.getElementById('boss-submit')?.addEventListener('click', submitBossAnswer);
  document.getElementById('boss-answer')?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      submitBossAnswer();
    }
  });

  // ---------- Micro-quests ----------
  function bindTaskProgress() {
    const tasks = document.querySelectorAll('.quest-task');
    const bar = document.getElementById('task-progress-bar');
    const val = document.getElementById('task-progress-value');
    const update = () => {
      const n = tasks.length;
      const done = [...tasks].filter((t) => t.checked).length;
      const pct = n ? Math.round((done / n) * 100) : 0;
      if (bar) bar.style.width = pct + '%';
      if (val) val.textContent = pct + '%';
    };
    tasks.forEach((t) => t.addEventListener('change', update));
    update();
  }
  bindTaskProgress();

  document.getElementById('micro-generate')?.addEventListener('click', async () => {
    const topicEl = document.getElementById('micro-topic');
    const topic = topicEl?.value.trim() || 'focused study session';
    const list = document.querySelector('.task-list');
    if (!list) return;
    list.innerHTML = '<p class="muted small">Generating steps…</p>';
    const result = await callBackend('neuro-adaptive/breakdown', {
      task_description: topic,
      complexity: 6,
    });
    if (!result || !result.quests || !result.quests.length) {
      list.innerHTML =
        '<label><input class="quest-task" type="checkbox"> Define the key idea</label>' +
        '<label><input class="quest-task" type="checkbox"> Review one example</label>';
      bindTaskProgress();
      return;
    }
    list.innerHTML = result.quests
      .map(
        (q) =>
          `<label>
            <input class="quest-task" type="checkbox">
            <span>
              <strong>${escapeHtml(q.title || 'Step')}</strong><br>
              <span class="muted small">${escapeHtml(q.description || '')}</span>
            </span>
          </label>`
      )
      .join('');
    bindTaskProgress();
    if (result.quests[0]?.id === 'mq_error') {
      toast('API Rate Limit Exceeded. Please try again soon.');
    } else {
      toast('Steps updated. Break every ' + (result.suggested_break_intervals || 25) + ' min if needed.');
    }
  });

  // ---------- Duo ----------
  async function startOrRenderDuoSession(grid, sess, state) {
    const game = document.createElement('article');
    game.className = 'card';
    game.id = `duo-session-${state.session_id}`;
    grid.insertBefore(game, grid.firstChild);

    function render(s) {
      const q = s.current_question;
      const youAreA = s.user_a_id === sess.user_id;
      const youLabel = 'You';
      const otherId = youAreA ? s.user_b_id : s.user_a_id;
      const otherLabel = otherId;

      const yourScore = youAreA ? s.score_a : s.score_b;
      const otherScore = youAreA ? s.score_b : s.score_a;

      const opts = q?.options || [];
      game.innerHTML = `
        <div class="card-header">
          <div>
            <p class="eyebrow">Duo Session</p>
            <h3>${escapeHtml(s.shared_mission || 'Duo Quest')}</h3>
          </div>
          <span class="pill">${s.status === 'active' ? `Round ${q ? escapeHtml(String(q.round)) : '—'}` : 'Completed'}</span>
        </div>
        <p class="muted small">Teach: ${escapeHtml(s.teaching_topic)} · Learn: ${escapeHtml(s.learning_topic)}</p>
        <div class="stats-grid" style="grid-template-columns: repeat(2, minmax(0,1fr)); margin-top: 12px;">
          <article class="card stat-card" style="padding: 14px;">
            <span>${escapeHtml(youLabel)} points</span>
            <strong>${escapeHtml(String(yourScore))}</strong>
          </article>
          <article class="card stat-card" style="padding: 14px;">
            <span>${escapeHtml(otherLabel)} points</span>
            <strong>${escapeHtml(String(otherScore))}</strong>
          </article>
        </div>
        <div style="margin-top: 14px;">
          <p><strong>${q ? escapeHtml(q.question) : escapeHtml(s.status === 'completed' ? 'Session completed.' : 'Waiting…')}</strong></p>
          ${s.last_feedback ? `<p class="muted small">${escapeHtml(s.last_feedback)}</p>` : ''}
          <div class="task-list" style="margin-top: 10px;">
            ${opts
              .map(
                (o) => `<label><input type="radio" name="duo-opt-${s.session_id}" value="${escapeHtml(o)}"> ${escapeHtml(o)}</label>`
              )
              .join('')}
          </div>
          <div class="input-row" style="margin-top: 12px;">
            <button class="primary-button" type="button" id="duo-submit-${s.session_id}" ${
              s.status !== 'active' ? 'disabled' : ''
            }>Submit answer</button>
            <button class="secondary-button" type="button" id="duo-refresh-${s.session_id}">Refresh</button>
          </div>
          <p class="muted small" style="margin-top: 10px;">Session id: <code>${escapeHtml(s.session_id)}</code></p>
        </div>
      `;

      game.querySelector(`#duo-submit-${s.session_id}`)?.addEventListener('click', async () => {
        if (s.status !== 'active') return;
        const picked = game.querySelector(`input[name="duo-opt-${s.session_id}"]:checked`);
        const selected = picked ? picked.value : '';
        if (!selected) {
          toast('Pick an option first.');
          return;
        }
        const next = await callBackend(`duo-quest/session/${s.session_id}/answer`, {
          user_id: sess.user_id,
          selected_option: selected,
        });
        if (next) render(next);
      });

      game.querySelector(`#duo-refresh-${s.session_id}`)?.addEventListener('click', async () => {
        const fresh = await callBackend(`duo-quest/session/${s.session_id}`, null);
        if (fresh) render(fresh);
      });
    }

    render(state);
  }

  document.getElementById('duo-find-match')?.addEventListener('click', async () => {
    const grid = document.getElementById('duo-user-grid');
    if (!grid) return;
    const sess = getSession();
    if (!sess?.user_id) {
      toast('Sign in first so matchmaking can use your profile.');
      return;
    }
    const strong = sess.strong_topics && sess.strong_topics.length ? sess.strong_topics : ['Algorithms', 'Reading'];
    const weak = sess.weak_topics && sess.weak_topics.length ? sess.weak_topics : ['Physics', 'Calculus'];
    const result = await callBackend('duo-quest/match', {
      user_id: sess.user_id,
      strong_topics: strong,
      weak_topics: weak,
      current_availability: true,
      cognitive_state: 'focused',
    });
    if (!result) return;

    const card = document.createElement('article');
    card.className = 'card user-card';
    const initial = (result.matched_user_id || '?').slice(0, 2).toUpperCase();
    card.innerHTML =
      `<div class="user-card-top">
        <div class="avatar">${escapeHtml(initial)}</div>
        <div>
          <h3>${escapeHtml(result.matched_user_id)}</h3>
          <p>${escapeHtml(result.shared_mission)}</p>
          <p class="muted small">Teach: ${escapeHtml(result.teaching_topic)} · Learn: ${escapeHtml(result.learning_topic)}</p>
        </div>
        <span class="pill">${escapeHtml(String(result.match_score))}%</span>
      </div>
      <button class="secondary-button duo-invite" type="button">Invite</button>`;
    grid.insertBefore(card, grid.firstChild);
    card.querySelector('.duo-invite')?.addEventListener('click', () => {
      (async () => {
        const created = await callBackend('duo-quest/session/create', {
          user_a_id: sess.user_id,
          user_b_id: result.matched_user_id,
          shared_mission: result.shared_mission,
          teaching_topic: result.teaching_topic,
          learning_topic: result.learning_topic,
        });
        if (!created) return;
        await startOrRenderDuoSession(grid, sess, created);
        try {
          await navigator.clipboard.writeText(created.session_id);
          toast('Session created. Session id copied — send it to your friend so they can Join.');
        } catch {
          toast('Session created. Send this session id to your friend so they can Join: ' + created.session_id);
        }
      })();
    });
    toast('Match found!');
  });

  document.getElementById('duo-join')?.addEventListener('click', async () => {
    const grid = document.getElementById('duo-user-grid');
    const sess = getSession();
    const input = document.getElementById('duo-session-id');
    if (!grid || !sess?.user_id) {
      toast('Sign in first, then join a session.');
      return;
    }
    const sessionId = input?.value.trim() || '';
    if (!sessionId) {
      toast('Paste a session id first.');
      return;
    }
    const joined = await callBackend(`duo-quest/session/${sessionId}/join`, { user_id: sess.user_id });
    if (!joined) return;
    await startOrRenderDuoSession(grid, sess, joined);
    toast('Joined the session. Refresh until both players have joined.');
  });

  document.getElementById('duo-challenge-friend')?.addEventListener('click', async () => {
    const grid = document.getElementById('duo-user-grid');
    const sess = getSession();
    const input = document.getElementById('duo-friend-id');
    if (!grid || !sess?.user_id) {
      toast('Sign in first to challenge a friend.');
      return;
    }
    const friendId = input?.value.trim() || '';
    if (!friendId) {
      toast('Enter a friend\'s email first.');
      return;
    }
    if (friendId.toLowerCase() === sess.user_id.toLowerCase()) {
      toast('You cannot challenge yourself.');
      return;
    }
    const created = await callBackend('duo-quest/session/create', {
      user_a_id: sess.user_id,
      user_b_id: friendId,
      shared_mission: 'Friendly Duel',
      teaching_topic: sess.strong_topics && sess.strong_topics.length ? sess.strong_topics[0] : 'General Knowledge',
      learning_topic: sess.weak_topics && sess.weak_topics.length ? sess.weak_topics[0] : 'Advanced Topics',
    });
    if (!created) return;
    await startOrRenderDuoSession(grid, sess, created);
    try {
      await navigator.clipboard.writeText(created.session_id);
      toast('Session created. Session id copied — send it to your friend so they can Join.');
    } catch {
      toast('Session created. Send this session id to your friend: ' + created.session_id);
    }
    input.value = '';
  });
})();
