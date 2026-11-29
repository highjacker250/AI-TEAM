/**
 * Modular MCP & Tools Center controller.
 * Reusable in both standalone /mcp-center and /skills?tab=mcp.
 * Probes real existing endpoints (/api/tools*, /api/skills) and Contract 9 (/api/mcp/*).
 * Never fakes tool invocation or server running status.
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

  const BUILTIN_MCP_DEFS = [
    {
      tool_id: 'read_file',
      name: 'Read Workspace File',
      server: 'builtin-filesystem',
      risk: 'low',
      description: 'Read a file inside workspace containment (built-in core/mcp_registry.py handler).',
      input_schema: { path: 'string (relative workspace path)' },
      output_schema: { content: 'string', size: 'integer' }
    },
    {
      tool_id: 'write_file',
      name: 'Write Workspace File',
      server: 'builtin-filesystem',
      risk: 'medium',
      description: 'Create or update a workspace file (requires containment & .env protection).',
      input_schema: { path: 'string', content: 'string' },
      output_schema: { ok: 'boolean', bytes: 'integer' }
    },
    {
      tool_id: 'list_files',
      name: 'List Workspace Files',
      server: 'builtin-filesystem',
      risk: 'low',
      description: 'List directory contents cleanly inside project root.',
      input_schema: { path: 'string (optional)' },
      output_schema: { files: 'array' }
    }
  ];

  async function mount(container, opts = {}) {
    if (!container) return;
    const project = opts.project || (window.AI_TEAM?.getActiveProject ? window.AI_TEAM.getActiveProject() : 'General');

    container.innerHTML = window.AI_TEAM?.renderStateBox
      ? window.AI_TEAM.renderStateBox({ kind: 'loading', title: 'Checking MCP Servers & Tool Registry...' })
      : '<div class="text-xs text-fg-muted py-4">Loading MCP Center...</div>';

    const [toolsRes, mcpServersRes, mcpToolsRes, skillsRes] = await Promise.all([
      fetch('/api/tools?enabled=false').catch(() => null),
      fetch(`/api/mcp/servers?project=${encodeURIComponent(project)}`).catch(() => null),
      fetch(`/api/mcp/tools?project=${encodeURIComponent(project)}`).catch(() => null),
      fetch('/api/skills').catch(() => null)
    ]);

    let toolsError = '';
    let toolsList = [];
    if (!toolsRes) {
      toolsError = 'Network unreachable';
    } else if (!toolsRes.ok) {
      const td = await toolsRes.json().catch(() => ({}));
      toolsError = td.error || `GET /api/tools returned HTTP ${toolsRes.status}`;
    } else {
      const td = await toolsRes.json().catch(() => ({}));
      toolsList = Array.isArray(td.tools) ? td.tools : [];
    }

    const mcpApiReady = Boolean(mcpServersRes && mcpServersRes.ok);
    const mcpServers = mcpApiReady ? ((await mcpServersRes.json().catch(() => ({}))).servers || []) : [];
    const mcpTools = (mcpToolsRes && mcpToolsRes.ok) ? ((await mcpToolsRes.json().catch(() => ({}))).tools || []) : [];

    const skillsData = (skillsRes && skillsRes.ok) ? await skillsRes.json().catch(() => ({})) : {};
    const mcpSkills = (skillsData.skills || []).filter(s => s.type === 'mcp');

    container.innerHTML = `
      <div class="space-y-4">
        <!-- Honest Capability & Contract Status Banner -->
        <div class="rounded-xl border border-warning/40 bg-warning-subtle p-3.5 text-xs space-y-1.5">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <span class="font-semibold text-warning-fg">MCP Registry &amp; Sandboxed Tool Gate — Scope: ${esc(project)}</span>
            ${badge(mcpApiReady ? 'online' : 'backend_pending', mcpApiReady ? 'Contract 9 Live' : 'Contract 9 /api/mcp/* Pending')}
          </div>
          <p class="text-fg-muted">
            <code>core/mcp_registry.py</code> exists in backend, ${mcpApiReady ? 'and MCP HTTP routes are active.' : 'but <code>/api/mcp/servers</code> &amp; <code>/api/mcp/tools</code> HTTP endpoints are not mounted yet (Contract 9, owner: Claude Code).'}
            ${toolsError ? `<br><strong class="text-error-fg">Legacy /api/tools status:</strong> ${esc(toolsError)}` : ''}
          </p>
        </div>

        <!-- KPI Strip -->
        <div class="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs tabular-nums">
          <div class="card p-3">
            <div class="text-fg-muted">Registered MCP Servers</div>
            <div class="text-xl font-display font-semibold text-fg mt-1">${mcpApiReady ? mcpServers.length : 'Pending'}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">Built-in Registry Tools</div>
            <div class="text-xl font-display font-semibold text-primary mt-1">${mcpTools.length || BUILTIN_MCP_DEFS.length}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">MCP Catalog Skills</div>
            <div class="text-xl font-display font-semibold text-fg mt-1">${mcpSkills.length}</div>
          </div>
          <div class="card p-3">
            <div class="text-fg-muted">Tool Registry (/api/tools)</div>
            <div class="mt-1">${badge(toolsError ? 'error' : 'online', toolsError ? 'HTTP Error' : `${toolsList.length} tools`)}</div>
          </div>
        </div>

        <!-- Server Configuration / Approval Gate -->
        <section class="card overflow-hidden">
          <div class="card-header px-4 py-3 flex items-center justify-between gap-2 flex-wrap">
            <div>
              <h3 class="text-sm font-display font-semibold text-fg">MCP Server Connections &amp; Sandboxing</h3>
              <p class="text-xs text-fg-muted">Server processes &amp; external MCP tools require explicit approval, containment, and per-agent ACLs.</p>
            </div>
            <button type="button" class="btn btn-primary btn-sm" ${mcpApiReady ? '' : 'disabled title="Contract 9 /api/mcp/servers pending"'} onclick="window.AI_TEAM_MCP.openRegisterModal('${esc(project)}')">+ Add MCP Server</button>
          </div>
          <div class="p-4 space-y-2.5 text-xs">
            ${mcpApiReady && mcpServers.length ? mcpServers.map(srv => `
              <div class="p-3 rounded-lg border border-border bg-bg-tertiary flex items-center justify-between gap-2 flex-wrap">
                <div class="min-w-0">
                  <div class="font-semibold text-fg">${esc(srv.name || srv.server_id)}</div>
                  <div class="font-mono text-[11px] text-fg-muted truncate">${esc(srv.command)} ${(srv.args || []).map(esc).join(' ')}</div>
                </div>
                ${badge(srv.status || 'stopped')}
              </div>
            `).join('') : `
              <div class="rounded-lg border border-border bg-bg-tertiary p-3 text-fg-muted">
                ${mcpApiReady ? 'No external MCP servers configured yet for this project.' : 'External MCP server lifecycle (<code>start / stop / health / env redaction</code>) awaits Contract 9. Built-in tool schemas are inspected safely below.'}
              </div>
            `}
          </div>
        </section>

        <!-- Tool Schemas, Permissions & Safe Invocation Review -->
        <section class="card overflow-hidden">
          <div class="card-header px-4 py-3 flex items-center justify-between gap-2 flex-wrap">
            <div>
              <h3 class="text-sm font-display font-semibold text-fg">MCP Tools, Schemas &amp; Agent Permissions</h3>
              <p class="text-xs text-fg-muted">Inspect input/output schemas, risk ratings, and permission boundaries before invocation.</p>
            </div>
            <button type="button" class="btn btn-secondary btn-sm" onclick="window.AI_TEAM_MCP.refreshCurrent()">Refresh Status</button>
          </div>
          <div class="p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
            ${(mcpTools.length ? mcpTools : BUILTIN_MCP_DEFS).map(t => {
              const riskTone = t.risk === 'high' ? 'error' : t.risk === 'medium' ? 'warning' : 'success';
              return `
                <article class="rounded-xl border border-border bg-bg-tertiary p-3.5 flex flex-col justify-between gap-3">
                  <div class="space-y-2">
                    <div class="flex items-start justify-between gap-2">
                      <div>
                        <div class="font-semibold text-fg">${esc(t.name || t.tool_id)}</div>
                        <div class="font-mono text-[11px] text-primary">${esc(t.tool_id)} · ${esc(t.server || 'builtin')}</div>
                      </div>
                      <span class="badge badge-${riskTone} text-[10px]">Risk: ${esc(t.risk || 'low')}</span>
                    </div>
                    <p class="text-fg-muted">${esc(t.description || '')}</p>
                    <div class="rounded bg-bg p-2 border border-border font-mono text-[10px] text-fg-muted">
                      <div><strong>Input:</strong> ${esc(JSON.stringify(t.input_schema || {}))}</div>
                      <div><strong>Output:</strong> ${esc(JSON.stringify(t.output_schema || {}))}</div>
                    </div>
                  </div>
                  <div class="pt-2 border-t border-border flex items-center justify-between gap-2">
                    <span class="text-[11px] text-fg-subtle">${mcpToolsRes?.ok ? 'HTTP Invoke Ready' : 'Schema Preview (Invoke Pending)'}</span>
                    <button type="button" class="btn btn-secondary btn-sm" ${mcpToolsRes?.ok ? '' : 'disabled title="Contract 9 POST /api/mcp/tools/<id>/invoke pending"'}>Review Invoke</button>
                  </div>
                </article>
              `;
            }).join('')}
          </div>
        </section>

        ${mcpSkills.length ? `
          <section class="card overflow-hidden">
            <div class="card-header px-4 py-3">
              <h3 class="text-sm font-display font-semibold text-fg">MCP Entries Reported by /api/skills</h3>
            </div>
            <div class="p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 text-xs">
              ${mcpSkills.map(sk => `
                <div class="p-3 rounded-lg border border-border bg-bg-tertiary space-y-1.5">
                  <div class="flex items-center justify-between gap-2">
                    <span class="font-semibold text-fg">${esc(sk.name)}</span>
                    ${badge(sk.verified ? 'verified' : 'untrusted')}
                  </div>
                  <p class="text-fg-muted">${esc(sk.description || 'MCP tool capability')}</p>
                </div>
              `).join('')}
            </div>
          </section>
        ` : ''}
      </div>
    `;
  }

  let _lastMountTarget = null;
  let _lastMountOpts = {};

  window.AI_TEAM_MCP = {
    mount(el, opts = {}) {
      _lastMountTarget = el;
      _lastMountOpts = opts;
      return mount(el, opts);
    },
    refreshCurrent() {
      if (_lastMountTarget) return mount(_lastMountTarget, _lastMountOpts);
    },
    openRegisterModal() {
      window.AI_TEAM?.showToast?.('Contract 9 (/api/mcp/servers) pending backend implementation', 'warning');
    }
  };
})();
