# DocSync Scheduler — UI Redesign Brief
**For: Claude Design (fresh session)**  
**Target: World-class SaaS redesign — complete CSS overhaul**

---

## 1. The Product

**DocSync Scheduler** is a construction project management SaaS for HVAC engineers and project managers. It manages:
- Document registers (uploading, versioning, superseding construction drawings)
- Revision comparison (diff two PDF/DOCX revisions)
- Tag reconciliation (matching equipment tags across documents)
- Commissioning packs, procurement planning, procurement calendars
- RFIs, defects, action registers
- Project timelines (Gantt-style)
- Local AI assistant (Gemma/Ollama integration)

**Users:** Senior HVAC project managers and engineers. Technical, detail-oriented, high-stakes work. They need precision and clarity, not playfulness.

---

## 2. Technical Constraints — READ CAREFULLY

**Framework:** Python + Streamlit. This is non-negotiable.

**How styling works in Streamlit:**
- ALL CSS must be injected via `st.markdown("<style>...</style>", unsafe_allow_html=True)`
- You CANNOT restructure HTML — Streamlit controls all DOM structure
- You CAN target Streamlit's internal `data-testid` attributes and BaseWeb component classes
- The entire design lives in `src/ui/_components.py` in two functions:
  - `render_theme()` — base design system (CSS variables, sidebar, fonts)
  - `render_premium_overlay()` — enhancement layer injected on top

**Key Streamlit selectors you can target:**
```
[data-testid="stSidebar"]          — sidebar container
[data-testid="stHeader"]           — top bar
[data-testid="stAppViewContainer"] — main canvas
[data-testid="stMetric"]           — KPI metric tiles
[data-testid="stMetricValue"]      — large number inside metric
[data-testid="stColumn"]           — grid columns
[data-testid="stExpander"]         — collapsible sections
[data-testid="stDataFrame"]        — data tables
[data-testid="stDataEditor"]       — editable grids
[data-testid="stAlert"]            — info/warning/error boxes
[data-testid="stMarkdownContainer"] — text content areas
[data-baseweb="tab"]               — tab buttons
[data-baseweb="tab-list"]          — tab bar
[data-baseweb="input"]             — text inputs
[data-baseweb="select"]            — dropdowns
.block-container                   — page content wrapper
.stButton > button                 — buttons
```

**IMPORTANT:** Do NOT override `font-family` on `*` or broad element selectors — it breaks Streamlit's Material Symbols icon font, causing expander arrows to render as raw text (e.g. `_arrow_right`). Use surgical selectors only.

**Google Fonts:** Load via `@import url(...)` inside the `<style>` block. Works fine.

---

## 3. Current Design (what exists — do NOT copy, surpass it)

```
Theme:        Light canvas, dark navy sidebar
Background:   Off-white #f3f5f2 with a subtle 30px dot grid
Sidebar:      #07101c deep navy, amber glow on active nav
Fonts:        Bricolage Grotesque (display) + Plus Jakarta Sans (body) + JetBrains Mono (mono)
Accent 1:     Amber #c9880f
Accent 2:     Blue #2c74a7
Metric cards: White cards, 5px gradient left-bar, 2.6rem display numbers
Buttons:      Deep navy primary with shimmer sweep on hover
Shadows:      Multi-layer drop shadows, md/lg/xl elevation system
Animations:   prem-rise entrance, staggered columns, bar-grow, logo glow
Logo:         Custom SVG (two overlapping docs + amber calendar badge)
```

The current design is *decent but safe*. It feels like a polished Streamlit theme, not a bespoke product.

---

## 4. The Aesthetic Direction — "Blueprint Command"

**Concept:** Full dark-mode overhaul. The entire app becomes a high-tech engineering command center — like working on construction documents inside a digital blueprint room. This is not "generic dark mode." This is *precision dark* — every surface has depth, every element has purpose.

**The one thing users will remember:** Walking into this app feels like entering a $50k custom-built construction intelligence platform. The dark blueprint canvas with glowing amber critical actions makes it feel authoritative and premium.

**Tone:** Industrial precision meets digital luxury. Think: Vercel dashboard × construction site command center × architectural firm's bespoke software.

---

## 5. New Design System

### Color Palette

```css
/* Canvas */
--bg-base:       #080d14;   /* near-black with blue undertone */
--bg-surface:    #0e1520;   /* cards / panels */
--bg-surface-2:  #131c2a;   /* raised elements */
--bg-surface-3:  #1a2537;   /* hover states */

/* Blueprint grid */
--grid-color:    rgba(44, 100, 180, 0.12);  /* blue-tinted grid lines */

/* Ink */
--ink-primary:   #e8edf5;   /* main text — cool white */
--ink-secondary: #8fa3be;   /* secondary text */
--ink-muted:     #4d6278;   /* placeholder / disabled */

/* Accents */
--amber:         #f59e0b;   /* primary action — construction yellow */
--amber-dim:     #d97706;   /* darker amber */
--amber-glow:    rgba(245, 158, 11, 0.18);
--blue:          #3b82f6;   /* info / links */
--blue-dim:      #2563eb;
--blue-glow:     rgba(59, 130, 246, 0.15);
--green:         #10b981;   /* success */
--red:           #ef4444;   /* error / overdue */

/* Borders */
--border:        rgba(44, 100, 180, 0.18);   /* blue-tinted borders */
--border-bright: rgba(44, 100, 180, 0.35);
```

