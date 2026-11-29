# Design & Frontend Research Findings

**Author:** Antigravity (UI/UX Designer & Frontend Engineer)  
**Task:** T002 — Research design/frontend skills and design system  
**Date:** 2026-11-28

---

## 1. Sources Studied

1. **Anthropic Frontend Design Skill (`frontend-design`)**
   - Referenced via web research (`claude.com`, `agenticskills.io`, `uichemy.com`, `webdeveloper.com`) and aligned with `AI_TEAM_PROGRESS.md` prior notes.
   - **Key takeaways:**
     - Plan explicit design tokens before writing markup (4–6 core hex values, distinct type roles, layout hierarchy).
     - Avoid "AI slop" / generic SaaS defaults: no pure `#000000` with neon purple gradients, no timid flat gray boxes, no default `Inter`/`Roboto` everywhere.
     - Pair a crisp technical monospace (`JetBrains Mono`) for code, logs, IDs, and telemetry with a distinctive geometric/grotesk sans (`Space Grotesk` for headings/display, `DM Sans` for UI body).
     - Build spatial depth via layered dark surfaces and thin hairline borders rather than heavy drop shadows.

2. **Mobile-First Developer Tools & Dark Theme Best Practices**
   - Referenced via web research (`uxplanet.org`, `atmos.style`, `ftitech.com`, `medium.com`) and Material/WCAG dark UI principles.
   - **Key takeaways:**
     - **Avoid pure black (`#000000`):** Prevents halation and eye fatigue on OLED/mobile screens. Use graphite/near-black base (`#0b0c10`, `#111318`) with lighter elevated surfaces (`#161922`, `#1d212d`, `#252a38`).
     - **Elevation via surface lightness + subtle borders:** Use `1px solid` low-opacity borders (`rgba(255,255,255,0.08)`) to separate dense developer panels cleanly.
     - **Restrained, desaturated accents:** Soft violet/lavender (`#8b5cf6` primary action, `#a78bfa` text/icon accent, `#c4b5fd` highlights) + muted semantic colors (`#34d399` success, `#fbbf24` warning, `#f87171` error, `#60a5fa` info) for WCAG AA contrast (`>= 4.5:1` for text, `>= 3:1` for UI controls).
     - **Mobile-first developer UX (`360–390px` Android):**
       - Never trap mobile views inside fixed `h-[calc(100vh-...)] overflow-hidden` containers or non-wrapping header bars.
       - Minimum `44px` (`min-h-[44px]`) touch targets on interactive buttons/links/switches.
       - Responsive tables/lists that stack or scroll cleanly inside containers without causing page-level horizontal overflow.
       - Full `prefers-reduced-motion: reduce` support and clear `:focus-visible` outlines.

---

## 2. AI-TEAM Design System Specification (Graphite & Lavender)

### Color Palette (Dark-First Default, Light Theme Supported)

| Token | Dark Value | Role |
|---|---|---|
| `--bg-canvas` / `--color-bg` | `#0b0c10` | App canvas (deep graphite) |
| `--bg-surface` / `--color-bg-elevated` | `#13151c` | Primary cards, sidebar, top bar |
| `--bg-surface-2` / `--color-bg-subtle` | `#191c26` | Nested panels, table headers, inputs |
| `--bg-hover` / `--color-bg-hover` | `#212533` | Hover state |
| `--bg-active` / `--color-bg-active` | `#2a2f40` | Active/pressed surface |
| `--border-subtle` / `--color-border` | `#262b3a` | Default hairline borders |
| `--border-strong` / `--color-border-strong` | `#363d52` | Emphasized borders |
| `--fg-primary` / `--color-fg` | `#f1f3f9` | Primary readable text |
| `--fg-muted` / `--color-fg-muted` | `#a0a8be` | Secondary labels & descriptions |
| `--fg-subtle` / `--color-fg-subtle` | `#6f7790` | Hints, placeholders, metadata |
| `--accent-primary` / `--color-primary` | `#8b5cf6` | Primary CTA fill (white `#ffffff` text) |
| `--accent-text` | `#b8a4ff` | Lavender text/icon accent on dark |
| `--accent-subtle` / `--color-primary-subtle` | `rgba(139, 92, 246, 0.14)` | Active nav, chips, subtle highlights |
| `--accent-border` / `--color-primary-border` | `rgba(167, 139, 250, 0.35)` | Focus / active card border |
| `--color-success` | `#34d399` | Healthy / completed |
| `--color-warning` | `#fbbf24` | Pending / warning |
| `--color-error` | `#f87171` | Failed / destructive |

