/**
 * Modular Interactive Multi-Session PTY Terminal & Command Audit UI.
 * Status taxonomy: running | finished | failed | stopped_by_user | lost
 * Uses only existing endpoints:
 *   GET/POST /api/workspace/pty/sessions
 *   GET /api/workspace/pty/<id>/stream
 *   POST /api/workspace/pty/<id>/input
 *   POST /api/workspace/pty/<id>/resize
 *   DELETE /api/workspace/pty/<id>
 *   GET /api/workspace/terminal
 *   POST /api/workspace/terminal/<id>/stop
 */
(function () {
  const MAX_PERSISTED_SESSIONS = 10;
  const MAX_TAIL_CHARS = 12000;

  function getState() {
    return window.wsState;
  }

  function esc(val) {
    return (window.AI_TEAM && window.AI_TEAM.escapeHtml) ? window.AI_TEAM.escapeHtml(val) : String(val || '');
  }

  function statusBadge(status, labelOverride) {
    if (window.AI_TEAM && window.AI_TEAM.renderStatusBadge) {
      return window.AI_TEAM.renderStatusBadge(status, labelOverride);
    }
    return `<span class="badge badge-neutral">${esc(labelOverride || status)}</span>`;
  }

  function getStoredPtySessionKey(project) {
    return `ai_team_pty_sid_${project}`;
  }

  function getRegistryStorageKey(project) {
    return `ai_team_pty_registry_${project}`;
  }

  function loadPersistedRecords(project) {
    try {
      const raw = localStorage.getItem(getRegistryStorageKey(project));
      const list = raw ? JSON.parse(raw) : [];
      return Array.isArray(list) ? list : [];
    } catch {
      return [];
    }
  }

  function savePersistedRecords(project, records) {
    try {
      const trimmed = (records || []).slice(0, MAX_PERSISTED_SESSIONS).map(r => ({
        session_id: String(r.session_id),
        project: r.project || project,
        status: r.status || 'lost',
        exit_code: r.exit_code !== undefined ? r.exit_code : null,
        started_by: r.started_by || 'Owner (Browser PTY)',
        agent_id: r.agent_id || null,
        task_id: r.task_id || null,
        created_at: r.created_at || '',
        tail: typeof r.tail === 'string' ? r.tail.slice(-MAX_TAIL_CHARS) : ''
      }));
      localStorage.setItem(getRegistryStorageKey(project), JSON.stringify(trimmed));
    } catch {}
  }

  function ensureTermState() {
    const s = getState();
    if (!s) return null;
    if (!Array.isArray(s.ptySessionRecords)) s.ptySessionRecords = [];
    if (typeof s.terminalFullscreen !== 'boolean') s.terminalFullscreen = false;
    return s;
  }

  function getActiveSessionRecord() {
    const s = ensureTermState();
    if (!s || !s.ptySessionId) return null;
    return s.ptySessionRecords.find(r => String(r.session_id) === String(s.ptySessionId)) || null;
  }

  function syncActiveTailToStorage() {
    const s = ensureTermState();
    const rec = getActiveSessionRecord();
    if (!s || !rec) return;
    rec.tail = (s.ptyOutputHistory || '').slice(-MAX_TAIL_CHARS);
    savePersistedRecords(s.project, s.ptySessionRecords);
  }

  function renderPtyStatusHeader(record) {
    const s = ensureTermState();
    const badgeHost = document.getElementById('ptyStatusBadgeHost');
    const exitEl = document.getElementById('ptyExitCodeBadge');
    const metaEl = document.getElementById('ptyMetaBar');
    if (!s) return;

    if (!record) {
      if (badgeHost) badgeHost.innerHTML = statusBadge('idle', 'Idle');
      if (exitEl) exitEl.textContent = 'Exit: —';
      if (metaEl) {
        metaEl.innerHTML = `
          <span class="badge badge-neutral font-mono">Project: ${esc(s.project)}</span>
          <span class="badge badge-warning font-mono">Agent/Task PTY Tagging: Backend Pending</span>
        `;
      }
      return;
    }

    if (badgeHost) badgeHost.innerHTML = statusBadge(record.status);
    if (exitEl) {
      if (record.status === 'running') exitEl.textContent = 'Exit: active';
      else if (record.exit_code !== null && record.exit_code !== undefined) exitEl.textContent = `Exit: ${record.exit_code}`;
      else if (record.status === 'stopped_by_user') exitEl.textContent = 'Exit: terminated';
      else if (record.status === 'lost') exitEl.textContent = 'Exit: unknown (lost)';
      else exitEl.textContent = 'Exit: —';
    }
    if (metaEl) {
      const agentBadge = record.agent_id
        ? `<span class="badge badge-primary font-mono">Agent: ${esc(record.agent_id)}</span>`
        : `<span class="badge badge-neutral font-mono">Started: ${esc(record.started_by || 'Owner (Browser PTY)')}</span>`;
      const taskBadge = record.task_id
        ? `<span class="badge badge-info font-mono">Task #${esc(record.task_id)}</span>`
        : `<span class="badge badge-warning font-mono">Agent/Task PTY Tag: Backend Pending</span>`;
      metaEl.innerHTML = `
        <span class="badge badge-neutral font-mono">Project: ${esc(record.project || s.project)}</span>
        ${agentBadge}
        ${taskBadge}
      `;
    }
  }

  function setPtyStatus(text, tone = 'neutral') {
    const rec = getActiveSessionRecord();
    if (rec && text) {
      const normalized = String(text).toLowerCase();
      if (normalized.includes('connected') || normalized.includes('starting')) rec.status = 'running';
      else if (normalized.includes('terminated') || normalized.includes('stopped')) rec.status = 'stopped_by_user';
      else if (normalized.includes('lost') || normalized.includes('disconnected')) rec.status = 'lost';
    }
    const badgeHost = document.getElementById('ptyStatusBadgeHost');
    if (badgeHost) {
      const key = tone === 'success' ? 'connected'
        : tone === 'primary' ? 'running'
          : tone === 'warning' ? 'backend_pending'
            : tone === 'error' ? 'disconnected'
              : 'idle';
      badgeHost.innerHTML = statusBadge(rec ? rec.status : key, text || undefined);
    } else {
      const legacy = document.getElementById('ptyStatusBadge');
      if (legacy) {
        legacy.textContent = text;
        legacy.className = `badge font-mono text-[11px] ${
          tone === 'success' ? 'badge-success' :
          tone === 'primary' ? 'badge-primary' :
          tone === 'warning' ? 'badge-warning' :
          tone === 'error' ? 'badge-error' : 'badge-neutral'
        }`;
      }
    }
  }

  function showPtyBackendNotice(title, detail) {
    const box = document.getElementById('ptyBackendNotice');
    if (!box) return;
    document.getElementById('ptyBackendNoticeTitle').textContent = title;
    document.getElementById('ptyBackendNoticeDetail').textContent = detail;
    box.classList.remove('hidden');
  }

  function hidePtyBackendNotice() {
    document.getElementById('ptyBackendNotice')?.classList.add('hidden');
  }

  function getTerminalTheme() {
    return {
      background: '#090e1a',
      foreground: '#f1f5f9',
      cursor: '#38bdf8',
      cursorAccent: '#090e1a',
      selectionBackground: 'rgba(20, 184, 166, 0.28)',
      black: '#0f172a',
      red: '#f87171',
      green: '#34d399',
      yellow: '#fbbf24',
      blue: '#38bdf8',
      magenta: '#c084fc',
      cyan: '#2dd4bf',
      white: '#e2e8f0'
    };
  }

  function createXtermInstance(mountEl) {
    if (!mountEl || typeof window.Terminal === 'undefined') return null;
    const term = new window.Terminal({
      cursorBlink: true,
      cursorStyle: 'block',
      fontFamily: "'JetBrains Mono', monospace",
      fontSize: window.innerWidth < 640 ? 12 : 13,
      lineHeight: 1.35,
      scrollback: 3000,
      convertEol: false,
      allowProposedApi: false,
      theme: getTerminalTheme()
    });
    let fitAddon = null;
    if (typeof window.FitAddon !== 'undefined' && window.FitAddon.FitAddon) {
      fitAddon = new window.FitAddon.FitAddon();
      term.loadAddon(fitAddon);
    }
    term.open(mountEl);
    if (fitAddon) {
      try { fitAddon.fit(); } catch {}
    }
    term.onData((data) => {
      sendPtyInput(data);
    });
    return { term, fitAddon };
  }

  function initFallbackTerminalSurface(mountEl) {
    const s = getState();
    if (!s || !mountEl || s.ptyFallbackTextarea) return;
    mountEl.innerHTML = '';
    const surface = document.createElement('div');
    surface.className = 'pty-fallback-surface';
    surface.tabIndex = 0;

    const outputSpan = document.createElement('span');
    const cursorSpan = document.createElement('span');
    cursorSpan.className = 'pty-fallback-cursor';
    const hiddenInput = document.createElement('textarea');
    hiddenInput.className = 'pty-fallback-input';
    hiddenInput.setAttribute('autocomplete', 'off');
    hiddenInput.setAttribute('autocorrect', 'off');
    hiddenInput.setAttribute('autocapitalize', 'off');
    hiddenInput.setAttribute('spellcheck', 'false');
    hiddenInput.setAttribute('aria-label', 'Direct terminal input');

    surface.appendChild(outputSpan);
    surface.appendChild(cursorSpan);
    surface.appendChild(hiddenInput);
    mountEl.appendChild(surface);

    const focusInput = () => hiddenInput.focus({ preventScroll: true });
    surface.addEventListener('click', focusInput);
    surface.addEventListener('touchstart', focusInput, { passive: true });

    hiddenInput.addEventListener('keydown', (e) => {
      if (e.ctrlKey && !e.altKey && !e.metaKey && e.key.length === 1) {
        const code = e.key.toUpperCase().charCodeAt(0);
        if (code >= 64 && code <= 95) {
          e.preventDefault();
          sendPtyInput(String.fromCharCode(code - 64));
          return;
        }
      }
      const keyMap = {
        Enter: '\r',
        Backspace: '\x7f',
        Tab: '\t',
        Escape: '\x1b',
        ArrowUp: '\x1b[A',
        ArrowDown: '\x1b[B',
        ArrowRight: '\x1b[C',
        ArrowLeft: '\x1b[D',
        Home: '\x1b[H',
        End: '\x1b[F',
        Delete: '\x1b[3~'
      };
      if (keyMap[e.key]) {
        e.preventDefault();
        sendPtyInput(keyMap[e.key]);
      }
    });

    hiddenInput.addEventListener('input', () => {
      const val = hiddenInput.value;
      if (val) {
        hiddenInput.value = '';
        sendPtyInput(val);
      }
    });

    s.ptyFallbackTextarea = hiddenInput;
    s.ptyFallbackScreen = outputSpan;
  }

  function writeToPtyTerminals(chunk) {
    const s = getState();
    if (!s || !chunk) return;
    s.ptyOutputHistory = (s.ptyOutputHistory || '') + chunk;
    if (s.ptyOutputHistory.length > 250000) {
      s.ptyOutputHistory = s.ptyOutputHistory.slice(-200000);
    }
    if (s.ptyTerm) {
      s.ptyTerm.write(chunk);
    } else if (s.ptyFallbackScreen) {
      const clean = chunk.replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '').replace(/\x1b\][^\x07]*\x07/g, '');
      s.ptyFallbackValue = ((s.ptyFallbackValue || '') + clean).slice(-120000);
      s.ptyFallbackScreen.textContent = s.ptyFallbackValue;
      const parent = s.ptyFallbackScreen.parentElement;
      if (parent) parent.scrollTop = parent.scrollHeight;
    }
    if (s.ptyDockTerm) {
      s.ptyDockTerm.write(chunk);
    }
    syncActiveTailToStorage();
    if (typeof window.AI_TEAM_WB?.syncTerminalMirrors === 'function') {
      window.AI_TEAM_WB.syncTerminalMirrors();
    }
  }

  function resetPtyTerminalBuffers() {
    const s = getState();
    if (!s) return;
    s.ptyOutputHistory = '';
    s.ptyFallbackValue = '';
    if (s.ptyTerm) s.ptyTerm.reset();
    if (s.ptyDockTerm) s.ptyDockTerm.reset();
    if (s.ptyFallbackScreen) s.ptyFallbackScreen.textContent = '';
  }

  function initPtyTerminals() {
    const s = getState();
    const mainMount = document.getElementById('ptyTerminalMount');
    if (!s || !mainMount || s.ptyTerm || s.ptyFallbackTextarea) return;

    const created = createXtermInstance(mainMount);
    if (created) {
      s.ptyTerm = created.term;
      s.ptyFitAddon = created.fitAddon;
    } else {
      initFallbackTerminalSurface(mainMount);
    }

    if (typeof ResizeObserver !== 'undefined') {
      const shell = document.getElementById('ptyTerminalShell');
      if (shell) {
        const ro = new ResizeObserver(() => fitPtyTerminal());
        ro.observe(shell);
      }
    }
    window.addEventListener('resize', () => fitPtyTerminal());
  }

  function initDockPtyTerminal() {
    const s = getState();
    const dockMount = document.getElementById('dockPtyTerminalMount');
    if (!s || !dockMount || s.ptyDockTerm) return;
    const created = createXtermInstance(dockMount);
    if (created) {
      s.ptyDockTerm = created.term;
      s.ptyDockFitAddon = created.fitAddon;
      if (s.ptyOutputHistory) s.ptyDockTerm.write(s.ptyOutputHistory);
    }
  }

  function getTerminalDimensions() {
    const s = getState();
    if (s?.ptyTerm) {
      return {
        cols: Math.max(20, s.ptyTerm.cols || 80),
        rows: Math.max(8, s.ptyTerm.rows || 24)
      };
    }
    const shell = document.getElementById('ptyTerminalShell');
    const w = shell ? Math.max(280, shell.clientWidth - 20) : 640;
    const h = shell ? Math.max(160, shell.clientHeight - 20) : 340;
    return {
      cols: Math.max(30, Math.floor(w / 8)),
      rows: Math.max(10, Math.floor(h / 18))
    };
  }

  function fitPtyTerminal() {
    const s = getState();
    if (!s) return;
    if (s.ptyFitAddon && s.activeTab === 'terminal') {
      try { s.ptyFitAddon.fit(); } catch {}
    }
    if (s.ptyDockFitAddon && s.layoutMode === 'split' && s.dockPane === 'terminal') {
      try { s.ptyDockFitAddon.fit(); } catch {}
    }
    const dims = getTerminalDimensions();
    const dimEl = document.getElementById('ptyDimensionsLabel');
    if (dimEl) dimEl.textContent = `${dims.cols}x${dims.rows}`;
    if (s.ptySessionId && getActiveSessionRecord()?.status === 'running' && (dims.cols !== s.ptyLastCols || dims.rows !== s.ptyLastRows)) {
      s.ptyLastCols = dims.cols;
      s.ptyLastRows = dims.rows;
      resizePtySession(s.ptySessionId, dims.cols, dims.rows);
    }
  }

  function focusPtyTerminal() {
    const s = getState();
    if (s?.ptyTerm) s.ptyTerm.focus();
    else if (s?.ptyFallbackTextarea) s.ptyFallbackTextarea.focus();
  }

  function focusDockPtyTerminal() {
    const s = getState();
    if (s?.ptyDockTerm) s.ptyDockTerm.focus();
    else focusPtyTerminal();
  }

  function closePtyStream() {
    const s = getState();
    if (s?.ptyStreamSource) {
      s.ptyStreamSource.close();
      s.ptyStreamSource = null;
    }
  }

  function renderPtySessionSelector() {
    const s = ensureTermState();
    const sel = document.getElementById('ptySessionSelect');
    const tabsBar = document.getElementById('ptySessionTabsBar');
    if (!s) return;

    const records = s.ptySessionRecords || [];
    const active = getActiveSessionRecord();

    if (sel) {
      if (!records.length) {
        sel.innerHTML = '<option value="">No PTY session</option>';
      } else {
        sel.innerHTML = records.map((r, idx) => (
          `<option value="${esc(r.session_id)}">#${idx + 1} · ${esc(String(r.session_id))} (${esc(r.status)})</option>`
        )).join('');
        if (s.ptySessionId) sel.value = String(s.ptySessionId);
      }
    }

    if (tabsBar) {
      const tabsHtml = records.map((r, idx) => {
        const sid = String(r.session_id);
        const isActive = String(s.ptySessionId) === sid;
        const dotCls = r.status === 'running'
          ? 'bg-primary animate-pulse'
          : r.status === 'finished'
            ? 'bg-success'
            : r.status === 'stopped_by_user'
              ? 'bg-warning'
              : 'bg-error';
        const exitTxt = r.exit_code !== null && r.exit_code !== undefined ? ` (${r.exit_code})` : '';
        return `
          <div class="pty-session-tab ${isActive ? 'active' : ''}" data-pty-sid="${esc(sid)}">
            <button type="button" class="pty-session-tab-btn" onclick="window.attachPtySession('${esc(sid)}')" title="Session #${esc(sid)} — ${esc(r.status)}">
              <span class="w-2 h-2 rounded-full flex-shrink-0 ${dotCls}"></span>
              <span>Shell #${idx + 1}</span>
              <span class="text-[10px] text-fg-muted font-mono">${esc(r.status.replace(/_/g, ' '))}${esc(exitTxt)}</span>
            </button>
            <button type="button" class="pty-session-tab-close" onclick="window.AI_TEAM_TERM.closeOrKillSession('${esc(sid)}')" aria-label="Close session ${esc(sid)}">×</button>
          </div>
        `;
      }).join('');

      tabsBar.innerHTML = tabsHtml + `
        <button type="button" class="btn btn-outline btn-sm flex-shrink-0" onclick="window.newPtySession()">+ New Shell</button>
      `;
    }

    document.getElementById('ptyKillBtn')?.classList.toggle('hidden', active?.status !== 'running');
    renderPtyStatusHeader(active);
  }

  function ensureDockOrMainPtyConnected() {
    const s = getState();
    if (!s) return;
    if (s.ptySessionId && s.ptyStreamSource) return;
    if (s.ptyBackendAvailable === false) return;
    connectOrCreatePtySession(false);
  }

  async function connectOrCreatePtySession(forceReconnect = false) {
    const s = ensureTermState();
    if (!s) return;
    initPtyTerminals();
    if (forceReconnect) s.ptyBackendAvailable = null;

    setPtyStatus('Connecting...', 'primary');
    try {
      const res = await fetch(`/api/workspace/pty/sessions?project=${encodeURIComponent(s.project)}`);
      if (res.status === 404 || res.status === 405 || res.status === 501) {
        s.ptyBackendAvailable = false;
        setPtyStatus(`Backend ${res.status}`, 'warning');
        showPtyBackendNotice(
          `Backend PTY API Pending (HTTP ${res.status})`,
          'GET /api/workspace/pty/sessions is not available.'
        );
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);

      s.ptyBackendAvailable = true;
      hidePtyBackendNotice();
      if (data.workspace_path) {
        const cwdEl = document.getElementById('termCwdLabel');
        if (cwdEl) cwdEl.textContent = `CWD: ${data.workspace_path}`;
      }

      const liveSessions = Array.isArray(data.sessions) ? data.sessions : [];
      s.ptySessions = liveSessions;
      const liveIds = new Set(liveSessions.map(x => String(x.session_id || x.id)));

      // Reconcile persisted sessions (preserve logs + catch lost sessions after restart)
      const persisted = loadPersistedRecords(s.project);
      const merged = [];
      liveSessions.forEach(ls => {
        const sid = String(ls.session_id || ls.id);
        const prev = persisted.find(p => String(p.session_id) === sid);
        merged.push({
          session_id: sid,
          project: ls.project || s.project,
          status: 'running',
          exit_code: null,
          started_by: prev?.started_by || 'Owner (Browser PTY)',
          agent_id: ls.agent_id || prev?.agent_id || null,
          task_id: ls.task_id || prev?.task_id || null,
          created_at: ls.start_time || prev?.created_at || '',
          tail: prev?.tail || ''
        });
      });

      persisted.forEach(p => {
        const sid = String(p.session_id);
        if (liveIds.has(sid)) return;
        const finalStatus = (p.status === 'finished' || p.status === 'failed' || p.status === 'stopped_by_user')
          ? p.status
          : 'lost';
        merged.push({ ...p, status: finalStatus });
      });

      s.ptySessionRecords = merged.slice(0, MAX_PERSISTED_SESSIONS);
      savePersistedRecords(s.project, s.ptySessionRecords);

      const savedId = sessionStorage.getItem(getStoredPtySessionKey(s.project)) || localStorage.getItem(getStoredPtySessionKey(s.project));
      const preferred = liveSessions.find(ls => String(ls.session_id || ls.id) === String(savedId) && ls.alive)
        || liveSessions.find(ls => ls.alive);

      if (preferred) {
        const psid = String(preferred.session_id || preferred.id);
        await attachPtySession(psid);
        if (forceReconnect || String(savedId) === psid) {
          window.AI_TEAM?.showToast?.(`Reconnected to live PTY session #${psid}`, 'success');
        }
      } else {
        // Show most recent historical/lost session if one exists without auto-clobbering, unless none exist
        const prevHistorical = s.ptySessionRecords.find(r => String(r.session_id) === String(savedId));
        if (prevHistorical && !forceReconnect) {
          await attachPtySession(prevHistorical.session_id);
          await newPtySession();
        } else {
          await newPtySession();
        }
      }
    } catch (err) {
      setPtyStatus('Error', 'error');
      showPtyBackendNotice('Unable to Connect PTY Terminal', err.message || 'PTY connection failed.');
    }
  }

  async function newPtySession() {
    const s = ensureTermState();
    if (!s) return;
    initPtyTerminals();
    closePtyStream();
    const dims = getTerminalDimensions();
    setPtyStatus('Starting...', 'primary');
    try {
      const res = await fetch('/api/workspace/pty/sessions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: s.project, cols: dims.cols, rows: dims.rows })
      });
      if (res.status === 404 || res.status === 405 || res.status === 501) {
        s.ptyBackendAvailable = false;
        setPtyStatus(`Backend ${res.status}`, 'warning');
        showPtyBackendNotice(`Backend PTY API Pending (HTTP ${res.status})`, 'POST /api/workspace/pty/sessions is unavailable.');
        return;
      }
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Failed to create PTY session');

      s.ptyBackendAvailable = true;
      hidePtyBackendNotice();
      const sess = data.session || data;
      const sid = String(sess.session_id || sess.id);
      const record = {
        session_id: sid,
        project: sess.project || s.project,
        status: 'running',
        exit_code: null,
        started_by: 'Owner (Browser PTY)',
        agent_id: sess.agent_id || null,
        task_id: sess.task_id || null,
        created_at: sess.start_time || new Date().toISOString(),
        tail: ''
      };
      s.ptySessions = [sess, ...s.ptySessions.filter(x => String(x.session_id || x.id) !== sid)];
      s.ptySessionRecords = [record, ...s.ptySessionRecords.filter(x => String(x.session_id) !== sid)].slice(0, MAX_PERSISTED_SESSIONS);
      savePersistedRecords(s.project, s.ptySessionRecords);
      await attachPtySession(sid);
      focusPtyTerminal();
    } catch (err) {
      setPtyStatus('Error', 'error');
      showPtyBackendNotice('Failed to Start PTY Session', err.message || 'Error spawning PTY shell');
    }
  }

  async function onPtySessionSelectChange() {
    const s = getState();
    const sid = document.getElementById('ptySessionSelect')?.value;
    if (s && sid && String(sid) !== String(s.ptySessionId)) {
      await attachPtySession(sid);
      focusPtyTerminal();
    }
  }

  async function attachPtySession(sessionId) {
    const s = ensureTermState();
    if (!s || !sessionId) return;
    const sid = String(sessionId);
    closePtyStream();
    s.ptySessionId = sid;
    sessionStorage.setItem(getStoredPtySessionKey(s.project), sid);
    try { localStorage.setItem(getStoredPtySessionKey(s.project), sid); } catch {}
    resetPtyTerminalBuffers();

    const rec = s.ptySessionRecords.find(r => String(r.session_id) === sid);
    renderPtySessionSelector();

    if (rec && rec.status !== 'running') {
      if (rec.tail) {
        writeToPtyTerminals(rec.tail);
      } else {
        writeToPtyTerminals(`\r\n[Session #${sid} state: ${rec.status}${rec.exit_code !== null && rec.exit_code !== undefined ? ` (exit ${rec.exit_code})` : ''}]\r\n`);
      }
      renderPtyStatusHeader(rec);
      document.getElementById('mnavTermDot')?.classList.add('hidden');
      if (rec.status === 'lost') {
        showPtyBackendNotice('Session Lost After Reload/Restart', `PTY session #${sid} is no longer active on the server. Cached output tail is preserved read-only below.`);
      } else {
        hidePtyBackendNotice();
      }
      return;
    }

    hidePtyBackendNotice();
    connectPtyStream(sid);
    fitPtyTerminal();
  }

  function connectPtyStream(sessionId) {
    const s = ensureTermState();
    if (!s) return;
    closePtyStream();
    if (typeof EventSource === 'undefined') {
      showPtyBackendNotice('Streaming Unsupported', 'Browser does not support EventSource for PTY output.');
      return;
    }
    const sid = String(sessionId);
    const url = `/api/workspace/pty/${encodeURIComponent(sid)}/stream?project=${encodeURIComponent(s.project)}&offset=0`;
    const src = new EventSource(url);
    s.ptyStreamSource = src;

    src.onopen = () => {
      const rec = getActiveSessionRecord();
      if (rec) {
        rec.status = 'running';
        savePersistedRecords(s.project, s.ptySessionRecords);
      }
      setPtyStatus('Running', 'success');
      renderPtySessionSelector();
      document.getElementById('mnavTermDot')?.classList.remove('hidden');
    };

    src.addEventListener('output', (ev) => {
      try {
        const payload = JSON.parse(ev.data);
        if (typeof payload.data === 'string') writeToPtyTerminals(payload.data);
      } catch {
        if (ev.data) writeToPtyTerminals(ev.data);
      }
    });

    src.onmessage = (ev) => {
      if (!ev.data) return;
      try {
        const payload = JSON.parse(ev.data);
        if (typeof payload.data === 'string') writeToPtyTerminals(payload.data);
      } catch {
        writeToPtyTerminals(ev.data);
      }
    };

    src.addEventListener('exit', (ev) => {
      let exitCode = null;
      try {
        const d = JSON.parse(ev.data || '{}');
        if (d.exit_code !== undefined && d.exit_code !== null) exitCode = Number(d.exit_code);
      } catch {}
      const rec = s.ptySessionRecords.find(r => String(r.session_id) === sid);
      const nextStatus = exitCode === 0 ? 'finished' : 'failed';
      if (rec && rec.status !== 'stopped_by_user') {
        rec.status = nextStatus;
        rec.exit_code = exitCode;
      }
      writeToPtyTerminals(`\r\n[PTY ${nextStatus}${exitCode !== null ? ` (exit ${exitCode})` : ''}]\r\n`);
      syncActiveTailToStorage();
      document.getElementById('mnavTermDot')?.classList.add('hidden');
      closePtyStream();
      renderPtySessionSelector();
    });

    src.addEventListener('error', () => {
      const rec = s.ptySessionRecords.find(r => String(r.session_id) === sid);
      if (src.readyState === EventSource.CLOSED) {
        if (rec && rec.status === 'running') {
          rec.status = 'lost';
          savePersistedRecords(s.project, s.ptySessionRecords);
        }
        renderPtySessionSelector();
        showPtyBackendNotice(
          'PTY Session Lost or Closed',
          `Lost SSE stream for session #${sid}. Cached output remains readable; click Reconnect or + New Shell.`
        );
      } else {
        setPtyStatus('Reconnecting...', 'warning');
      }
    });
  }

  function sendPtyInput(data) {
    const s = getState();
    if (!s || !data) return;
    const rec = getActiveSessionRecord();
    if (!s.ptySessionId || s.ptyBackendAvailable === false || (rec && rec.status !== 'running')) {
      if (rec && rec.status !== 'running') {
        window.AI_TEAM?.showToast?.(`Session is ${rec.status.replace(/_/g, ' ')} — start + New Shell to type`, 'warning');
      }
      return;
    }
    s.ptyInputBuffer = (s.ptyInputBuffer || '') + data;
    const immediate = /[\r\n\x03\x04\x1b\t]/.test(data) || s.ptyInputBuffer.length >= 64;
    if (immediate) {
      if (s.ptyInputFlushTimer) {
        clearTimeout(s.ptyInputFlushTimer);
        s.ptyInputFlushTimer = null;
      }
      flushPtyInputQueue();
    } else if (!s.ptyInputFlushTimer) {
      s.ptyInputFlushTimer = setTimeout(() => {
        s.ptyInputFlushTimer = null;
        flushPtyInputQueue();
      }, 14);
    }
  }

  function sendPtyControlKey(seq) {
    sendPtyInput(seq);
    focusPtyTerminal();
  }

  function flushPtyInputQueue() {
    const s = getState();
    if (!s || !s.ptyInputBuffer || !s.ptySessionId) return;
    const payload = s.ptyInputBuffer;
    const sid = s.ptySessionId;
    s.ptyInputBuffer = '';
    s.ptyInputChain = (s.ptyInputChain || Promise.resolve()).then(async () => {
      try {
        await fetch(`/api/workspace/pty/${encodeURIComponent(sid)}/input?project=${encodeURIComponent(s.project)}`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ project: s.project, input: payload })
        });
      } catch {}
    });
  }

  async function resizePtySession(sessionId, cols, rows) {
    const s = getState();
    if (!s) return;
    try {
      await fetch(`/api/workspace/pty/${encodeURIComponent(sessionId)}/resize?project=${encodeURIComponent(s.project)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: s.project, cols, rows })
      });
    } catch {}
  }

  async function closeOrKillSession(sessionId) {
    const s = ensureTermState();
    if (!s) return;
    const sid = String(sessionId || s.ptySessionId || '');
    if (!sid) return;
    const rec = s.ptySessionRecords.find(r => String(r.session_id) === sid);
    if (rec && rec.status === 'running') {
      await killPtySessionById(sid);
      return;
    }
    // Remove historical non-running tab cleanly
    s.ptySessionRecords = s.ptySessionRecords.filter(r => String(r.session_id) !== sid);
    savePersistedRecords(s.project, s.ptySessionRecords);
    if (String(s.ptySessionId) === sid) {
      s.ptySessionId = '';
      resetPtyTerminalBuffers();
      const next = s.ptySessionRecords[0];
      if (next) await attachPtySession(next.session_id);
      else renderPtySessionSelector();
    } else {
      renderPtySessionSelector();
    }
  }

  async function killPtySessionById(sid) {
    const s = ensureTermState();
    if (!s || !sid) return;
    try {
      const res = await fetch(`/api/workspace/pty/${encodeURIComponent(sid)}?project=${encodeURIComponent(s.project)}`, {
        method: 'DELETE'
      });
      if (!res.ok) throw new Error('Failed to terminate PTY session');
      if (String(s.ptySessionId) === String(sid)) closePtyStream();
      const rec = s.ptySessionRecords.find(r => String(r.session_id) === String(sid));
      if (rec) {
        rec.status = 'stopped_by_user';
        rec.tail = ((rec.tail || '') + '\r\n[Stopped by user]\r\n').slice(-MAX_TAIL_CHARS);
      }
      if (String(s.ptySessionId) === String(sid)) {
        writeToPtyTerminals('\r\n[Stopped by user]\r\n');
      }
      s.ptySessions = s.ptySessions.filter(x => String(x.session_id || x.id) !== String(sid));
      savePersistedRecords(s.project, s.ptySessionRecords);
      renderPtySessionSelector();
      document.getElementById('mnavTermDot')?.classList.add('hidden');
      window.AI_TEAM?.showToast?.('PTY session stopped by user', 'info');
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  async function killActivePtySession() {
    const s = getState();
    if (s?.ptySessionId) await killPtySessionById(s.ptySessionId);
  }

  function clearTerminalOutput() {
    const s = getState();
    resetPtyTerminalBuffers();
    const rec = getActiveSessionRecord();
    if (rec && s) {
      rec.tail = '';
      savePersistedRecords(s.project, s.ptySessionRecords);
    }
  }

  function copyTerminalOutput() {
    const s = getState();
    if (!s) return;
    let text = '';
    if (s.ptyTerm && s.ptyTerm.buffer && s.ptyTerm.buffer.active) {
      const buf = s.ptyTerm.buffer.active;
      const lines = [];
      for (let i = 0; i < buf.length; i++) {
        const ln = buf.getLine(i);
        if (ln) lines.push(ln.translateToString(true));
      }
      text = lines.join('\n').trimEnd();
    }
    if (!text) {
      text = String(s.ptyFallbackValue || s.ptyOutputHistory || '')
        .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '')
        .replace(/\x1b\][^\x07]*\x07/g, '')
        .trim();
    }
    window.AI_TEAM?.copyText?.(text, 'Terminal output copied');
  }

  function togglePtyFullscreen(forceState) {
    const s = ensureTermState();
    const card = document.getElementById('pgTerminalCard');
    const btn = document.getElementById('ptyFullscreenBtn');
    if (!s || !card) return;
    s.terminalFullscreen = typeof forceState === 'boolean' ? forceState : !s.terminalFullscreen;
    card.classList.toggle('pg-fullscreen-panel', s.terminalFullscreen);
    if (btn) {
      btn.textContent = s.terminalFullscreen ? 'Exit Full' : 'Full Screen';
      btn.setAttribute('aria-pressed', String(s.terminalFullscreen));
    }
    requestAnimationFrame(() => {
      fitPtyTerminal();
      focusPtyTerminal();
    });
  }

  // Command Audit Log (/api/workspace/terminal)
  async function fetchTerminalHistory() {
    const s = getState();
    if (!s) return;
    try {
      const res = await fetch(`/api/workspace/terminal?project=${encodeURIComponent(s.project)}`);
      const data = await res.json();
      if (!res.ok) return;
      const cwdEl = document.getElementById('termCwdLabel');
      if (cwdEl) cwdEl.textContent = `CWD: ${data.workspace_path || `workspaces/${s.project}`}`;
      s.terminalCommands = Array.isArray(data.commands) ? data.commands : [];
      if (!s.selectedCmdId && s.terminalCommands.length) {
        s.selectedCmdId = s.terminalCommands[s.terminalCommands.length - 1].id;
      }
      const hasRunning = s.terminalCommands.some(c => c.status === 'running');
      if (!s.ptyStreamSource) {
        document.getElementById('mnavTermDot')?.classList.toggle('hidden', !hasRunning);
      }
      renderTerminalHistory();
      if (typeof window.AI_TEAM_WB?.refreshLogsAndTests === 'function') {
        window.AI_TEAM_WB.refreshLogsAndTests();
      }
      if (hasRunning) startTerminalPolling();
      else stopTerminalPolling();
    } catch {}
  }

  function normalizeAuditStatus(c) {
    if (!c) return 'idle';
    if (c.status === 'running') return 'running';
    if (c.status === 'stopped') return 'stopped_by_user';
    if (c.status === 'completed') {
      if (c.exit_code !== null && c.exit_code !== undefined && Number(c.exit_code) !== 0) return 'failed';
      return 'finished';
    }
    return c.status || 'failed';
  }

  function renderTerminalHistory() {
    const s = getState();
    if (!s) return;
    const filter = document.getElementById('termActorFilter')?.value || 'all';
    let list = s.terminalCommands || [];
    if (filter === 'user') list = list.filter(c => c.actor === 'user');
    else if (filter === 'agent') list = list.filter(c => c.actor !== 'user');

    const countEl = document.getElementById('termHistoryCount');
    if (countEl) countEl.textContent = String(list.length);
    const histEl = document.getElementById('termHistoryList');
    if (!histEl) return;

    if (!list.length) {
      histEl.innerHTML = '<div class="text-xs text-fg-subtle py-2">No recorded command logs for this filter.</div>';
    } else {
      histEl.innerHTML = [...list].reverse().map(c => {
        const st = normalizeAuditStatus(c);
        const active = Number(c.id) === Number(s.selectedCmdId);
        return `
          <button type="button" onclick="selectTerminalCmd(${Number(c.id)})" class="w-full text-left px-3 py-2 rounded-lg border ${active ? 'border-primary-border bg-bg-hover' : 'border-border bg-bg'} flex items-center justify-between gap-2 text-xs">
            <div class="flex items-center gap-2 min-w-0">
              ${statusBadge(st)}
              <span class="font-mono text-fg truncate">$ ${esc(c.command)}</span>
            </div>
            <span class="font-mono text-[11px] text-fg-muted flex-shrink-0">${esc(c.actor || 'user')} · ${c.exit_code !== null && c.exit_code !== undefined ? `exit ${c.exit_code}` : '...'}</span>
          </button>
        `;
      }).join('');
    }

    const selected = s.terminalCommands.find(c => Number(c.id) === Number(s.selectedCmdId)) || s.terminalCommands[s.terminalCommands.length - 1];
    const outEl = document.getElementById('termOutputViewer');
    if (selected && outEl) {
      s.selectedCmdId = selected.id;
      const st = normalizeAuditStatus(selected);
      const stWrap = document.getElementById('termSelectedStatus');
      if (stWrap) stWrap.innerHTML = statusBadge(st);
      document.getElementById('termSelectedCmd').textContent = `(${selected.actor || 'user'}) $ ${selected.command}`;
      document.getElementById('termSelectedExit').textContent = selected.exit_code !== null && selected.exit_code !== undefined ? `Exit: ${selected.exit_code}` : 'Running...';
      document.getElementById('termStopBtn')?.classList.toggle('hidden', selected.status !== 'running');
      outEl.textContent = selected.output || (selected.status === 'running' ? 'Running...' : '(no output)');
    } else if (outEl) {
      const stWrap = document.getElementById('termSelectedStatus');
      if (stWrap) stWrap.innerHTML = statusBadge('idle', 'Idle');
      document.getElementById('termSelectedCmd').textContent = 'Select a log entry';
      document.getElementById('termSelectedExit').textContent = '';
      document.getElementById('termStopBtn')?.classList.add('hidden');
      outEl.textContent = 'No recorded command logs yet.';
    }
  }

  function selectTerminalCmd(id) {
    const s = getState();
    if (!s) return;
    s.selectedCmdId = id;
    renderTerminalHistory();
  }

  function startTerminalPolling() {
    const s = getState();
    if (!s || s.terminalPollTimer) return;
    s.terminalPollTimer = setInterval(fetchTerminalHistory, 1200);
  }

  function stopTerminalPolling() {
    const s = getState();
    if (s?.terminalPollTimer) {
      clearInterval(s.terminalPollTimer);
      s.terminalPollTimer = null;
    }
  }

  async function stopSelectedTerminalCmd() {
    const s = getState();
    if (!s || !s.selectedCmdId || s.selectedCmdId < 0) return;
    try {
      const res = await fetch(`/api/workspace/terminal/${s.selectedCmdId}/stop?project=${encodeURIComponent(s.project)}`, { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Failed to stop command');
      window.AI_TEAM?.showToast?.('Stop signal sent (stopped by user)', 'info');
      await fetchTerminalHistory();
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  async function runConfiguredCommand(kind) {
    const s = getState();
    if (!s) return;
    const settings = s.overview?.settings || {};
    const cmdMap = {
      install: settings.install_command,
      build: settings.build_command,
      test: settings.test_command,
      run: settings.run_command
    };
    const cmd = (cmdMap[kind] || '').trim();
    if (!cmd) {
      window.AI_TEAM?.showToast?.(`No ${kind} command configured — set it in Project Settings`, 'warning');
      if (typeof window.switchWorkspaceTab === 'function') window.switchWorkspaceTab('settings');
      return;
    }
    if (typeof window.switchWorkspaceTab === 'function') window.switchWorkspaceTab('terminal');
    if (!s.ptySessionId && s.ptyBackendAvailable !== false) {
      await connectOrCreatePtySession(false);
    }
    if (s.ptySessionId && getActiveSessionRecord()?.status === 'running') {
      sendPtyInput(`${cmd}\r`);
      focusPtyTerminal();
    } else {
      window.AI_TEAM?.showToast?.('Start a live PTY session first (+ New Shell)', 'warning');
    }
  }

  window.AI_TEAM_TERM = {
    closeOrKillSession,
    copyTerminalOutput,
    togglePtyFullscreen
  };

  window.getStoredPtySessionKey = getStoredPtySessionKey;
  window.setPtyStatus = setPtyStatus;
  window.showPtyBackendNotice = showPtyBackendNotice;
  window.hidePtyBackendNotice = hidePtyBackendNotice;
  window.initPtyTerminals = initPtyTerminals;
  window.initDockPtyTerminal = initDockPtyTerminal;
  window.writeToPtyTerminals = writeToPtyTerminals;
  window.resetPtyTerminalBuffers = resetPtyTerminalBuffers;
  window.getTerminalDimensions = getTerminalDimensions;
  window.fitPtyTerminal = fitPtyTerminal;
  window.focusPtyTerminal = focusPtyTerminal;
  window.focusDockPtyTerminal = focusDockPtyTerminal;
  window.closePtyStream = closePtyStream;
  window.renderPtySessionSelector = renderPtySessionSelector;
  window.ensureDockOrMainPtyConnected = ensureDockOrMainPtyConnected;
  window.connectOrCreatePtySession = connectOrCreatePtySession;
  window.newPtySession = newPtySession;
  window.onPtySessionSelectChange = onPtySessionSelectChange;
  window.attachPtySession = attachPtySession;
  window.connectPtyStream = connectPtyStream;
  window.sendPtyInput = sendPtyInput;
  window.sendPtyControlKey = sendPtyControlKey;
  window.flushPtyInputQueue = flushPtyInputQueue;
  window.resizePtySession = resizePtySession;
  window.killActivePtySession = killActivePtySession;
  window.clearTerminalOutput = clearTerminalOutput;
  window.fetchTerminalHistory = fetchTerminalHistory;
  window.renderTerminalHistory = renderTerminalHistory;
  window.selectTerminalCmd = selectTerminalCmd;
  window.startTerminalPolling = startTerminalPolling;
  window.stopTerminalPolling = stopTerminalPolling;
  window.stopSelectedTerminalCmd = stopSelectedTerminalCmd;
  window.runConfiguredCommand = runConfiguredCommand;
})();
