/**
 * Modular Cloud & Deployment Center controller.
 * Shared by /cloud-center and /settings?tab=cloud.
 * Enforces explicit confirmation for paid / public / production actions and masks all credentials.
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

  async function mountCloudCenter(host, project) {
    if (!host) return;
    const proj = project || (window.AI_TEAM?.getActiveProject ? window.AI_TEAM.getActiveProject() : 'General');
    host.innerHTML = window.AI_TEAM?.renderStateBox
      ? window.AI_TEAM.renderStateBox({ kind: 'loading', title: `Checking Cloud & Deploy Status (${proj})...` })
      : '<div class="text-xs text-fg-muted py-4">Loading Cloud Center...</div>';

    const [provRes, cloudRes, wsRes] = await Promise.all([
      fetch('/api/providers').catch(() => null),
      fetch(`/api/projects/${encodeURIComponent(proj)}/cloud/status`).catch(() => null),
      fetch(`/api/workspace/overview?project=${encodeURIComponent(proj)}`).catch(() => null)
    ]);

    const providers = (provRes && provRes.ok) ? await provRes.json().catch(() => []) : [];
    const cfProv = (Array.isArray(providers) ? providers : []).find(p => String(p.id || '').toLowerCase().includes('cloudflare'));
    const cloudApiReady = Boolean(cloudRes && cloudRes.ok);
    const wsData = (wsRes && wsRes.ok) ? await wsRes.json().catch(() => ({})) : {};
    const ws = wsData.workspace || {};

    host.innerHTML = `
      <div class="space-y-4 text-xs">
        <div class="rounded-xl border border-warning/40 bg-warning-subtle px-4 py-3 text-warning-fg space-y-1">
          <div class="flex items-center justify-between gap-2 flex-wrap">
            <strong>Cloud &amp; Production Deploy Guardrails — Scope: ${esc(proj)}</strong>
            ${badge(cloudApiReady ? 'online' : 'backend_pending', cloudApiReady ? 'Contract 11 Live' : 'Contract 11 /api/projects/<id>/cloud/* Pending')}
          </div>
          <p>Credentials are encrypted at rest and never exposed in UI or browser console. Paid/public/production deploy targets remain strictly disabled without explicit owner approval and Contract 11 backend endpoints (Claude Code).</p>
        </div>

        <div class="grid grid-cols-1 md:grid-cols-3 gap-3">
          <article class="card p-4 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-sm text-fg">Google Cloud Storage / Run</span>
              ${badge('backend_pending', 'Contract 11')}
            </div>
            <p class="text-fg-muted">Per R15: Connect owner GCP project/buckets for artifact backups &amp; cloud deploy with explicit IAM scope confirmation.</p>
            <button type="button" class="btn btn-secondary btn-sm" disabled title="Contract 11 /api/cloud/gcp/connect pending">Connect GCP Account (Pending)</button>
          </article>

          <article class="card p-4 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-sm text-fg">Cloudflare Gateway / Workers</span>
              ${cfProv ? badge(cfProv.status || 'active', 'Provider Registered') : badge('offline', 'Not Configured')}
            </div>
            <p class="text-fg-muted">${cfProv ? `Configured provider: ${esc(cfProv.name || cfProv.id)} (masked key protected).` : 'Configure Cloudflare credentials safely via Environment / API Control Center.'}</p>
            <a href="/api-center" class="btn btn-outline btn-sm">Inspect Provider Hub</a>
          </article>

          <article class="card p-4 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <span class="font-semibold text-sm text-fg">Local Termux Workspace Runtime</span>
              ${badge(ws.preview_running ? 'running' : 'idle', ws.preview_running ? `Preview :${ws.preview_port}` : 'Standby')}
            </div>
            <p class="text-fg-muted font-mono truncate">${esc(ws.workspace_path || `workspaces/${proj}`)}</p>
            <a href="/env" class="btn btn-secondary btn-sm">Encrypted .env Secrets</a>
          </article>
        </div>

        <section class="card overflow-hidden">
          <div class="card-header px-4 py-3 flex items-center justify-between gap-2 flex-wrap">
            <div>
              <h3 class="text-sm font-display font-semibold text-fg">Deployment Targets &amp; Approval Workflow</h3>
              <p class="text-fg-muted">All production / public exposure actions require secret-scan + explicit owner confirmation modal.</p>
            </div>
            <button type="button" class="btn btn-primary btn-sm" onclick="window.AI_TEAM_CLOUD.openDeployConfirm('${esc(proj)}')">Request Deploy Preview</button>
          </div>
          <div class="card-body">
            ${window.AI_TEAM?.renderStateBox
              ? window.AI_TEAM.renderStateBox({ kind: 'empty', title: 'No Active Cloud Deployments', detail: 'Contract 11 (/api/projects/<id>/cloud/deployments) is pending backend implementation. Local workspace preview runs safely inside Workspace.' })
              : '<div class="text-fg-muted">No active deployments.</div>'}
          </div>
        </section>
      </div>
    `;
  }

  function openDeployConfirm(proj) {
    window.AI_TEAM?.showToast?.(`Production deploy requires Contract 11 backend & explicit approval for ${proj}`, 'warning');
  }

  window.AI_TEAM_CLOUD = {
    mountCloudCenter,
    openDeployConfirm
  };
})();