### Typography

Replace current fonts with:

```css
@import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;500;600;700;800&family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700&family=DM+Mono:wght@400;500&display=swap');

--font-display: "Syne", sans-serif;       /* headings — geometric, technical, bold */
--font-body:    "DM Sans", sans-serif;    /* body — neutral, very readable */
--font-mono:    "DM Mono", monospace;     /* data, code, tags */
```

**Why Syne:** Geometric, architectural, slightly avant-garde. Used by creative studios and design firms. Completely different feel from Bricolage Grotesque. Perfect for a technical precision product.

### Blueprint Grid Background

```css
/* The ENTIRE app canvas */
html, body, [data-testid="stAppViewContainer"] {
    background:
        /* diagonal accent line (subtle construction diagonal) */
        linear-gradient(
            135deg,
            transparent 0%,
            transparent calc(50% - 0.5px),
            rgba(44, 100, 180, 0.04) calc(50% - 0.5px),
            rgba(44, 100, 180, 0.04) calc(50% + 0.5px),
            transparent calc(50% + 0.5px)
        ),
        /* major grid — 60px */
        linear-gradient(var(--grid-color) 1px, transparent 1px),
        linear-gradient(90deg, var(--grid-color) 1px, transparent 1px),
        /* minor grid — 20px (fainter) */
        linear-gradient(rgba(44,100,180,0.06) 1px, transparent 1px),
        linear-gradient(90deg, rgba(44,100,180,0.06) 1px, transparent 1px),
        /* base dark */
        #080d14;
    background-size:
        100% 100%,
        60px 60px,
        60px 60px,
        20px 20px,
        20px 20px,
        100% 100%;
    background-attachment: fixed;
}
```

### Cards / Panels

Dark glass — NOT white:
```css
.ds-panel, .ds-health-card, .ds-register-band, etc. {
    background: rgba(14, 21, 32, 0.85);
    border: 1px solid rgba(44, 100, 180, 0.20);
    border-top: 1px solid rgba(44, 100, 180, 0.35);  /* brighter top edge */
    backdrop-filter: blur(12px);
    box-shadow:
        0 1px 0 rgba(255, 255, 255, 0.05) inset,  /* inner top highlight */
        0 24px 48px rgba(0, 0, 0, 0.40),
        0 0 0 1px rgba(0, 0, 0, 0.30);
}
```

### Metric Tiles

Dark glass cards with GLOWING numbers:
```css
div[data-testid="stMetric"] {
    background: linear-gradient(145deg, #111a27, #0d1520);
    border: 1px solid rgba(44, 100, 180, 0.22);
    border-top: 1px solid rgba(44, 100, 180, 0.40);
    box-shadow:
        inset 0 1px 0 rgba(255,255,255,0.06),
        0 20px 40px rgba(0,0,0,0.40);
    /* NO left accent bar — use a bottom amber glow line instead */
}

div[data-testid="stMetric"]::after {
    content: "";
    position: absolute;
    bottom: 0; left: 10%; right: 10%;
    height: 1px;
    background: linear-gradient(90deg, transparent, #f59e0b, transparent);
    /* amber underglow line */
}

div[data-testid="stMetricValue"] {
    font-family: "Syne", sans-serif;
    font-size: 2.8rem;
    font-weight: 800;
    color: #e8edf5;
    /* subtle amber text-shadow for glow effect */
    text-shadow: 0 0 40px rgba(245, 158, 11, 0.20);
}
```

### Sidebar

Even more dramatic than current:
```css
[data-testid="stSidebar"] {
    background:
        radial-gradient(ellipse 80% 25% at 50% 0%, rgba(245,158,11,0.07), transparent),
        linear-gradient(180deg, #050912 0%, #080d18 60%, #070b15 100%);
    border-right: 1px solid rgba(44,100,180,0.15);
    box-shadow: 8px 0 32px rgba(0,0,0,0.60), 1px 0 0 rgba(44,100,180,0.10);
}
```

Active nav item — amber left bar + ambient glow:
```css
label:has(input:checked) {
    background: linear-gradient(90deg,
        rgba(245,158,11,0.16),
        rgba(245,158,11,0.05) 50%,
        transparent
    );
    border-color: rgba(245,158,11,0.40);
    box-shadow: inset 4px 0 0 #f59e0b, 0 0 24px rgba(245,158,11,0.08);
    color: #f59e0b;
}
```

### Primary Buttons

