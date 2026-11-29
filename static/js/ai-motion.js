/**
 * AI-TEAM Motion & Companion Runtime (Anime.js v4.5.0 + Progressive CSS Motion)
 * Follows GOATED UI / RCS Frontend performance & reduced-motion constraints:
 * - Zero animation on layout properties (transform & opacity only)
 * - Full prefers-reduced-motion & no-animations opt-out
 * - Mobile viewport performance throttling (<768px skips heavy idle loops & cursor parallax)
 * - Automatic timeline teardown when document is hidden
 */
(function () {
  const activeTimelines = [];

  function isReducedMotion() {
    return (
      window.matchMedia('(prefers-reduced-motion: reduce)').matches ||
      document.documentElement.classList.contains('no-animations')
    );
  }

  function isConstrainedDevice() {
    const narrow = window.innerWidth < 768;
    const lowCores = typeof navigator.hardwareConcurrency === 'number' && navigator.hardwareConcurrency <= 4;
    return narrow || lowCores;
  }

  function getAnime() {
    return window.anime && typeof window.anime.animate === 'function' ? window.anime : null;
  }

  function safeTrack(anim) {
    if (anim) activeTimelines.push(anim);
    return anim;
  }

  function initAriaMascotRig() {
    const rigs = document.querySelectorAll('[data-aria-rig]');
    if (!rigs.length || isReducedMotion()) return;

    const anime = getAnime();
    const lightMode = isConstrainedDevice();

    rigs.forEach((rig) => {
      const uid = rig.getAttribute('data-aria-rig') || 'main';
      const isDock = uid.includes('dock');
      const floatEl = rig.querySelector('.aria-float');
      const orbitCw = rig.querySelector('.aria-orbit-cw');
      const orbitCcw = rig.querySelector('.aria-orbit-ccw');
      const backHair = rig.querySelector('.aria-backhair');
      const scarfL = rig.querySelector('.aria-scarf-left');
      const scarfR = rig.querySelector('.aria-scarf-right');
      const sideLockL = rig.querySelector('.aria-sidelock-l');
      const sideLockR = rig.querySelector('.aria-sidelock-r');
      const droneL = rig.querySelector('.aria-drone-left');
      const droneR = rig.querySelector('.aria-drone-right');
      const coreGlow = rig.querySelector('.aria-core-glow');
      const eyesOpen = rig.querySelector('.aria-eyes-open');
      const eyelids = rig.querySelector('.aria-eyelids');
      const pupils = rig.querySelectorAll('.aria-eyes-pupils');
      const head = rig.querySelector('.aria-head');
      const motes = rig.querySelectorAll('.aria-mote');

      if (anime) {
        if (floatEl && !isDock) {
          safeTrack(anime.animate(floatEl, {
            translateY: [-4, 4],
            duration: 3400,
            ease: 'inOutSine',
            alternate: true,
            loop: true,
          }));
        }

        if (!lightMode && !isDock) {
          if (backHair) {
            safeTrack(anime.animate(backHair, {
              rotate: [-1.4, 1.4],
              duration: 4400,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (scarfL) {
            safeTrack(anime.animate(scarfL, {
              rotate: [-2.4, 1.8],
              duration: 3900,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (scarfR) {
            safeTrack(anime.animate(scarfR, {
              rotate: [2.4, -1.8],
              duration: 4100,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (sideLockL && sideLockR) {
            safeTrack(anime.animate([sideLockL, sideLockR], {
              rotate: (_el, i) => (i === 0 ? [-1.5, 1.2] : [1.5, -1.2]),
              duration: 3600,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (droneL) {
            safeTrack(anime.animate(droneL, {
              translateY: [-6, 5],
              duration: 2900,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (droneR) {
            safeTrack(anime.animate(droneR, {
              translateY: [5, -6],
              duration: 2600,
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
          if (orbitCw) {
            safeTrack(anime.animate(orbitCw, {
              rotate: 360,
              duration: 28000,
              ease: 'linear',
              loop: true,
            }));
          }
          if (orbitCcw) {
            safeTrack(anime.animate(orbitCcw, {
              rotate: -360,
              duration: 36000,
              ease: 'linear',
              loop: true,
            }));
          }
          if (motes.length) {
            safeTrack(anime.animate(motes, {
              translateY: [4, -9],
              opacity: [0.35, 0.85],
              duration: 2400,
              delay: anime.stagger(280),
              ease: 'inOutSine',
              alternate: true,
              loop: true,
            }));
          }
        }

        if (coreGlow) {
          safeTrack(anime.animate(coreGlow, {
            scale: [0.97, 1.05],
            opacity: [0.85, 1],
            duration: 2200,
            ease: 'inOutSine',
            alternate: true,
            loop: true,
          }));
        }
      }

      // Natural Anatomical Eyelid Blink Loop
      if (eyesOpen && eyelids && !isDock) {
        let blinkTimer = null;
        const doBlink = (doubleBlink) => {
          if (document.hidden || isReducedMotion()) return;
          eyesOpen.setAttribute('opacity', '0');
          eyelids.setAttribute('opacity', '1');
          setTimeout(() => {
            eyesOpen.setAttribute('opacity', '1');
            eyelids.setAttribute('opacity', '0');
            if (doubleBlink) {
              setTimeout(() => {
                if (document.hidden || isReducedMotion()) return;
                eyesOpen.setAttribute('opacity', '0');
                eyelids.setAttribute('opacity', '1');
                setTimeout(() => {
                  eyesOpen.setAttribute('opacity', '1');
                  eyelids.setAttribute('opacity', '0');
                }, 95);
              }, 110);
            }
          }, 100);
        };
        const scheduleBlink = () => {
          const nextMs = 2600 + Math.floor(Math.random() * 3400);
          blinkTimer = setTimeout(() => {
            doBlink(Math.random() < 0.25);
            scheduleBlink();
          }, nextMs);
        };
        scheduleBlink();
        window.addEventListener('beforeunload', () => clearTimeout(blinkTimer));
      }

      // Desktop Fine-Pointer Interactive Gaze + Expression Response
      if (!lightMode && !isDock && window.matchMedia('(hover: hover) and (pointer: fine)').matches) {
        const container = rig.closest('.hud-stage') || rig;
        let rafId = null;
        container.addEventListener('pointermove', (e) => {
          if (isReducedMotion()) return;
          if (rafId) cancelAnimationFrame(rafId);
          rafId = requestAnimationFrame(() => {
            const rect = rig.getBoundingClientRect();
            const cx = rect.left + rect.width / 2;
            const cy = rect.top + rect.height / 2;
            const dx = Math.max(-1, Math.min(1, (e.clientX - cx) / 260));
            const dy = Math.max(-1, Math.min(1, (e.clientY - cy) / 220));
            pupils.forEach((p) => {
              p.style.transform = `translate(${(dx * 2.2).toFixed(2)}px, ${(dy * 1.6).toFixed(2)}px)`;
            });
            if (head) {
              head.style.transform = `rotate(${(dx * 1.5).toFixed(2)}deg)`;
            }
          });
        });
        container.addEventListener('pointerleave', () => {
          pupils.forEach((p) => { p.style.transform = ''; });
          if (head) head.style.transform = '';
        });
      }
    });
  }

  function initScrollReveals() {
    if (isReducedMotion()) return;
    const anime = getAnime();
    const targets = document.querySelectorAll('[data-motion="reveal"]');
    if (!targets.length || !('IntersectionObserver' in window)) return;

    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const el = entry.target;
        io.unobserve(el);
        const children = el.matches('.motion-stagger') ? Array.from(el.children) : [el];
        if (anime) {
          anime.animate(children, {
            opacity: [0.35, 1],
            translateY: [12, 0],
            duration: 360,
            delay: anime.stagger(40, { start: 0 }),
            ease: 'out(4)',
          });
        }
      });
    }, { threshold: 0.08, rootMargin: '0px 0px -24px 0px' });

    targets.forEach((el) => io.observe(el));
  }

  function initSpotlightCards() {
    if (isReducedMotion() || !window.matchMedia('(hover: hover) and (pointer: fine)').matches) return;
    document.addEventListener('pointermove', (e) => {
      const card = e.target.closest('.spotlight-card');
      if (!card) return;
      const rect = card.getBoundingClientRect();
      card.style.setProperty('--mx', `${Math.round(e.clientX - rect.left)}px`);
      card.style.setProperty('--my', `${Math.round(e.clientY - rect.top)}px`);
    }, { passive: true });
  }

  function syncAriaStatusText() {
    const h = window.AI_TEAM?.health;
    const proj = window.AI_TEAM?.getActiveProject ? window.AI_TEAM.getActiveProject() : 'General';
    const dockState = document.getElementById('ariaDockHealthText');
    const heroLine = document.getElementById('ariaHeroDialogue');
    if (dockState && h) {
      dockState.textContent = h.state === 'online'
        ? `Core online (${h.latencyMs}ms) · Scope: ${proj}`
        : `Core ${h.state || 'checking'} · Scope: ${proj}`;
    }
    if (heroLine && h && !heroLine.dataset.customMessage) {
      heroLine.textContent = h.state === 'online'
        ? `Scope "${proj}" linked · Local orchestrator ready (${h.latencyMs}ms). Describe a build or jump straight into Workspace.`
        : `Checking backend health for "${proj}". Real-time telemetry updates automatically.`;
    }
  }

  function initAriaDock() {
    const fab = document.getElementById('ariaDockFab');
    const panel = document.getElementById('ariaDockPanel');
    const closeBtn = document.getElementById('ariaDockCloseBtn');
    if (!fab || !panel) return;

    const toggleDock = (forceOpen) => {
      const nextOpen = typeof forceOpen === 'boolean' ? forceOpen : panel.classList.contains('hidden');
      panel.classList.toggle('hidden', !nextOpen);
      fab.setAttribute('aria-expanded', nextOpen ? 'true' : 'false');
      if (nextOpen) syncAriaStatusText();
    };

    fab.addEventListener('click', () => toggleDock());
    closeBtn?.addEventListener('click', () => toggleDock(false));
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !panel.classList.contains('hidden')) toggleDock(false);
    });
    document.addEventListener('click', (e) => {
      if (!panel.classList.contains('hidden') && !e.target.closest('#ariaDockWrap')) {
        toggleDock(false);
      }
    });

    window.addEventListener('ai-team:project-changed', syncAriaStatusText);
    setInterval(syncAriaStatusText, 6000);
    setTimeout(syncAriaStatusText, 500);
  }

  document.addEventListener('visibilitychange', () => {
    activeTimelines.forEach((anim) => {
      if (typeof anim.pause === 'function' && typeof anim.play === 'function') {
        if (document.hidden) anim.pause();
        else if (!isReducedMotion()) anim.play();
      }
    });
  });

  document.addEventListener('DOMContentLoaded', () => {
    initAriaMascotRig();
    initScrollReveals();
    initSpotlightCards();
    initAriaDock();
  });

  window.AI_TEAM_MOTION = {
    refreshRigs: initAriaMascotRig,
    syncAriaStatusText,
  };
})();
