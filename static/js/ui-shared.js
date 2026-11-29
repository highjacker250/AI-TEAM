/**
 * Shared UI helpers for AI-TEAM templates:
 * - Consistent semantic status badges across pages
 * - Global mobile virtual keyboard observer (body.kb-open + --vvh)
 * - Safe HTML escaping & mobile-compatible clipboard copy
 */
(function () {
  const STATUS_MAP = {
    // Active / Running
    running: { variant: 'primary', label: 'Running', pulse: true },
    live: { variant: 'primary', label: 'Live', pulse: true },
    connected: { variant: 'success', label: 'Connected', pulse: true },
    active: { variant: 'primary', label: 'Active', pulse: false },
    busy: { variant: 'primary', label: 'Busy', pulse: true },
    in_progress: { variant: 'primary', label: 'In Progress', pulse: true },
    assigned: { variant: 'info', label: 'Assigned', pulse: false },
    reconnecting: { variant: 'warning', label: 'Reconnecting', pulse: true },
    starting: { variant: 'primary', label: 'Starting', pulse: true },

    // Success / Verified
    completed: { variant: 'success', label: 'Completed', pulse: false },
    finished: { variant: 'success', label: 'Finished', pulse: false },
    verified: { variant: 'success', label: 'Verified', pulse: false },
    done: { variant: 'success', label: 'Done', pulse: false },
    ready: { variant: 'success', label: 'Ready', pulse: false },
    online: { variant: 'success', label: 'Online', pulse: false },
    healthy: { variant: 'success', label: 'Healthy', pulse: false },
    authenticated: { variant: 'success', label: 'Authenticated', pulse: false },
    clean: { variant: 'success', label: 'Clean', pulse: false },
    pass: { variant: 'success', label: 'Pass', pulse: false },
    passed: { variant: 'success', label: 'Passed', pulse: false },

    // Warning / Pending / Stopped by User
    pending: { variant: 'neutral', label: 'Pending', pulse: false },
    backlog: { variant: 'neutral', label: 'Backlog', pulse: false },
    queued: { variant: 'neutral', label: 'Queued', pulse: false },
    idle: { variant: 'neutral', label: 'Idle', pulse: false },
    review: { variant: 'accent', label: 'Review', pulse: false },
    qa: { variant: 'accent', label: 'QA', pulse: false },
    stopped: { variant: 'warning', label: 'Stopped', pulse: false },
    stopped_by_user: { variant: 'warning', label: 'Stopped by User', pulse: false },
    exited: { variant: 'warning', label: 'Exited', pulse: false },
    cancelled: { variant: 'warning', label: 'Cancelled', pulse: false },
    canceled: { variant: 'warning', label: 'Cancelled', pulse: false },
    backend_pending: { variant: 'warning', label: 'Backend Pending', pulse: false },
    unknown: { variant: 'neutral', label: 'Unknown', pulse: false },
    uninstalled: { variant: 'neutral', label: 'Not Installed', pulse: false },
    not_installed: { variant: 'neutral', label: 'Not Installed', pulse: false },
    untrusted: { variant: 'warning', label: 'Untrusted', pulse: false },

    // Error / Lost / Blocked
    failed: { variant: 'error', label: 'Failed', pulse: false },
    error: { variant: 'error', label: 'Error', pulse: false },
    lost: { variant: 'error', label: 'Lost', pulse: false },
    broken: { variant: 'error', label: 'Broken', pulse: false },
    blocked: { variant: 'error', label: 'Blocked', pulse: false },
    disconnected: { variant: 'error', label: 'Disconnected', pulse: false },
    offline: { variant: 'error', label: 'Offline', pulse: false },
    terminated: { variant: 'warning', label: 'Terminated', pulse: false }
  };

  function escapeHtml(text) {
    if (text === null || text === undefined) return '';
    return String(text)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function normalizeStatusKey(raw) {
    return String(raw || 'unknown')
      .trim()
      .toLowerCase()
      .replace(/[\s-]+/g, '_');
  }

  function getStatusMeta(raw) {
    const key = normalizeStatusKey(raw);
    if (STATUS_MAP[key]) return { key, ...STATUS_MAP[key] };
    return {
      key,
      variant: 'neutral',
      label: raw ? String(raw) : 'Unknown',
      pulse: false
    };
  }

  function statusBadgeClass(variant) {
    if (variant === 'primary') return 'badge badge-primary';
    if (variant === 'success') return 'badge badge-success';
    if (variant === 'warning') return 'badge badge-warning';
    if (variant === 'error') return 'badge badge-error';
    if (variant === 'accent') return 'badge badge-accent';
    if (variant === 'info') return 'badge badge-info';
    return 'badge badge-neutral';
  }

  function renderStatusBadge(status, labelOverride, extraClass) {
    const meta = getStatusMeta(status);
    const label = labelOverride || meta.label;
    const dot = meta.pulse ? '<span class="status-badge-dot" aria-hidden="true"></span>' : '';
    const extra = extraClass ? ` ${extraClass}` : '';
    return `<span class="${statusBadgeClass(meta.variant)} status-badge${extra}" data-status="${escapeHtml(meta.key)}">${dot}${escapeHtml(label)}</span>`;
  }

  async function copyText(text, successMsg) {
    const value = String(text || '');
    if (!value) {
      if (window.AI_TEAM && window.AI_TEAM.showToast) {
        window.AI_TEAM.showToast('Nothing to copy yet', 'warning');
      }
      return false;
    }
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(value);
      } else {
        throw new Error('Clipboard API unavailable');
      }
    } catch {
      const ta = document.createElement('textarea');
      ta.value = value;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand('copy');
      } finally {
        document.body.removeChild(ta);
      }
    }
    if (window.AI_TEAM && window.AI_TEAM.showToast && successMsg !== false) {
      window.AI_TEAM.showToast(successMsg || 'Copied to clipboard', 'success');
    }
    return true;
  }

  function initGlobalMobileKeyboardObserver() {
    if (window.__aiTeamKbObserverBound) return;
    window.__aiTeamKbObserverBound = true;

    const root = document.documentElement;
    let baseInnerHeight = window.innerHeight || 0;

    const updateKb = () => {
      const isMobile = window.innerWidth < 1024;
      if (!isMobile) {
        document.body.classList.remove('kb-open');
        root.style.removeProperty('--vvh');
        return;
      }
      const vv = window.visualViewport;
      if (vv) {
        root.style.setProperty('--vvh', `${Math.round(vv.height)}px`);
        if (window.innerHeight > baseInnerHeight) {
          baseInnerHeight = window.innerHeight;
        }
        const refHeight = Math.max(window.innerHeight, baseInnerHeight * 0.85);
        const kbVisible = vv.height < refHeight * 0.78;
        document.body.classList.toggle('kb-open', kbVisible);
      } else {
        root.style.removeProperty('--vvh');
        const ae = document.activeElement;
        const inputFocused = Boolean(
          ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.tagName === 'SELECT' || ae.isContentEditable)
        );
        document.body.classList.toggle('kb-open', inputFocused && window.innerHeight < baseInnerHeight * 0.78);
      }
    };

    if (window.visualViewport) {
      window.visualViewport.addEventListener('resize', updateKb);
    }
    window.addEventListener('resize', updateKb);
    document.addEventListener('focusin', (e) => {
      updateKb();
      if (window.innerWidth >= 1024) return;
      const target = e.target;
      if (!target) return;
      const isEditable = target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT';
      if (!isEditable) return;
      if (target.classList && target.classList.contains('pty-fallback-input')) return;
      if (target.closest && target.closest('.xterm')) return;
      setTimeout(() => {
        try {
          target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        } catch {}
      }, 160);
    });
    document.addEventListener('focusout', () => {
      setTimeout(updateKb, 120);
    });
  }

  function applyGlobalUiHelpers() {
    window.AI_TEAM = window.AI_TEAM || {};
    window.AI_TEAM.STATUS_MAP = STATUS_MAP;
    window.AI_TEAM.escapeHtml = escapeHtml;
    window.AI_TEAM.getStatusMeta = getStatusMeta;
    window.AI_TEAM.renderStatusBadge = renderStatusBadge;
    window.AI_TEAM.copyText = copyText;
    window.AI_TEAM.initMobileKeyboardObserver = initGlobalMobileKeyboardObserver;
  }

  applyGlobalUiHelpers();
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      applyGlobalUiHelpers();
      initGlobalMobileKeyboardObserver();
    });
  } else {
    initGlobalMobileKeyboardObserver();
  }
})();
