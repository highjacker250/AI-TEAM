/**
 * Modular Playground File Explorer, Search, Multi-Tab Editor, Find/Replace, and Diff View.
 * Uses only existing endpoints:
 *   GET /api/workspace/files?project=&path=
 *   GET /api/workspace/file?project=&path=
 *   POST /api/workspace/file
 *   DELETE /api/workspace/file
 *   POST /api/workspace/mkdir
 *   GET /api/workspace/git?project=
 *   GET /api/live-workspace/files?project=
 */
(function () {
  const MAX_SEARCH_FILES = 80;
  const SKIP_DIRS = new Set(['.git', 'node_modules', '__pycache__', '.venv', 'venv', 'dist', 'build', '.next']);

  function getState() {
    return window.wsState;
  }

  function esc(val) {
    return (window.AI_TEAM && window.AI_TEAM.escapeHtml) ? window.AI_TEAM.escapeHtml(val) : String(val || '');
  }

  function ensureFileState() {
    const s = getState();
    if (!s) return null;
    if (!Array.isArray(s.openTabs)) s.openTabs = [];
    if (!(s.expandedFolders instanceof Set)) s.expandedFolders = new Set();
    if (!(s.folderCache instanceof Map)) s.folderCache = new Map();
    if (typeof s.sidebarMode !== 'string') s.sidebarMode = 'files';
    if (typeof s.editorViewMode !== 'string') s.editorViewMode = 'edit';
    if (typeof s.editorFullscreen !== 'boolean') s.editorFullscreen = false;
    if (typeof s.findCaseSensitive !== 'boolean') s.findCaseSensitive = false;
    if (typeof s.findMatches !== 'object') s.findMatches = [];
    if (typeof s.findIndex !== 'number') s.findIndex = -1;
    return s;
  }

  function getActiveTab() {
    const s = ensureFileState();
    if (!s || !s.openFilePath) return null;
    return s.openTabs.find(t => t.path === s.openFilePath) || null;
  }

  function syncLegacyEditorFields(tab) {
    const s = getState();
    if (!s) return;
    if (!tab) {
      s.openFilePath = '';
      s.editorOriginal = '';
      s.editorDirty = false;
      return;
    }
    s.openFilePath = tab.path;
    s.editorOriginal = tab.savedContent || '';
    s.editorDirty = Boolean(tab.dirty);
  }

  // Mobile Drawer Control
  function togglePgTreeDrawer(forceState) {
    const sidebar = document.getElementById('pgFilesSidebar');
    const backdrop = document.getElementById('pgTreeBackdrop');
    if (!sidebar) return;
    const isOpen = typeof forceState === 'boolean' ? forceState : !sidebar.classList.contains('open');
    sidebar.classList.toggle('open', isOpen);
    if (backdrop) backdrop.classList.toggle('open', isOpen);
    document.body.classList.toggle('pg-drawer-open', isOpen && window.innerWidth < 1024);
  }

  function togglePgEditorFullscreen(forceState) {
    const s = ensureFileState();
    const card = document.getElementById('wsFileEditorCard');
    const btn = document.getElementById('pgEditorFullscreenBtn');
    if (!s || !card) return;
    s.editorFullscreen = typeof forceState === 'boolean' ? forceState : !s.editorFullscreen;
    card.classList.toggle('pg-fullscreen-panel', s.editorFullscreen);
    if (btn) {
      btn.textContent = s.editorFullscreen ? 'Exit Full' : 'Full Screen';
      btn.setAttribute('aria-pressed', String(s.editorFullscreen));
    }
  }

  function switchPgSidebarMode(mode) {
    const s = ensureFileState();
    if (!s) return;
    s.sidebarMode = mode === 'search' ? 'search' : 'files';
    document.getElementById('pgExplorerPane')?.classList.toggle('hidden', s.sidebarMode !== 'files');
    document.getElementById('pgSearchPane')?.classList.toggle('hidden', s.sidebarMode !== 'search');
    document.querySelectorAll('[data-pg-sidebar-tab]').forEach(btn => {
      const active = btn.dataset.pgSidebarTab === s.sidebarMode;
      btn.className = `btn btn-sm flex-1 justify-center ${active ? 'btn-primary' : 'btn-ghost'}`;
    });
    if (s.sidebarMode === 'search') {
      setTimeout(() => document.getElementById('pgCrossFileQuery')?.focus(), 60);
    }
  }

  // Hierarchical Folder Tree
  async function fetchFolderEntries(relPath = '', force = false) {
    const s = ensureFileState();
    if (!s) return [];
    const norm = relPath || '';
    if (!force && s.folderCache.has(norm)) {
      return s.folderCache.get(norm);
    }
    const params = new URLSearchParams({ project: s.project });
    if (norm) params.set('path', norm);
    const res = await fetch(`/api/workspace/files?${params.toString()}`);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    const entries = Array.isArray(data.files) ? data.files : [];
    s.folderCache.set(norm, entries);
    return entries;
  }

  async function toggleTreeFolder(folderPath) {
    const s = ensureFileState();
    if (!s || !folderPath) return;
    if (s.expandedFolders.has(folderPath)) {
      s.expandedFolders.delete(folderPath);
      renderDiskTree();
      return;
    }
    s.expandedFolders.add(folderPath);
    if (!s.folderCache.has(folderPath)) {
      try {
        await fetchFolderEntries(folderPath, true);
      } catch (err) {
        if (window.AI_TEAM?.showToast) window.AI_TEAM.showToast(err.message, 'error');
      }
    }
    renderDiskTree();
  }

  function renderTreeNodesHtml(entries, depth, latestByPath, openPath) {
    const s = ensureFileState();
    return entries.map((item) => {
      const padLeft = 10 + Math.min(depth, 5) * 14;
      if (item.is_dir) {
        const expanded = s.expandedFolders.has(item.path);
        const children = expanded ? (s.folderCache.get(item.path) || null) : null;
        return `
          <div class="space-y-0.5">
            <div class="flex items-center gap-1 rounded-lg bg-bg-tertiary border border-border hover:border-primary-border pr-1.5" style="padding-left: ${padLeft}px;">
              <button type="button" class="pg-tree-row flex-1 min-w-0 text-left py-2 flex items-center gap-1.5 text-primary font-medium" onclick="window.AI_TEAM_PG.toggleTreeFolder('${esc(item.path)}')" aria-expanded="${expanded}">
                <span class="inline-block w-3 text-center text-[10px] text-fg-muted">${expanded ? '▾' : '▸'}</span>
                <span class="truncate">${esc(item.name)}/</span>
              </button>
              <button type="button" class="btn btn-ghost btn-sm px-2 text-[11px]" onclick="window.fetchWorkspaceDiskFiles('${esc(item.path)}')" title="Open folder as root">Open</button>
            </div>
            ${expanded ? (
              children === null
                ? `<div class="text-[11px] text-fg-subtle py-1" style="padding-left: ${padLeft + 18}px;">Loading...</div>`
                : (children.length
                    ? renderTreeNodesHtml(children, depth + 1, latestByPath, openPath)
                    : `<div class="text-[11px] text-fg-subtle py-1" style="padding-left: ${padLeft + 18}px;">Empty folder</div>`)
            ) : ''}
          </div>
        `;
      }
      const attr = latestByPath.get(item.path);
      const tab = s.openTabs.find(t => t.path === item.path);
      const isOpen = openPath === item.path;
      return `
        <button type="button" data-file-path="${esc(item.path)}" style="padding-left: ${padLeft + 6}px;" class="ws-disk-file-btn pg-tree-row w-full text-left pr-2.5 py-2 rounded-lg ${isOpen ? 'bg-primary-subtle border-primary-border' : 'bg-bg border-border'} border hover:border-primary-border flex items-center justify-between gap-2">
          <span class="truncate flex items-center gap-1.5 text-fg">
            ${tab?.dirty ? '<span class="w-1.5 h-1.5 rounded-full bg-warning flex-shrink-0" title="Unsaved edits"></span>' : ''}
            <span class="truncate">${esc(item.name)}</span>
          </span>
          <span class="flex items-center gap-1 flex-shrink-0">
            ${attr ? `<span class="badge badge-primary text-[9px]">${esc(attr)}</span>` : ''}
            <span class="text-[10px] text-fg-subtle">${item.size ?? 0}B</span>
          </span>
        </button>
      `;
    }).join('');
  }

  function renderDiskTree() {
    const s = ensureFileState();
    const tree = document.getElementById('diskFileTree');
    if (!s || !tree) return;
    if (!s.diskFiles.length) {
      tree.innerHTML = window.AI_TEAM?.renderStateBox
        ? window.AI_TEAM.renderStateBox({ kind: 'empty', title: 'Empty Directory', detail: 'Create a file/folder or upload assets into this workspace.' })
        : '<div class="py-3 text-center text-fg-subtle font-sans">Directory is empty.</div>';
      return;
    }
    const latestByPath = new Map();
    (s.fileChanges || []).forEach(fc => latestByPath.set(fc.file_path, fc.agent_id));
    tree.innerHTML = renderTreeNodesHtml(s.diskFiles, 0, latestByPath, s.openFilePath);
    tree.querySelectorAll('.ws-disk-file-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        openWorkspaceFile(btn.dataset.filePath || '');
        if (window.innerWidth < 1024) togglePgTreeDrawer(false);
      });
    });
  }

  async function fetchWorkspaceDiskFiles(pathOverride = null) {
    const s = ensureFileState();
    if (!s) return;
    if (pathOverride !== null) {
      s.currentDiskPath = pathOverride;
      s.folderCache.clear();
      s.expandedFolders.clear();
    } else {
      s.folderCache.delete(s.currentDiskPath || '');
    }
    const tree = document.getElementById('diskFileTree');
    const currentPath = s.currentDiskPath || '';
    const labelEl = document.getElementById('diskPathLabel');
    if (labelEl) labelEl.textContent = currentPath ? `/${currentPath}` : '/';
    document.getElementById('diskUpBtn')?.classList.toggle('hidden', !currentPath);
    if (tree && !s.diskFiles.length) {
      tree.innerHTML = '<div class="py-3 text-center text-fg-muted font-sans text-xs">Loading directory...</div>';
    }

    try {
      const entries = await fetchFolderEntries(currentPath, true);
      s.diskFiles = entries;
      // Refresh already expanded folders cleanly
      const expandedList = Array.from(s.expandedFolders);
      for (const fp of expandedList) {
        try { await fetchFolderEntries(fp, true); } catch {}
      }
      renderDiskTree();
    } catch (err) {
      if (tree) {
        const errInfo = window.AI_TEAM?.classifyApiFailure ? window.AI_TEAM.classifyApiFailure(err, 0, {}) : { title: 'Load Failed', detail: err.message };
        tree.innerHTML = window.AI_TEAM?.renderStateBox
          ? window.AI_TEAM.renderStateBox({ kind: errInfo.kind, title: errInfo.title, detail: err.message || errInfo.detail, retryOnClick: 'fetchWorkspaceDiskFiles()' })
          : `<div class="p-2 rounded bg-error-subtle text-error font-sans">${esc(err.message || 'Unable to load files')}</div>`;
      }
    }
  }

  function navigateDiskDir(idx) {
    const s = getState();
    const item = s?.diskFiles?.[idx];
    if (item?.is_dir) fetchWorkspaceDiskFiles(item.path || '');
  }

  function navigateDiskUp() {
    const s = getState();
    if (!s?.currentDiskPath) return;
    const parts = s.currentDiskPath.split('/').filter(Boolean);
    parts.pop();
    fetchWorkspaceDiskFiles(parts.join('/'));
  }

  async function fetchAgentFileChanges() {
    const s = getState();
    const el = document.getElementById('agentChangesList');
    if (!s || !el) return;
    try {
      const res = await fetch(`/api/live-workspace/files?project=${encodeURIComponent(s.project)}&limit=30`);
      const data = await res.json();
      s.fileChanges = Array.isArray(data.changes) ? data.changes : [];
      if (!s.fileChanges.length) {
        el.innerHTML = '<div class="text-fg-subtle font-sans">No recorded file changes yet.</div>';
        return;
      }
      el.innerHTML = [...s.fileChanges].reverse().slice(0, 12).map(fc => `
        <button type="button" data-file-path="${esc(fc.file_path)}" class="ws-change-file-btn pg-tree-row w-full text-left px-2 py-1.5 rounded bg-bg border border-border hover:border-primary-border flex items-center justify-between gap-2">
          <span class="truncate text-fg">${esc(fc.file_path)}</span>
          <span class="text-[10px] text-primary flex-shrink-0">${esc(fc.agent_id)} · ${esc(fc.change_type)}</span>
        </button>
      `).join('');
      el.querySelectorAll('.ws-change-file-btn').forEach(btn => {
        btn.addEventListener('click', () => {
          openWorkspaceFile(btn.dataset.filePath || '');
          if (window.innerWidth < 1024) togglePgTreeDrawer(false);
        });
      });
    } catch {}
  }

  // Multi-Tab Editor
  function renderEditorTabs() {
    const s = ensureFileState();
    const bar = document.getElementById('pgEditorTabs');
    if (!s || !bar) return;
    if (!s.openTabs.length) {
      bar.innerHTML = '<span class="text-[11px] font-mono text-fg-subtle px-2 py-1.5">No open tabs — pick a file from explorer</span>';
      return;
    }
    bar.innerHTML = s.openTabs.map((tab) => {
      const active = tab.path === s.openFilePath;
      return `
        <div class="pg-tab ${active ? 'active' : ''}" data-tab-path="${esc(tab.path)}">
          <button type="button" class="pg-tab-select flex items-center gap-1.5 min-w-0" onclick="window.AI_TEAM_PG.activateTab('${esc(tab.path)}')" title="${esc(tab.path)}">
            ${tab.dirty ? '<span class="w-1.5 h-1.5 rounded-full bg-warning flex-shrink-0" aria-label="Unsaved"></span>' : ''}
            <span class="truncate max-w-[140px]">${esc(tab.name)}</span>
          </button>
          <button type="button" class="pg-tab-close" onclick="window.AI_TEAM_PG.closeTab('${esc(tab.path)}')" aria-label="Close ${esc(tab.name)}">×</button>
        </div>
      `;
    }).join('');
  }

  function applyTabToEditorDOM(tab, lineHint = null) {
    const s = ensureFileState();
    syncLegacyEditorFields(tab);
    renderEditorTabs();

    const filePathEl = document.getElementById('editorFilePath');
    const dirtyEl = document.getElementById('editorDirtyBadge');
    const attrBadge = document.getElementById('editorAttributionBadge');
    const notice = document.getElementById('editorNotice');
    const ta = document.getElementById('fileEditorTextarea');
    const saveBtn = document.getElementById('editorSaveBtn');
    const discardBtn = document.getElementById('editorDiscardBtn');
    const delBtn = document.getElementById('editorDeleteBtn');
    const diffBtn = document.getElementById('pgDiffToggleBtn');

    if (!tab) {
      if (filePathEl) filePathEl.textContent = 'No file open';
      dirtyEl?.classList.add('hidden');
      attrBadge?.classList.add('hidden');
      notice?.classList.add('hidden');
      if (ta) {
        ta.value = '';
        ta.disabled = true;
      }
      if (saveBtn) saveBtn.disabled = true;
      if (discardBtn) discardBtn.disabled = true;
      if (delBtn) delBtn.disabled = true;
      if (diffBtn) diffBtn.disabled = true;
      renderPgDiffView();
      return;
    }

    if (filePathEl) filePathEl.textContent = tab.path;
    dirtyEl?.classList.toggle('hidden', !tab.dirty);

    if (attrBadge) {
      if (tab.lastChangedBy?.agent_id) {
        attrBadge.textContent = `Last: ${tab.lastChangedBy.agent_id}`;
        attrBadge.classList.remove('hidden');
      } else {
        attrBadge.classList.add('hidden');
      }
    }

    if (tab.isProtectedEnv) {
      if (notice) {
        notice.textContent = 'Protected .env file: manage encrypted values in Project Settings -> Environment Variables.';
        notice.classList.remove('hidden');
      }
      if (ta) { ta.value = tab.content || ''; ta.disabled = true; }
      if (saveBtn) saveBtn.disabled = true;
      if (discardBtn) discardBtn.disabled = true;
      if (delBtn) delBtn.disabled = true;
      if (diffBtn) diffBtn.disabled = true;
    } else if (tab.isBinary) {
      if (notice) {
        notice.textContent = `Binary or large file (${tab.size || 0} bytes) cannot be edited as text.`;
        notice.classList.remove('hidden');
      }
      if (ta) { ta.value = ''; ta.disabled = true; }
      if (saveBtn) saveBtn.disabled = true;
      if (discardBtn) discardBtn.disabled = true;
      if (delBtn) delBtn.disabled = false;
      if (diffBtn) diffBtn.disabled = true;
    } else {
      notice?.classList.add('hidden');
      if (ta) {
        ta.value = tab.content;
        ta.disabled = false;
      }
      if (saveBtn) saveBtn.disabled = !tab.dirty;
      if (discardBtn) discardBtn.disabled = !tab.dirty;
      if (delBtn) delBtn.disabled = false;
      if (diffBtn) diffBtn.disabled = false;
    }

    setPgEditorViewMode(s.editorViewMode);
    if (lineHint && ta && !ta.disabled) {
      jumpTextareaToLine(ta, lineHint);
    }
    if (s.findBarOpen) updateFindMatches(false);
    renderDiskTree();
  }

  function jumpTextareaToLine(ta, lineNum) {
    const lines = String(ta.value || '').split('\n');
    const idx = Math.max(0, Math.min(lines.length - 1, lineNum - 1));
    let offset = 0;
    for (let i = 0; i < idx; i++) offset += lines[i].length + 1;
    const end = offset + lines[idx].length;
    ta.focus();
    ta.setSelectionRange(offset, end);
    const ratio = lines.length ? idx / lines.length : 0;
    ta.scrollTop = Math.max(0, ta.scrollHeight * ratio - ta.clientHeight * 0.3);
  }

  async function openWorkspaceFile(relPath, options = {}) {
    const s = ensureFileState();
    if (!s || !relPath) return;

    const existing = s.openTabs.find(t => t.path === relPath);
    if (existing && !options.reload) {
      applyTabToEditorDOM(existing, options.line || null);
      if (window.innerWidth < 1024 && !s.editorFullscreen) {
        document.getElementById('wsFileEditorCard')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
      return;
    }

    try {
      const res = await fetch(`/api/workspace/file?project=${encodeURIComponent(s.project)}&path=${encodeURIComponent(relPath)}`);
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Failed to read file');

      const tabObj = {
        path: data.path,
        name: data.name || String(data.path).split('/').pop(),
        savedContent: data.content || '',
        content: data.content || '',
        dirty: false,
        size: data.size || 0,
        isBinary: Boolean(data.is_binary),
        isProtectedEnv: Boolean(data.is_protected_env),
        lastChangedBy: data.last_changed_by || null,
        language: data.language || 'text'
      };

      const prevIdx = s.openTabs.findIndex(t => t.path === data.path);
      if (prevIdx >= 0) s.openTabs[prevIdx] = tabObj;
      else s.openTabs.push(tabObj);

      applyTabToEditorDOM(tabObj, options.line || null);
      if (window.innerWidth < 1024 && !s.editorFullscreen) {
        document.getElementById('wsFileEditorCard')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }
    } catch (err) {
      if (window.AI_TEAM?.showToast) window.AI_TEAM.showToast(err.message, 'error');
    }
  }

  function activateTab(relPath) {
    const s = ensureFileState();
    const tab = s?.openTabs.find(t => t.path === relPath);
    if (tab) applyTabToEditorDOM(tab);
  }

  function closeTab(relPath, force = false) {
    const s = ensureFileState();
    const idx = s?.openTabs.findIndex(t => t.path === relPath);
    if (idx === undefined || idx < 0) return;
    const tab = s.openTabs[idx];
    if (tab.dirty && !force) {
      s.pendingCloseTabPath = relPath;
      const lbl = document.getElementById('pgUnsavedTabName');
      if (lbl) lbl.textContent = relPath;
      document.getElementById('pgUnsavedCloseModal')?.classList.add('open');
      return;
    }
    s.openTabs.splice(idx, 1);
    if (s.openFilePath === relPath) {
      const next = s.openTabs[Math.min(idx, s.openTabs.length - 1)] || null;
      applyTabToEditorDOM(next);
    } else {
      renderEditorTabs();
      renderDiskTree();
    }
  }

  function confirmForceCloseTab() {
    const s = ensureFileState();
    document.getElementById('pgUnsavedCloseModal')?.classList.remove('open');
    if (s?.pendingCloseTabPath) {
      const p = s.pendingCloseTabPath;
      s.pendingCloseTabPath = '';
      closeTab(p, true);
    }
  }

  function closeUnsavedTabModal() {
    const s = ensureFileState();
    if (s) s.pendingCloseTabPath = '';
    document.getElementById('pgUnsavedCloseModal')?.classList.remove('open');
  }

  function resetEditorUI() {
    const s = ensureFileState();
    if (s) {
      s.openTabs = [];
      s.openFilePath = '';
      s.editorOriginal = '';
      s.editorDirty = false;
      s.editorViewMode = 'edit';
    }
    applyTabToEditorDOM(null);
  }

  function onEditorInput() {
    const s = ensureFileState();
    const tab = getActiveTab();
    const ta = document.getElementById('fileEditorTextarea');
    if (!s || !tab || !ta) return;
    tab.content = ta.value;
    tab.dirty = tab.content !== tab.savedContent;
    syncLegacyEditorFields(tab);
    document.getElementById('editorDirtyBadge')?.classList.toggle('hidden', !tab.dirty);
    const saveBtn = document.getElementById('editorSaveBtn');
    const discardBtn = document.getElementById('editorDiscardBtn');
    if (saveBtn) saveBtn.disabled = !tab.dirty;
    if (discardBtn) discardBtn.disabled = !tab.dirty;
    renderEditorTabs();
    renderDiskTree();
    if (s.editorViewMode === 'diff') renderPgDiffView();
    if (s.findBarOpen) updateFindMatches(false);
  }

  async function saveCurrentEditorFile() {
    const s = ensureFileState();
    const tab = getActiveTab();
    const ta = document.getElementById('fileEditorTextarea');
    if (!s || !tab || !ta) return;
    const content = ta.value;
    try {
      const res = await fetch('/api/workspace/file', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: s.project, path: tab.path, content, actor: 'user' })
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Failed to save file');
      tab.savedContent = content;
      tab.content = content;
      tab.dirty = false;
      onEditorInput();
      await Promise.all([
        fetchWorkspaceDiskFiles(),
        fetchAgentFileChanges(),
        typeof window.fetchWorkspaceOverview === 'function' ? window.fetchWorkspaceOverview() : Promise.resolve(),
        fetchPgGitStatus()
      ]);
      if (window.AI_TEAM?.showToast) window.AI_TEAM.showToast(`Saved ${tab.path}`, 'success');
    } catch (err) {
      if (window.AI_TEAM?.showToast) window.AI_TEAM.showToast(err.message, 'error');
    }
  }

  function discardEditorChanges() {
    const tab = getActiveTab();
    const ta = document.getElementById('fileEditorTextarea');
    if (!tab || !ta) return;
    ta.value = tab.savedContent;
    onEditorInput();
  }

  // Find & Replace in Active File
  function togglePgFindBar(forceState) {
    const s = ensureFileState();
    const bar = document.getElementById('pgFindReplaceBar');
    if (!s || !bar) return;
    s.findBarOpen = typeof forceState === 'boolean' ? forceState : bar.classList.contains('hidden');
    bar.classList.toggle('hidden', !s.findBarOpen);
    if (s.findBarOpen) {
      const ta = document.getElementById('fileEditorTextarea');
      const findInp = document.getElementById('pgFindInput');
      if (ta && findInp && ta.selectionStart !== ta.selectionEnd) {
        const selected = ta.value.slice(ta.selectionStart, ta.selectionEnd);
        if (selected && selected.length <= 120 && !selected.includes('\n')) findInp.value = selected;
      }
      updateFindMatches(false);
      findInp?.focus();
    }
  }

  function togglePgFindCase() {
    const s = ensureFileState();
    if (!s) return;
    s.findCaseSensitive = !s.findCaseSensitive;
    const btn = document.getElementById('pgFindCaseBtn');
    if (btn) btn.className = `btn btn-sm font-mono ${s.findCaseSensitive ? 'btn-primary' : 'btn-ghost'}`;
    updateFindMatches(true);
  }

  function updateFindMatches(jumpFirst = true) {
    const s = ensureFileState();
    const ta = document.getElementById('fileEditorTextarea');
    const findInp = document.getElementById('pgFindInput');
    const countEl = document.getElementById('pgFindCount');
    if (!s || !ta || !findInp) return;
    const needle = findInp.value || '';
    if (!needle) {
      s.findMatches = [];
      s.findIndex = -1;
      if (countEl) countEl.textContent = '0 / 0';
      return;
    }
    const hay = s.findCaseSensitive ? ta.value : ta.value.toLowerCase();
    const q = s.findCaseSensitive ? needle : needle.toLowerCase();
    const matches = [];
    let pos = 0;
    while (pos <= hay.length && matches.length < 2000) {
      const idx = hay.indexOf(q, pos);
      if (idx < 0) break;
      matches.push({ start: idx, end: idx + needle.length });
      pos = idx + Math.max(1, needle.length);
    }
    s.findMatches = matches;
    if (!matches.length) {
      s.findIndex = -1;
      if (countEl) countEl.textContent = '0 / 0';
      return;
    }
    if (jumpFirst || s.findIndex < 0 || s.findIndex >= matches.length) {
      s.findIndex = 0;
    }
    selectFindMatch(s.findIndex, jumpFirst);
  }

  function selectFindMatch(idx, focusTa = true) {
    const s = ensureFileState();
    const ta = document.getElementById('fileEditorTextarea');
    const countEl = document.getElementById('pgFindCount');
    if (!s || !ta || !s.findMatches.length) return;
    s.findIndex = (idx + s.findMatches.length) % s.findMatches.length;
    const m = s.findMatches[s.findIndex];
    if (focusTa) {
      ta.focus();
      ta.setSelectionRange(m.start, m.end);
    }
    if (countEl) countEl.textContent = `${s.findIndex + 1} / ${s.findMatches.length}`;
  }

  function nextFindMatch() {
    const s = ensureFileState();
    if (!s?.findMatches?.length) updateFindMatches(true);
    else selectFindMatch(s.findIndex + 1, true);
  }

  function prevFindMatch() {
    const s = ensureFileState();
    if (!s?.findMatches?.length) updateFindMatches(true);
    else selectFindMatch(s.findIndex - 1, true);
  }

  function replaceCurrentMatch() {
    const s = ensureFileState();
    const ta = document.getElementById('fileEditorTextarea');
    const rep = document.getElementById('pgReplaceInput')?.value ?? '';
    if (!s || !ta || ta.disabled || !s.findMatches.length || s.findIndex < 0) return;
    const m = s.findMatches[s.findIndex];
    ta.value = ta.value.slice(0, m.start) + rep + ta.value.slice(m.end);
    onEditorInput();
    updateFindMatches(true);
  }

  function replaceAllMatches() {
    const s = ensureFileState();
    const ta = document.getElementById('fileEditorTextarea');
    const findVal = document.getElementById('pgFindInput')?.value || '';
    const rep = document.getElementById('pgReplaceInput')?.value ?? '';
    if (!s || !ta || ta.disabled || !findVal) return;
    const total = s.findMatches.length;
    if (!total) return;
    const flags = s.findCaseSensitive ? 'g' : 'gi';
    const escaped = findVal.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    ta.value = ta.value.replace(new RegExp(escaped, flags), () => rep);
    onEditorInput();
    updateFindMatches(false);
    if (window.AI_TEAM?.showToast) window.AI_TEAM.showToast(`Replaced ${total} occurrence(s)`, 'info');
  }

  // Cross-File Search across Workspace Files
  async function runCrossFileSearch(e) {
    if (e) e.preventDefault();
    const s = ensureFileState();
    const q = (document.getElementById('pgCrossFileQuery')?.value || '').trim();
    const resEl = document.getElementById('pgCrossFileResults');
    const statusEl = document.getElementById('pgCrossFileMeta');
    if (!s || !resEl) return;
    if (!q) {
      resEl.innerHTML = '<div class="text-xs text-fg-subtle py-2">Enter text to search across project files.</div>';
      if (statusEl) statusEl.textContent = '';
      return;
    }

    resEl.innerHTML = '<div class="text-xs text-fg-muted py-2">Scanning workspace text files...</div>';
    try {
      const queue = [''];
      const files = [];
      while (queue.length && files.length < MAX_SEARCH_FILES) {
        const dir = queue.shift();
        const entries = await fetchFolderEntries(dir, false);
        for (const item of entries) {
          if (item.is_dir) {
            if (!SKIP_DIRS.has(item.name)) queue.push(item.path);
          } else {
            files.push(item);
            if (files.length >= MAX_SEARCH_FILES) break;
          }
        }
      }

      const needle = q.toLowerCase();
      const hits = [];
      let scanned = 0;

      for (const f of files) {
        let content = '';
        const openTab = s.openTabs.find(t => t.path === f.path);
        if (openTab) {
          if (openTab.isBinary || openTab.isProtectedEnv) continue;
          content = openTab.content || '';
        } else {
          if ((f.size || 0) > 260000) continue;
          const r = await fetch(`/api/workspace/file?project=${encodeURIComponent(s.project)}&path=${encodeURIComponent(f.path)}`);
          if (!r.ok) continue;
          const d = await r.json().catch(() => ({}));
          if (d.is_binary || d.is_protected_env || !d.content) continue;
          content = d.content;
        }
        scanned += 1;
        const lines = content.split('\n');
        const matchedLines = [];
        for (let i = 0; i < lines.length; i++) {
          if (lines[i].toLowerCase().includes(needle)) {
            matchedLines.push({ line: i + 1, text: lines[i].trim().slice(0, 140) });
            if (matchedLines.length >= 6) break;
          }
        }
        if (matchedLines.length) hits.push({ path: f.path, matches: matchedLines });
      }

      if (statusEl) {
        statusEl.textContent = `${hits.length} file(s) matched · scanned ${scanned} text files (max ${MAX_SEARCH_FILES}; backend grep API pending)`;
      }

      if (!hits.length) {
        resEl.innerHTML = window.AI_TEAM?.renderStateBox
          ? window.AI_TEAM.renderStateBox({ kind: 'empty', title: 'No Matches Found', detail: `Scanned ${scanned} text files for "${q}".` })
          : `<div class="text-xs text-fg-subtle py-2">No matches in ${scanned} files.</div>`;
        return;
      }

      resEl.innerHTML = hits.map(h => `
        <div class="rounded-lg border border-border bg-bg p-2 space-y-1">
          <div class="text-[11px] font-mono font-semibold text-primary truncate">${esc(h.path)}</div>
          ${h.matches.map(m => `
            <button type="button" class="pg-search-hit w-full text-left px-2 py-1.5 rounded hover:bg-bg-hover flex items-start gap-2 text-[11px] font-mono" data-path="${esc(h.path)}" data-line="${m.line}">
              <span class="text-fg-subtle flex-shrink-0">L${m.line}</span>
              <span class="text-fg truncate">${esc(m.text)}</span>
            </button>
          `).join('')}
        </div>
      `).join('');

      resEl.querySelectorAll('.pg-search-hit').forEach(btn => {
        btn.addEventListener('click', () => {
          openWorkspaceFile(btn.dataset.path || '', { line: Number(btn.dataset.line || 1) });
          if (window.innerWidth < 1024) togglePgTreeDrawer(false);
        });
      });
    } catch (err) {
      resEl.innerHTML = `<div class="text-xs text-error p-2">${esc(err.message || 'Search failed')}</div>`;
    }
  }

  // Diff View + Git Status
  function computeLineDiff(beforeText, afterText) {
    const a = String(beforeText || '').split('\n');
    const b = String(afterText || '').split('\n');
    const maxLen = Math.max(a.length, b.length);
    if (maxLen > 800) {
      return { tooLarge: true, added: 0, removed: 0, rows: [] };
    }
    const rows = [];
    let i = 0;
    let j = 0;
    let added = 0;
    let removed = 0;
    while (i < a.length || j < b.length) {
      if (i < a.length && j < b.length && a[i] === b[j]) {
        rows.push({ type: 'ctx', lineA: i + 1, lineB: j + 1, text: a[i] });
        i += 1;
        j += 1;
      } else {
        const nextB = j < b.length ? a.slice(i + 1, i + 8).indexOf(b[j]) : -1;
        const nextA = i < a.length ? b.slice(j + 1, j + 8).indexOf(a[i]) : -1;
        if (nextB >= 0 && (nextA < 0 || nextB <= nextA)) {
          for (let k = 0; k <= nextB; k++) {
            rows.push({ type: 'del', lineA: i + 1, lineB: '', text: a[i] });
            removed += 1;
            i += 1;
          }
        } else if (nextA >= 0) {
          for (let k = 0; k <= nextA; k++) {
            rows.push({ type: 'add', lineA: '', lineB: j + 1, text: b[j] });
            added += 1;
            j += 1;
          }
        } else {
          if (i < a.length) {
            rows.push({ type: 'del', lineA: i + 1, lineB: '', text: a[i] });
            removed += 1;
            i += 1;
          }
          if (j < b.length) {
            rows.push({ type: 'add', lineA: '', lineB: j + 1, text: b[j] });
            added += 1;
            j += 1;
          }
        }
      }
    }
    return { tooLarge: false, added, removed, rows };
  }

  function setPgEditorViewMode(mode) {
    const s = ensureFileState();
    if (!s) return;
    s.editorViewMode = mode === 'diff' ? 'diff' : 'edit';
    document.getElementById('pgEditorBodyWrap')?.classList.toggle('hidden', s.editorViewMode === 'diff');
    document.getElementById('pgDiffContainer')?.classList.toggle('hidden', s.editorViewMode !== 'diff');
    const editBtn = document.getElementById('pgEditModeBtn');
    const diffBtn = document.getElementById('pgDiffToggleBtn');
    if (editBtn) editBtn.className = `btn btn-sm ${s.editorViewMode === 'edit' ? 'btn-primary' : 'btn-ghost'}`;
    if (diffBtn) diffBtn.className = `btn btn-sm ${s.editorViewMode === 'diff' ? 'btn-primary' : 'btn-ghost'}`;
    if (s.editorViewMode === 'diff') {
      renderPgDiffView();
      fetchPgGitStatus();
    }
  }

  function renderPgDiffView() {
    const tab = getActiveTab();
    const el = document.getElementById('pgBufferDiffBody');
    const statsEl = document.getElementById('pgDiffStatsBadge');
    if (!el) return;
    if (!tab) {
      if (statsEl) statsEl.textContent = 'No file selected';
      el.innerHTML = '<div class="text-xs text-fg-subtle p-3">Open a workspace file to inspect local edits or git status.</div>';
      return;
    }
    if (!tab.dirty) {
      if (statsEl) statsEl.textContent = 'No unsaved edits';
      el.innerHTML = '<div class="text-xs text-fg-muted p-3">Current editor buffer matches the saved file on disk. Edit the file in <strong>Code</strong> mode to compare unsaved hunks here.</div>';
      return;
    }
    const diff = computeLineDiff(tab.savedContent, tab.content);
    if (diff.tooLarge) {
      if (statsEl) statsEl.textContent = 'Large file (>800 lines)';
      el.innerHTML = '<div class="text-xs text-warning-fg p-3">File exceeds 800 lines; local line-diff preview paused to keep mobile scrolling responsive.</div>';
      return;
    }
    if (statsEl) statsEl.textContent = `+${diff.added} / -${diff.removed}`;
    const changed = diff.rows.filter((r, idx) => {
      if (r.type !== 'ctx') return true;
      for (let k = Math.max(0, idx - 2); k <= Math.min(diff.rows.length - 1, idx + 2); k++) {
        if (diff.rows[k].type !== 'ctx') return true;
      }
      return false;
    });
    if (!changed.length) {
      el.innerHTML = '<div class="text-xs text-fg-muted p-3">Whitespace/buffer clean.</div>';
      return;
    }
    el.innerHTML = changed.map(r => {
      const cls = r.type === 'add'
        ? 'bg-success-subtle text-success-fg'
        : r.type === 'del'
          ? 'bg-error-subtle text-error-fg'
          : 'text-fg-muted';
      const sign = r.type === 'add' ? '+' : r.type === 'del' ? '-' : ' ';
      return `<div class="px-2.5 py-0.5 font-mono text-[11px] whitespace-pre-wrap break-all ${cls}"><span class="inline-block w-8 text-fg-subtle select-none">${r.lineA || ''}</span><span class="inline-block w-8 text-fg-subtle select-none">${r.lineB || ''}</span><span class="select-none mr-1">${sign}</span>${esc(r.text)}</div>`;
    }).join('');
  }

  async function fetchPgGitStatus() {
    const s = ensureFileState();
    const box = document.getElementById('pgGitSummaryBox');
    if (!s || !box) return;
    box.innerHTML = '<div class="text-xs text-fg-muted">Checking /api/workspace/git...</div>';
    try {
      const res = await fetch(`/api/workspace/git?project=${encodeURIComponent(s.project)}`);
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || `HTTP ${res.status}`);
      if (!d.initialized) {
        box.innerHTML = `
          <div class="text-xs text-fg-muted">Git is not initialized in <span class="font-mono">${esc(s.project)}</span>.
            <button type="button" class="btn btn-secondary btn-sm ml-2" onclick="initProjectGit().then(window.AI_TEAM_PG.fetchPgGitStatus)">Initialize Git</button>
          </div>`;
        return;
      }
      const statusLines = Array.isArray(d.status_lines) ? d.status_lines : [];
      box.innerHTML = `
        <div class="space-y-1.5 text-xs">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <span class="font-mono text-fg">Branch: <strong>${esc(d.branch || 'unknown')}</strong></span>
            ${window.AI_TEAM?.renderStatusBadge ? window.AI_TEAM.renderStatusBadge('backend_pending', 'Git Diff Endpoint Pending (Contract 5)') : '<span class="badge badge-warning">Git Diff Endpoint Pending</span>'}
          </div>
          <div class="font-mono text-[11px] bg-bg p-2 rounded border border-border max-h-28 overflow-y-auto">${statusLines.length ? statusLines.map(l => `<div>${esc(l)}</div>`).join('') : 'Working tree clean (no modified/untracked files)'}</div>
          <p class="text-[11px] text-fg-subtle"><code>GET /api/workspace/git</code> returns branch, short status, and recent commits. Repository patch diff awaits backend Contract 5 (<code>/api/workspace/git/diff</code>).</p>
        </div>
      `;
    } catch (err) {
      box.innerHTML = `<div class="text-xs text-error">${esc(err.message || 'Unable to inspect git status')}</div>`;
    }
  }

  // Export clean modular API + bind legacy global functions expected by existing buttons/scripts
  window.AI_TEAM_PG = {
    toggleTreeDrawer: togglePgTreeDrawer,
    toggleEditorFullscreen: togglePgEditorFullscreen,
    switchSidebarMode: switchPgSidebarMode,
    toggleTreeFolder,
    activateTab,
    closeTab,
    confirmForceCloseTab,
    closeUnsavedTabModal,
    setEditorViewMode: setPgEditorViewMode,
    toggleFindBar: togglePgFindBar,
    toggleFindCase: togglePgFindCase,
    updateFindMatches,
    nextFindMatch,
    prevFindMatch,
    replaceCurrentMatch,
    replaceAllMatches,
    runCrossFileSearch,
    fetchPgGitStatus
  };

  window.fetchWorkspaceDiskFiles = fetchWorkspaceDiskFiles;
  window.navigateDiskDir = navigateDiskDir;
  window.navigateDiskUp = navigateDiskUp;
  window.fetchAgentFileChanges = fetchAgentFileChanges;
  window.resetEditorUI = resetEditorUI;
  window.openWorkspaceFile = openWorkspaceFile;
  window.onEditorInput = onEditorInput;
  window.saveCurrentEditorFile = saveCurrentEditorFile;
  window.discardEditorChanges = discardEditorChanges;
})();
