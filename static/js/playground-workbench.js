/**
 * Playground Bottom Workbench (Terminal / Tests / Logs / Preview)
 * Works seamlessly on desktop and mobile (collapsed by default on narrow viewports so editor stays spacious).
 */
(function () {
  function getState() {
    return window.wsState;
  }

  function esc(val) {
    return (window.AI_TEAM && window.AI_TEAM.escapeHtml) ? window.AI_TEAM.escapeHtml(val) : String(val || '');
  }

  function badge(status, label) {
    return (window.AI_TEAM && window.AI_TEAM.renderStatusBadge)
      ? window.AI_TEAM.renderStatusBadge(status, label)
      : `<span class="badge badge-neutral">${esc(label || status)}</span>`;
  }

  function ensureWbState() {
    const s = getState();
    if (!s) return null;
    if (typeof s.wbPane !== 'string') s.wbPane = 'terminal';
    if (typeof s.wbOpen !== 'boolean') s.wbOpen = window.innerWidth >= 1024;
    if (typeof s.wbFullscreen !== 'boolean') s.wbFullscreen = false;
    return s;
  }

  function toggleWorkbench(forceState) {
    const s = ensureWbState();
    const card = document.getElementById('pgBottomWorkbench');
    const body = document.getElementById('pgWorkbenchBody');
    const toggleBtn = document.getElementById('pgWbCollapseBtn');
    if (!s || !body) return;
    s.wbOpen = typeof forceState === 'boolean' ? forceState : !s.wbOpen;
    body.classList.toggle('hidden', !s.wbOpen);
    if (!s.wbOpen && s.wbFullscreen) {
      s.wbFullscreen = false;
      card?.classList.remove('pg-fullscreen-panel');
    }
    if (toggleBtn) {
      toggleBtn.textContent = s.wbOpen ? 'Minimize' : 'Expand';
      toggleBtn.setAttribute('aria-expanded', String(s.wbOpen));
    }
    if (s.wbOpen) refreshWorkbenchViews();
  }

  function toggleWorkbenchFullscreen(forceState) {
    const s = ensureWbState();
    const card = document.getElementById('pgBottomWorkbench');
    const btn = document.getElementById('pgWbFullscreenBtn');
    if (!s || !card) return;
    s.wbFullscreen = typeof forceState === 'boolean' ? forceState : !s.wbFullscreen;
    if (s.wbFullscreen && !s.wbOpen) toggleWorkbench(true);
    card.classList.toggle('pg-fullscreen-panel', s.wbFullscreen);
    if (btn) btn.textContent = s.wbFullscreen ? 'Exit Full' : 'Full';
  }

  function switchWorkbenchPane(pane) {
    const s = ensureWbState();
    if (!s) return;
    s.wbPane = ['terminal', 'tests', 'logs', 'preview'].includes(pane) ? pane : 'terminal';
    if (!s.wbOpen) toggleWorkbench(true);
    ['terminal', 'tests', 'logs', 'preview'].forEach(p => {
      document.getElementById(`pgWbPane_${p}`)?.classList.toggle('hidden', p !== s.wbPane);
    });
    document.querySelectorAll('[data-pg-wb-pane]').forEach(btn => {
      const active = btn.dataset.pgWbPane === s.wbPane;
      btn.className = `btn btn-sm ${active ? 'btn-primary' : 'btn-ghost'}`;
    });
    refreshWorkbenchViews();
  }

  function syncTerminalMirrors() {
    const s = getState();
    const pre = document.getElementById('pgWbTermTail');
    const stEl = document.getElementById('pgWbTermStatus');
    if (!s || !pre) return;
    const rec = (s.ptySessionRecords || []).find(r => String(r.session_id) === String(s.ptySessionId));
    if (stEl) {
      stEl.innerHTML = badge(rec ? rec.status : 'idle', rec ? `${rec.status.replace(/_/g, ' ')} (#${rec.session_id})` : 'No PTY active');
    }
    const raw = (s.ptyFallbackValue || s.ptyOutputHistory || rec?.tail || '')
      .replace(/\x1b\[[0-9;?]*[ -/]*[@-~]/g, '')
      .replace(/\x1b\][^\x07]*\x07/g, '')
      .trim();
    pre.textContent = raw ? raw.slice(-4000) : 'No terminal output captured yet. Click "Open Full Terminal" or run a quick command below.';
    pre.scrollTop = pre.scrollHeight;
  }

  async function runQuickTerminalCommand(e) {
    if (e) e.preventDefault();
    const s = getState();
    const inp = document.getElementById('pgWbCmdInput');
    const cmd = (inp?.value || '').trim();
    if (!s || !cmd) return;
    try {
      const res = await fetch('/api/workspace/terminal/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: s.project, command: cmd, actor: 'user' })
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || 'Command failed');
      inp.value = '';
      if (typeof window.fetchTerminalHistory === 'function') await window.fetchTerminalHistory();
      refreshLogsAndTests();
      switchWorkbenchPane('logs');
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  function refreshLogsAndTests() {
    const s = getState();
    if (!s) return;

    // Tests pane
    const testCmdLabel = document.getElementById('pgWbTestCmdLabel');
    const testHistoryEl = document.getElementById('pgWbTestsList');
    const configuredTest = (s.overview?.settings?.test_command || '').trim();
    if (testCmdLabel) {
      testCmdLabel.textContent = configuredTest || 'Not configured (set test_command in Project Settings)';
    }
    if (testHistoryEl) {
      const testRuns = (s.terminalCommands || []).filter(c => /test|pytest|vitest|jest|mocha|unittest/i.test(String(c.command || '')));
      if (!testRuns.length) {
        testHistoryEl.innerHTML = '<div class="text-xs text-fg-subtle py-2">No test commands detected in project command history yet.</div>';
      } else {
        testHistoryEl.innerHTML = [...testRuns].reverse().slice(0, 12).map(c => {
          const st = c.status === 'running' ? 'running' : c.status === 'stopped' ? 'stopped_by_user' : (Number(c.exit_code) === 0 ? 'finished' : 'failed');
          return `
            <div class="p-2 rounded-lg border border-border bg-bg flex items-center justify-between gap-2 text-xs">
              <div class="flex items-center gap-2 min-w-0">
                ${badge(st)}
                <span class="font-mono truncate">$ ${esc(c.command)}</span>
              </div>
              <span class="font-mono text-[11px] text-fg-muted flex-shrink-0">${c.exit_code !== null && c.exit_code !== undefined ? `exit ${c.exit_code}` : '...'}</span>
            </div>
          `;
        }).join('');
      }
    }

    // Logs pane
    const logsEl = document.getElementById('pgWbLogsList');
    if (logsEl) {
      const evs = Array.isArray(s.events) ? s.events.slice(-20).reverse() : [];
      const cmds = Array.isArray(s.terminalCommands) ? s.terminalCommands.slice(-8).reverse() : [];
      const rows = [];
      cmds.forEach(c => {
        const st = c.status === 'running' ? 'running' : c.status === 'stopped' ? 'stopped_by_user' : (Number(c.exit_code) === 0 ? 'finished' : 'failed');
        rows.push(`<div class="px-2.5 py-1.5 rounded bg-bg border border-border flex items-center justify-between gap-2 text-[11px] font-mono"><span class="truncate text-fg">[cmd · ${esc(c.actor || 'user')}] $ ${esc(c.command)}</span>${badge(st)}</div>`);
      });
      evs.forEach(ev => {
        rows.push(`<div class="px-2.5 py-1.5 rounded bg-bg border border-border flex items-center justify-between gap-2 text-[11px] font-mono"><span class="truncate text-fg-muted">[${esc(ev.agent_id || 'system')}] ${esc(ev.event_type || 'event')}</span><span class="text-fg-subtle flex-shrink-0">${esc((ev.created || '').slice(-8))}</span></div>`);
      });
      logsEl.innerHTML = rows.length ? rows.join('') : '<div class="text-xs text-fg-subtle py-2">No project logs yet.</div>';
    }
  }

  function syncPreviewPane() {
    const s = getState();
    const ws = s?.overview?.workspace || {};
    const running = Boolean(ws.preview_running && ws.preview_url);
    const stEl = document.getElementById('pgWbPreviewStatus');
    const urlEl = document.getElementById('pgWbPreviewUrl');
    const iframe = document.getElementById('pgWbPreviewIframe');
    const empty = document.getElementById('pgWbPreviewEmpty');
    if (stEl) stEl.innerHTML = badge(running ? 'running' : 'idle', running ? `Running :${ws.preview_port || '?'}` : 'Stopped');
    if (urlEl) urlEl.textContent = running ? ws.preview_url : 'Preview server stopped';
    if (iframe && empty) {
      if (running) {
        if (iframe.getAttribute('data-url') !== ws.preview_url) {
          iframe.src = ws.preview_url;
          iframe.setAttribute('data-url', ws.preview_url);
        }
        iframe.classList.remove('hidden');
        empty.classList.add('hidden');
      } else {
        iframe.classList.add('hidden');
        iframe.removeAttribute('src');
        iframe.removeAttribute('data-url');
        empty.classList.remove('hidden');
      }
    }
  }

  function refreshWorkbenchViews() {
    syncTerminalMirrors();
    refreshLogsAndTests();
    syncPreviewPane();
  }

  async function runTestsInWorkbench() {
    const s = getState();
    const testCmd = (s?.overview?.settings?.test_command || '').trim();
    if (!testCmd) {
      window.AI_TEAM?.showToast?.('Set a Test Command in Project Settings first', 'warning');
      if (typeof window.switchWorkspaceTab === 'function') window.switchWorkspaceTab('settings');
      return;
    }
    try {
      const res = await fetch('/api/workspace/terminal/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: s.project, command: testCmd, actor: 'user' })
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || 'Failed to launch test command');
      window.AI_TEAM?.showToast?.('Test command started', 'info');
      if (typeof window.fetchTerminalHistory === 'function') await window.fetchTerminalHistory();
      refreshLogsAndTests();
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  function initWorkbench() {
    const s = ensureWbState();
    if (!s) return;
    if (window.innerWidth < 1024) {
      toggleWorkbench(false);
    } else {
      toggleWorkbench(true);
    }
  }

  window.AI_TEAM_WB = {
    initWorkbench,
    toggleWorkbench,
    toggleWorkbenchFullscreen,
    switchWorkbenchPane,
    syncTerminalMirrors,
    refreshLogsAndTests,
    syncPreviewPane,
    refreshWorkbenchViews,
    runQuickTerminalCommand,
    runTestsInWorkbench
  };
})();