### Typography
- **Display / Headings:** `'Space Grotesk', system-ui, sans-serif` (weight 600–700, tight tracking `-0.02em`)
- **UI Body:** `'DM Sans', system-ui, sans-serif` (14–16px base, `line-height: 1.55`)
- **Code / Telemetry / IDs:** `'JetBrains Mono', monospace`

### Spacing & Layout
- `4px` base grid (`--space-1` to `--space-16`), mobile outer padding `12px–16px`, desktop `24px`.
- Safe-area inset support (`env(safe-area-inset-*)`) without double-padding `body` + `.content-area`.
- Zero horizontal overflow (`overflow-x: clip` on `html, body, .main-content`, `min-width: 0` on all flex/grid children).
- Accessible Tailwind config embedded in `base.html` mapping semantic utilities (`bg-bg`, `bg-bg-elevated`, `bg-surface`, `text-fg`, `text-fg-muted`, `border-border`, `text-primary`, `bg-primary-subtle`, etc.) AND compatibility aliases for existing template tokens so every route renders cohesively.


---

## 3. Mobile Navigation & Termux/Android IDE Ergonomics (Task 4 Specification)

**Target Viewports:** Android Chrome / WebView `360px–412px` portrait and `640px–840px` landscape, plus desktop `>=1024px`.

### 3.1 Dual-Layer Navigation Architecture (Drawer + Fixed Bottom Bar)
1. **Desktop (`>=1024px`):** Collapsible left sidebar (`240px` expanded / `64px` icon rail) grouped strictly into **<=8 canonical hubs** (with secondary hub links cleanly tucked inside expandable Hub #8 rather than flat vertical scroll overflow).
2. **Mobile (`<1024px`):**
   - **Slide-Over Navigation Drawer:** `280px` (`max-width: 85vw`), `z-index: var(--z-modal)`, backdrop `.mobile-drawer-overlay`, closes on Escape, backdrop tap, or route selection, hosts full 8-hub directory + theme toggle + connection health badge.
   - **Fixed Bottom Navigation Bar (`height: calc(56px + env(safe-area-inset-bottom))`):** Maximum **5 primary thumb targets** (`Home`, `Playground`, `War Room`, `Tasks`, `More` drawer trigger), minimum `44x44px` hit area per item, clear teal active pill indicator, `padding-bottom: env(safe-area-inset-bottom, 0px)`.
   - **Android Soft Keyboard Guard (`body.kb-open`):** Listen to `window.visualViewport` resize (`viewport.height < window.innerHeight * 0.75` or focus inside `input`/`textarea`/xterm helper); automatically hide `.ws-mobile-bottom-nav` while keyboard is open so composer bars and PTY input never collide with bottom navigation.

### 3.2 Full-Screen Terminal & Code Editor on Mobile (Zero Tiny Split Panes)
- **Hard Rule:** On viewports `<1024px`, **NEVER render side-by-side split panes** (e.g., 160px file tree next to 180px terminal). Split-pane grids (`lg:grid-cols-[240px_1fr_320px]`) collapse to a **Single Active Viewport Mode** with a top segmented mode bar:
  - **`Files`** (full-width file tree drawer/list; tapping a file switches automatically to `Editor`)
  - **`Editor`** (full-width `100%` height code viewer/editor with floating `Save` / `Diff` bar)
  - **`Terminal`** (full-screen interactive PTY container using `calc(100dvh - topbar - modebar)`, visible cursor, dedicated mobile modifier strip `[Esc] [Tab] [Ctrl+C] [↑] [↓]` with `>=44px` keys for Android keyboards lacking Ctrl/Esc!)
  - **`Preview`** (full-width workspace preview iframe + start/stop/port badge)
- **Full-Screen Expand Toggle:** On mobile Playground & Live Activity Terminal views, offer a one-tap **Fullscreen PTY (`100dvh`)** toggle that hides top page summaries and maximizes vertical rows for `xterm.js` / PTY output (`overscroll-behavior: contain` so terminal scrolling never triggers pull-to-refresh).

### 3.3 Touch & Contrast Rules
- Minimum `44px` height for all primary buttons, select inputs, segmented tabs, and close triggers (`min-h-[44px]` on mobile controls).
- Prevent horizontal page overflow (`overflow-x: clip`), keep monospace log/diff containers scrollable horizontally *inside* their own rounded box (`overflow-x: auto; max-width: 100%`).
