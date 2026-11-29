/**
 * Modular Workspace Labs for Git Center, Test Center, Browser Lab, and Website/App Inspector.
 * Uses only real existing backend endpoints and clearly marks Contract 5/10/13/14 backend gaps.
 */
(function () {
  function esc(val) {
    return (window.AI_TEAM && window.AI_TEAM.escapeHtml) ? window.AI_TEAM.escapeHtml(val) : String(val || '');
  }

  function badge(status, label) {
    return (window.AI_TEAM && window.AI_TEAM.renderStatusBadge)
      ? window.AI_TEAM.renderStatusBadge(status, label)
      : `<span class="badge badge-neutral">${esc(label || status)}</span>`;
  }

  // ============================================================
  // 1. GIT CENTER PANEL (Real /api/workspace/git + Contract 5)
  // ============================================================
  async function mountGitCenter(host, project) {
    if (!host) return;
    const proj = project || 'General';
    host.innerHTML = window.AI_TEAM?.renderStateBox
      ? window.AI_TEAM.renderStateBox({ kind: 'loading', title: `Loading Git Repository (${proj})...` })
      : '<div class="text-xs text-fg-muted py-4">Loading Git status...</div>';

    let gitData = null;
    let gitErr = '';
    try {
      const res = await fetch(`/api/workspace/git?project=${encodeURIComponent(proj)}`);
      gitData = await res.json().catch(() => ({}));
      if (!res.ok) gitErr = gitData.error || `HTTP ${res.status}`;
    } catch (e) {
      gitErr = e.message || 'Network error';
    }

    const statusLines = Array.isArray(gitData?.status_lines) ? gitData.status_lines : [];
    const commits = Array.isArray(gitData?.recent_commits) ? gitData.recent_commits : [];
    const initialized = Boolean(gitData?.initialized);

    host.innerHTML = `
      <div class="space-y-4 text-xs">
        <div class="rounded-xl border border-warning/40 bg-warning-subtle px-4 py-3 text-warning-fg space-y-1">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <strong>Secret-Scan Push Gate &amp; Contract 5 Status</strong>
            ${badge('backend_pending', 'Stage / Commit / Diff / Push: Backend Pending')}
          </div>
          <p><code>GET /api/workspace/git</code> and <code>POST /api/workspace/git/init</code> are real &amp; active. Stage, Commit, Diff, Branch switching, GitHub OAuth, and Secret-Scanned Push remain blocked cleanly until Claude ships Contract 5.</p>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
          <section class="card lg:col-span-7 overflow-hidden">
            <div class="card-header px-4 py-3 flex items-center justify-between gap-2 flex-wrap">
              <div>
                <h3 class="text-sm font-display font-semibold text-fg">Repository Status — ${esc(proj)}</h3>
                <p class="text-[11px] font-mono text-fg-muted">${esc(gitData?.workspace_path || `workspaces/${proj}`)}</p>
              </div>
              <div class="flex items-center gap-1.5">
                <button type="button" class="btn btn-secondary btn-sm" onclick="window.AI_TEAM_LABS.mountGitCenter(document.getElementById('${esc(host.id)}'), '${esc(proj)}')">Refresh</button>
                ${!initialized && !gitErr ? `<button type="button" class="btn btn-primary btn-sm" onclick="window.AI_TEAM_LABS.initGit('${esc(proj)}', '${esc(host.id)}')">Initialize Git</button>` : ''}
              </div>
            </div>
            <div class="card-body space-y-3">
              ${gitErr ? (window.AI_TEAM?.renderStateBox ? window.AI_TEAM.renderStateBox({ kind: 'error', title: 'Git Check Failed', detail: gitErr }) : esc(gitErr)) : !initialized ? `
                <div class="p-3 rounded-lg border border-border bg-bg-tertiary text-fg-muted">No <code>.git</code> repository initialized in this project yet. Click <strong>Initialize Git</strong> to run real <code>git init</code>.</div>
              ` : `
                <div class="flex items-center gap-2 flex-wrap">
                  ${badge('online', `Branch: ${gitData.branch || 'main'}`)}
                  <span class="badge ${statusLines.length ? 'badge-warning' : 'badge-success'} font-mono">${statusLines.length ? `${statusLines.length} changed paths` : 'Working tree clean'}</span>
                </div>
                <div>
                  <div class="text-xs font-medium text-fg-muted mb-1">Working tree (git status --short)</div>
                  <pre class="p-2.5 rounded-lg border border-border bg-bg font-mono text-[11px] max-h-48 overflow-auto">${statusLines.length ? esc(statusLines.join('\n')) : '(clean working tree)'}</pre>
                </div>
                <div>
                  <div class="text-xs font-medium text-fg-muted mb-1">Recent commits</div>
                  <pre class="p-2.5 rounded-lg border border-border bg-bg font-mono text-[11px] max-h-36 overflow-auto">${commits.length ? esc(commits.join('\n')) : '(no commits yet)'}</pre>
                </div>
              `}
            </div>
          </section>

          <section class="card lg:col-span-5 overflow-hidden">
            <div class="card-header px-4 py-3 flex items-center justify-between gap-2">
              <h3 class="text-sm font-display font-semibold text-fg">Stage, Commit &amp; Secret-Scanned Push</h3>
              <span class="badge badge-warning">Contract 5</span>
            </div>
            <div class="card-body space-y-3">
              <div>
                <label class="block text-fg-muted mb-1" for="labGitCommitMsg">Commit Message</label>
                <input id="labGitCommitMsg" type="text" class="form-input text-xs" placeholder="feat: implement verified changes">
              </div>
              <div class="flex flex-wrap gap-2">
                <button type="button" class="btn btn-secondary btn-sm" disabled title="Contract 5 /api/projects/<id>/git/stage pending">Stage Files</button>
                <button type="button" class="btn btn-secondary btn-sm" disabled title="Contract 5 /api/projects/<id>/git/commit pending">Commit</button>
              </div>
              <div class="pt-2 border-t border-border space-y-2">
                <div class="font-semibold text-fg">Remote Push Safety Gate</div>
                <div id="labGitScanBox" class="p-2.5 rounded-lg bg-bg-tertiary border border-border text-fg-muted">Push stays locked until backend secret scan passes cleanly and owner confirms.</div>
                <div class="flex flex-wrap gap-2">
                  <button type="button" class="btn btn-secondary btn-sm" onclick="window.AI_TEAM_LABS.probeSecretScan('${esc(proj)}')">Run Secret Scan</button>
                  <button type="button" id="labGitPushBtn" class="btn btn-primary btn-sm" disabled title="Blocked until secret scan passes cleanly">Push to Remote</button>
                </div>
              </div>
            </div>
          </section>
        </div>
      </div>
    `;
  }

  async function initGit(proj, hostId) {
    try {
      const res = await fetch('/api/workspace/git/init', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: proj })
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || `HTTP ${res.status}`);
      window.AI_TEAM?.showToast?.('Git repository initialized', 'success');
      await mountGitCenter(document.getElementById(hostId), proj);
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  async function probeSecretScan(proj) {
    const box = document.getElementById('labGitScanBox');
    const pushBtn = document.getElementById('labGitPushBtn');
    if (pushBtn) pushBtn.disabled = true;
    if (!box) return;
    box.textContent = 'Probing backend secret scan...';
    try {
      const res = await fetch(`/api/projects/${encodeURIComponent(proj)}/git/secret-scan`, { method: 'POST' });
      const d = await res.json().catch(() => ({}));
      if (res.status === 404 || res.status === 405 || res.status === 501) {
        box.innerHTML = `<span class="text-warning-fg">Backend secret-scan endpoint pending (HTTP ${res.status}). Push remains disabled.</span>`;
        return;
      }
      if (!res.ok || d.blocked) {
        box.innerHTML = `<span class="text-error-fg">Blocked: ${esc(d.error || 'Secret scan detected findings or failed')}</span>`;
        return;
      }
      box.innerHTML = `<span class="text-success-fg">Secret scan clean. Ready for explicit owner push confirmation.</span>`;
      if (pushBtn) {
        pushBtn.disabled = false;
        pushBtn.onclick = () => window.AI_TEAM?.showToast?.('Explicit push confirmation required via Contract 5 /git/push', 'info');
      }
    } catch (err) {
      box.innerHTML = `<span class="text-error-fg">${esc(err.message)}</span>`;
    }
  }

  // ============================================================
  // 2. TEST CENTER PANEL (Real test_command + /api/workspace/terminal + Contract 10)
  // ============================================================
  async function mountTestCenter(host, project) {
    if (!host) return;
    const proj = project || 'General';
    host.innerHTML = window.AI_TEAM?.renderStateBox
      ? window.AI_TEAM.renderStateBox({ kind: 'loading', title: `Loading Test Center (${proj})...` })
      : '<div class="text-xs text-fg-muted py-4">Loading tests...</div>';

    const [settingsRes, termRes] = await Promise.all([
      fetch(`/api/workspace/settings?project=${encodeURIComponent(proj)}`).catch(() => null),
      fetch(`/api/workspace/terminal?project=${encodeURIComponent(proj)}&limit=40`).catch(() => null)
    ]);

    const settingsData = (settingsRes && settingsRes.ok) ? await settingsRes.json().catch(() => ({})) : {};
    const termData = (termRes && termRes.ok) ? await termRes.json().catch(() => ({})) : {};
    const configuredTestCmd = (settingsData.test_command || '').trim();
    const commands = Array.isArray(termData.commands) ? termData.commands : [];
    const testRuns = commands.filter(c => /test|pytest|vitest|jest|mocha|unittest|check/i.test(String(c.command || '')));
    const latestRun = testRuns[testRuns.length - 1] || null;

    const passedCount = testRuns.filter(c => c.status === 'completed' && Number(c.exit_code) === 0).length;
    const failedCount = testRuns.filter(c => c.status === 'failed' || (c.status === 'completed' && Number(c.exit_code) !== 0)).length;

    host.innerHTML = `
      <div class="space-y-4 text-xs">
        <div class="rounded-xl border border-info/30 bg-bg-elevated px-4 py-3 text-fg-muted flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div>
            <strong class="text-fg">Real Execution + Honest Suite Status:</strong> Launches your project's configured test command via <code>POST /api/workspace/terminal/run</code> and inspects exit codes without hiding failures. Structured pytest suite/coverage breakdown awaits <span class="badge badge-warning">Contract 10 Backend Pending</span>.
          </div>
          <button type="button" class="btn btn-secondary btn-sm flex-shrink-0" onclick="window.AI_TEAM_LABS.mountTestCenter(document.getElementById('${esc(host.id)}'), '${esc(proj)}')">Refresh</button>
        </div>

        <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 tabular-nums">
          <div class="card p-3">
            <div class="text-fg-muted">Test Runs Recorded</div>
            <div class="text-xl font-display font-semibold text-fg mt-1">${testRuns.length}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">Passed (exit 0)</div>
            <div class="text-xl font-display font-semibold text-success-fg mt-1">${passedCount}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">Failed / Non-Zero</div>
            <div class="text-xl font-display font-semibold text-error-fg mt-1">${failedCount}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">Coverage / XFail API</div>
            <div class="mt-1">${badge('backend_pending', 'Contract 10')}</div>
          </div>
        </div>

        <section class="card overflow-hidden">
          <div class="card-header px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div class="min-w-0">
              <h3 class="text-sm font-display font-semibold text-fg">Run Test Command</h3>
              <p class="text-[11px] font-mono text-primary truncate">${esc(configuredTestCmd || 'No default test_command set in Project Settings')}</p>
            </div>
            <button type="button" class="btn btn-primary btn-sm" ${configuredTestCmd ? '' : 'disabled title="Configure test_command in Project Settings or enter a command below"'} onclick="window.AI_TEAM_LABS.runTestCmd('${esc(proj)}', '${esc(host.id)}', '${esc(configuredTestCmd)}')">Run Default Suite</button>
          </div>
          <div class="card-body space-y-3">
            <form class="flex flex-col sm:flex-row gap-2" onsubmit="window.AI_TEAM_LABS.runCustomTestForm(event, '${esc(proj)}', '${esc(host.id)}')">
              <input id="labCustomTestCmd" type="text" class="form-input font-mono text-xs flex-1" value="${esc(configuredTestCmd)}" placeholder="e.g. python3 -m pytest tests -q">
              <button type="submit" class="btn btn-secondary btn-sm flex-shrink-0">Run Custom Command</button>
            </form>

            <div class="grid grid-cols-1 lg:grid-cols-12 gap-3 items-start">
              <div class="lg:col-span-5 space-y-1.5 max-h-72 overflow-y-auto">
                <div class="text-xs font-medium text-fg-muted">Execution history</div>
                ${testRuns.length ? [...testRuns].reverse().map(c => {
                  const st = c.status === 'running' ? 'running' : c.status === 'stopped' ? 'stopped_by_user' : (Number(c.exit_code) === 0 ? 'finished' : 'failed');
                  return `
                    <button type="button" class="w-full text-left p-2.5 rounded-lg border border-border bg-bg-tertiary hover:border-primary-border flex items-center justify-between gap-2" onclick="window.AI_TEAM_LABS.inspectTestOutput('${esc(proj)}', ${Number(c.id)})">
                      <div class="min-w-0">
                        <div class="flex items-center gap-1.5">${badge(st)}<span class="font-mono text-fg truncate">$ ${esc(c.command)}</span></div>
                        <div class="text-[10px] font-mono text-fg-subtle mt-0.5">${esc(c.started || '')} · by ${esc(c.actor || 'user')}</div>
                      </div>
                      <span class="font-mono text-[11px] text-fg-muted flex-shrink-0">${c.exit_code !== null && c.exit_code !== undefined ? `exit ${c.exit_code}` : '...'}</span>
                    </button>
                  `;
                }).join('') : '<div class="text-fg-muted py-3">No test executions recorded in this project yet.</div>'}
              </div>

              <div class="lg:col-span-7 rounded-xl border border-border bg-bg overflow-hidden">
                <div class="px-3 py-2 bg-bg-elevated border-b border-border flex items-center justify-between gap-2 text-[11px] font-mono">
                  <span id="labTestSelectedCmd" class="truncate text-fg">${latestRun ? `$ ${esc(latestRun.command)}` : 'Select a run to inspect logs'}</span>
                  <span id="labTestSelectedExit" class="text-fg-muted">${latestRun && latestRun.exit_code !== null ? `Exit: ${latestRun.exit_code}` : ''}</span>
                </div>
                <pre id="labTestOutputPre" class="p-3 font-mono text-xs text-fg overflow-auto whitespace-pre-wrap break-words max-h-72 min-h-[180px]">${esc(latestRun?.output || 'No test log output selected.')}</pre>
              </div>
            </div>
          </div>
        </section>
      </div>
    `;
  }

  async function runTestCmd(proj, hostId, cmd) {
    if (!cmd) return;
    try {
      const res = await fetch('/api/workspace/terminal/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: proj, command: cmd, actor: 'user' })
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || 'Test launch failed');
      window.AI_TEAM?.showToast?.('Test run launched', 'info');
      setTimeout(() => mountTestCenter(document.getElementById(hostId), proj), 800);
    } catch (err) {
      window.AI_TEAM?.showToast?.(err.message, 'error');
    }
  }

  function runCustomTestForm(e, proj, hostId) {
    e.preventDefault();
    const cmd = (document.getElementById('labCustomTestCmd')?.value || '').trim();
    runTestCmd(proj, hostId, cmd);
  }

  async function inspectTestOutput(proj, cmdId) {
    const outEl = document.getElementById('labTestOutputPre');
    const cmdEl = document.getElementById('labTestSelectedCmd');
    const exitEl = document.getElementById('labTestSelectedExit');
    if (!outEl) return;
    try {
      const res = await fetch(`/api/workspace/terminal/output?project=${encodeURIComponent(proj)}&command_id=${encodeURIComponent(cmdId)}`);
      const d = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(d.error || `HTTP ${res.status}`);
      if (cmdEl) cmdEl.textContent = `$ ${d.command || ''}`;
      if (exitEl) exitEl.textContent = d.exit_code !== null && d.exit_code !== undefined ? `Exit: ${d.exit_code}` : d.status;
      outEl.textContent = d.output || '(no output)';
    } catch (err) {
      outEl.textContent = err.message;
    }
  }

  // ============================================================
  // 3. BROWSER LAB & WEBSITE/APP INSPECTOR (Contracts 13 & 14)
  // ============================================================
  function mountBrowserAndInspectorLabs(host, project) {
    if (!host) return;
    const proj = project || 'General';
    host.innerHTML = `
      <div class="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start text-xs">
        <!-- Left: Browser Lab & Responsive Viewport Testing -->
        <section class="card lg:col-span-5 overflow-hidden">
          <div class="card-header px-4 py-3 flex items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-display font-semibold text-fg">Browser Lab &amp; Remote CDP</h3>
              <p class="text-[11px] text-fg-muted">Termux Android lacks local Chromium/Playwright — Remote CDP worker required.</p>
            </div>
            ${badge('backend_pending', 'Contract 13')}
          </div>
          <div class="card-body space-y-3">
            <div class="rounded-lg border border-warning/40 bg-warning-subtle p-3 text-warning-fg space-y-1">
              <div class="font-semibold">Honest Host Capability Check</div>
              <p>Local Chromium &amp; Playwright headless browser cannot run natively on Android/Termux. Live screenshots, DOM snapshots &amp; browser console capture await Remote CDP Worker integration (never faked).</p>
            </div>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn btn-primary btn-sm" onclick="window.switchWorkspaceTab?.('preview')">Open Local App Preview</button>
              <button type="button" class="btn btn-secondary btn-sm" disabled title="Contract 13 /api/browser-lab/sessions pending">Connect Remote CDP Worker</button>
            </div>
          </div>
        </section>

        <!-- Right: Website/App Inspector + Build-Me-A Clean-Room Spec Builder -->
        <section class="card lg:col-span-7 overflow-hidden">
          <div class="card-header px-4 py-3 flex items-center justify-between gap-2">
            <div>
              <h3 class="text-sm font-display font-semibold text-fg">Website / App Inspector &amp; Clean-Room Delta</h3>
              <p class="text-[11px] text-fg-muted">Public/authorized references only. Separates Observed Facts, Inferences &amp; Unknowns.</p>
            </div>
            ${badge('backend_pending', 'Contract 14')}
          </div>
          <div class="card-body space-y-3">
            <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <label class="block text-fg-muted mb-1" for="labInspUrl">Authorized Reference URL</label>
                <input id="labInspUrl" type="url" class="form-input text-xs" placeholder="https://example.com">
              </div>
              <div>
                <label class="block text-fg-muted mb-1" for="labInspProduct">Or Clean-Room Reference Mode ("Build me a ...")</label>
                <input id="labInspProduct" type="text" class="form-input text-xs" placeholder="e.g. storefront catalog with cart &amp; admin">
              </div>
            </div>
            <div>
              <label class="block text-fg-muted mb-1" for="labInspCustom">Custom Owner Requirements (Always Takes Priority Over Reference)</label>
              <textarea id="labInspCustom" rows="2" class="form-input text-xs" placeholder="Specify custom architecture, UI style, auth rules, and mobile priorities for ${esc(proj)}..."></textarea>
            </div>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn btn-primary btn-sm" onclick="window.AI_TEAM_LABS.runInspectorProbe('${esc(proj)}')">Analyze Reference (/api/inspector/analyze)</button>
              <button type="button" class="btn btn-secondary btn-sm" onclick="window.AI_TEAM_LABS.exportCleanRoomSpec('${esc(proj)}')">Copy Clean-Room Spec</button>
            </div>
            <div id="labInspResultBox" class="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
              <div class="p-2.5 rounded-lg border border-border bg-bg-tertiary"><div class="font-semibold text-success-fg mb-1">Observed Facts</div><div id="labInspFacts" class="text-fg-muted">None scanned yet (no fabricated observations).</div></div>
              <div class="p-2.5 rounded-lg border border-border bg-bg-tertiary"><div class="font-semibold text-primary mb-1">Inferences</div><div id="labInspInf" class="text-fg-muted">Derived only from verified response headers/DOM or custom brief.</div></div>
              <div class="p-2.5 rounded-lg border border-border bg-bg-tertiary"><div class="font-semibold text-warning-fg mb-1">Unknowns</div><div id="labInspUnknown" class="text-fg-muted">Auth-gated flows, private backend APIs, proprietary assets.</div></div>
            </div>
          </div>
        </section>
      </div>
    `;
  }

  async function runInspectorProbe(proj) {
    const url = (document.getElementById('labInspUrl')?.value || '').trim();
    const productRef = (document.getElementById('labInspProduct')?.value || '').trim();
    const custom = (document.getElementById('labInspCustom')?.value || '').trim();
    const factsEl = document.getElementById('labInspFacts');
    if (!url) {
      window.AI_TEAM?.showToast?.('Enter an authorized URL to probe /api/inspector/analyze', 'warning');
      return;
    }
    if (factsEl) factsEl.textContent = 'Probing /api/inspector/analyze...';
    try {
      const res = await fetch('/api/inspector/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: proj, url, reference_product: productRef, custom_requirements: custom, tier: 'tier1' })
      });
      const d = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (factsEl) {
          factsEl.innerHTML = `<span class="text-warning-fg">Endpoint pending (HTTP ${res.status}): Contract 14 backend needed before live URL scan can execute.</span>`;
        }
        return;
      }
      if (factsEl) factsEl.textContent = JSON.stringify(d.observed || d, null, 2);
    } catch (err) {
      if (factsEl) factsEl.textContent = err.message;
    }
  }

  function exportCleanRoomSpec(proj) {
    const url = (document.getElementById('labInspUrl')?.value || '').trim();
    const refProd = (document.getElementById('labInspProduct')?.value || '').trim();
    const custom = (document.getElementById('labInspCustom')?.value || '').trim();
    const md = [
      `# Clean-Room Build Specification — ${proj}`,
      `- Reference URL (Public/Authorized Only): ${url || 'None provided'}`,
      `- Equivalent Mode: ${refProd || 'Custom specification'}`,
      `- Clean-Room Rule: No copying of proprietary code, brand trademarks, or private assets.`,
      ``,
      `## Owner Custom Requirements (Priority)`,
      custom || '(Add custom requirements above)',
      ``,
      `## Epistemic Separation`,
      `- Observed Facts: Backend Contract 14 (/api/inspector/analyze) pending.`,
      `- Inferences: Pending factual capture.`,
      `- Unknowns: Private APIs, backend database internals, authenticated screens.`
    ].join('\n');
    window.AI_TEAM?.copyText?.(md, 'Clean-Room specification copied');
  }

  window.AI_TEAM_LABS = {
    mountGitCenter,
    initGit,
    probeSecretScan,
    mountTestCenter,
    runTestCmd,
    runCustomTestForm,
    inspectTestOutput,
    mountBrowserAndInspectorLabs,
    runInspectorProbe,
    exportCleanRoomSpec
  };
})();