Bold amber — completely different from current navy:
```css
button[kind="primary"] {
    background: linear-gradient(175deg, #f59e0b, #d97706);
    color: #080d14;  /* black text on amber */
    font-weight: 700;
    border: none;
    box-shadow:
        0 1px 0 rgba(255,255,255,0.25) inset,
        0 0 0 1px rgba(245,158,11,0.60),
        0 8px 24px rgba(245,158,11,0.28);
}

button[kind="primary"]:hover {
    background: linear-gradient(175deg, #fbbf24, #f59e0b);
    box-shadow:
        0 1px 0 rgba(255,255,255,0.25) inset,
        0 0 0 1px rgba(245,158,11,0.80),
        0 12px 32px rgba(245,158,11,0.40);
    transform: translateY(-2px);
}
```

### Expanders / Accordion Panels

Dark glass with blueprint border:
```css
[data-testid="stExpander"] {
    background: rgba(10, 16, 26, 0.90);
    border: 1px solid rgba(44,100,180,0.20);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0,0,0,0.32);
}

[data-testid="stExpander"] summary {
    background: rgba(14,21,35,0.95);
    border-bottom: 1px solid rgba(44,100,180,0.15);
}
```

### Data Tables

Dark with subtle row hover:
```css
div[data-testid="stDataFrame"],
div[data-testid="stDataEditor"] {
    background: rgba(8, 13, 20, 0.95);
    border: 1px solid rgba(44,100,180,0.22);
    border-radius: 10px;
}
```

### Tabs

Amber underline on active:
```css
[data-baseweb="tab"][aria-selected="true"] {
    background: rgba(245,158,11,0.08);
    color: #f59e0b;
    box-shadow: inset 0 -3px 0 #f59e0b;
    font-weight: 700;
}
```

### Form Inputs

Dark inputs with blue focus ring:
```css
[data-baseweb="input"] > div {
    background: rgba(8,13,20,0.90);
    border-color: rgba(44,100,180,0.25);
    color: #e8edf5;
}
[data-baseweb="input"] > div:focus-within {
    border-color: #3b82f6;
    box-shadow: 0 0 0 3px rgba(59,130,246,0.18);
}
```

### Alerts

Dark tinted with colored left border:
```css
[data-testid="stAlert"] {
    background: rgba(8,13,20,0.92);
    border-left: 4px solid currentColor;
    border-radius: 8px;
    color: #8fa3be;
}
```

---

## 6. Key Animations

Keep these from the current system (they work well):
- `prem-rise` — page entrance
- `prem-bar-grow` — accent bars
- Staggered `[data-testid="stColumn"]:nth-child(N)` delays

Add these new ones:
```css
/* Amber glow pulse — on metric tiles and logo */
@keyframes amber-breathe {
    0%, 100% { box-shadow: 0 0 20px rgba(245,158,11,0.10); }
    50%       { box-shadow: 0 0 40px rgba(245,158,11,0.25); }
}

/* Blueprint scan line — single pass on page load */
@keyframes scan-line {
    from { transform: translateY(-100vh); opacity: 0.6; }
    to   { transform: translateY(100vh);  opacity: 0; }
}

.block-container::before {
    content: "";
    position: fixed;
    inset: 0 0 auto 0;
    height: 2px;
    background: linear-gradient(90deg, transparent, #f59e0b, transparent);
    animation: scan-line 1.2s ease-out both;
    pointer-events: none;
    z-index: 9999;
}
```

---

## 7. Custom Scrollbar

```css
::-webkit-scrollbar              { width: 5px; height: 5px; }
::-webkit-scrollbar-track        { background: #080d14; }
::-webkit-scrollbar-thumb        { background: rgba(44,100,180,0.35); border-radius: 999px; }
::-webkit-scrollbar-thumb:hover  { background: rgba(245,158,11,0.50); }
```

---

## 8. What to Produce

Rewrite the **entire content** of `render_premium_overlay()` in `src/ui/_components.py`.

The function signature stays identical:
```python
def render_premium_overlay() -> None:
    st.markdown("""<style> ... </style>""", unsafe_allow_html=True)
```

Also update `render_theme()` to change:
1. The base `--ds-bg`, `--ds-surface`, `--ds-ink` variables to the dark palette above
2. The `font-family` on `html, body` to `"DM Sans"`
3. The sidebar background to the new dark value
4. Remove any light-mode background colors from base variables

Do NOT change:
- Any `.ds-*` class names (pages depend on these)
- The SVG logo HTML in `render_sidebar()`
- Any Python logic, service files, or test files
- The function signatures of `render_theme()` or `render_premium_overlay()`

---

## 9. Quality Bar

This should look like it cost $50,000 to design. Every detail matters:
- No element should feel like a default Streamlit widget
- The dark blueprint grid should be visible but not distracting
- Amber accents should feel like they actually glow
- Typography hierarchy must be crystal clear at a glance
- The transition from sidebar to content should feel intentional
- Metric numbers should be the most prominent element on every dashboard page

When done, run: `python -m pytest tests/ui/ -q` from the project root to confirm no regressions (target: 23 passed).
