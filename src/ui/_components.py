"""Shared UI widgets. Imported by every page.

Per Architecture §7.7 and UI/UX §4 — keep these presentational only. No service
calls that mutate state; no direct DB or file I/O.
"""

from __future__ import annotations

import time

import streamlit as st

from src import config
from src.services import project_service

_SIDEBAR_PROJECTS_KEY = "_sidebar_projects_cache"
_SIDEBAR_PROJECTS_TS = "_sidebar_projects_ts"
_SIDEBAR_PROJECTS_TTL = 60


def _get_sidebar_projects():
    """Session-state TTL cache for the sidebar project list (60 s)."""
    now = time.monotonic()
    if now - st.session_state.get(_SIDEBAR_PROJECTS_TS, 0) < _SIDEBAR_PROJECTS_TTL:
        return st.session_state.get(_SIDEBAR_PROJECTS_KEY, [])
    projects = project_service.list_projects()
    st.session_state[_SIDEBAR_PROJECTS_KEY] = projects
    st.session_state[_SIDEBAR_PROJECTS_TS] = now
    return projects

_BADGE_COLORS = {
    "info": ("#DDEAF5", "#1E466D"),
    "success": ("#DCF3E5", "#246B43"),
    "warning": ("#FFF1D2", "#90610C"),
    "critical": ("#FBE1DC", "#9B2D20"),
    "muted": ("#E8ECEF", "#50606E"),
}


def render_theme() -> None:
    """Inject the command-center visual system for the Streamlit shell."""
    mode = st.session_state.get("ds_theme_mode", "dark")
    st.markdown(
        """
        <style>
        :root {
            --ds-bg:       #080d14;
            --ds-surface:  #0e1520;
            --ds-surface-2:#131c2a;
            --ds-ink:      #e8edf5;
            --ds-muted:    #8fa3be;
            --ds-faint:    #4d6278;
            --ds-line:     rgba(44, 100, 180, 0.18);
            --ds-navy:     #e8edf5;
            --ds-navy-2:   #3b82f6;
            --ds-amber:    #f59e0b;
            --ds-green:    #10b981;
            --ds-red:      #ef4444;
            --ds-blue:     #3b82f6;
            --ds-shadow:   0 20px 50px rgba(0, 0, 0, 0.40);
            --ds-radius:   8px;
            --ds-radius-sm:6px;
            --ds-fast:     160ms ease;
        }

        @keyframes ds-rise {
            from { opacity: 0; transform: translateY(8px); }
            to { opacity: 1; transform: translateY(0); }
        }

        @keyframes ds-shimmer {
            from { background-position: -280px 0; }
            to { background-position: 280px 0; }
        }

        html, body, [data-testid="stAppViewContainer"] {
            background:
                linear-gradient(var(--ds-line) 1px, transparent 1px),
                linear-gradient(90deg, var(--ds-line) 1px, transparent 1px),
                linear-gradient(rgba(44,100,180,0.06) 1px, transparent 1px),
                linear-gradient(90deg, rgba(44,100,180,0.06) 1px, transparent 1px),
                #080d14;
            background-size:
                60px 60px,
                60px 60px,
                20px 20px,
                20px 20px,
                100% 100%;
            background-attachment: fixed;
            color: var(--ds-ink);
            font-family: "DM Sans", "Segoe UI", system-ui, -apple-system, sans-serif;
        }

        [data-testid="stHeader"] {
            background: rgba(8, 13, 20, 0.90);
            backdrop-filter: blur(16px);
            border-bottom: 1px solid rgba(44, 100, 180, 0.18);
        }

        /* ── Hide Streamlit branding for packaged app ──────────────────────
           Remove the Streamlit hamburger/logo and Deploy button so the app
           looks standalone rather than like a dev tool.                    */
        #MainMenu                       { display: none !important; }
        [data-testid="stDeployButton"]  { display: none !important; }
        [data-testid="stToolbar"]       { display: none !important; }
        /* Keep the header bar itself for our own nav styling */

        .block-container {
            max-width: 1440px;
            padding-top: 2rem;
            padding-bottom: 3.5rem;
            animation: ds-rise 260ms ease both;
        }

        [data-testid="stSidebar"] {
            background:
                radial-gradient(ellipse 80% 25% at 50% 0%, rgba(245,158,11,0.07), transparent),
                linear-gradient(180deg, #050912 0%, #080d18 60%, #070b15 100%);
            border-right: 1px solid rgba(44, 100, 180, 0.15);
            box-shadow: 8px 0 32px rgba(0,0,0,0.60), 1px 0 0 rgba(44,100,180,0.10);
        }

        [data-testid="stSidebar"] * {
            color: rgba(255, 255, 255, 0.88);
        }

        [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] h2 {
            color: #ffffff !important;
            letter-spacing: 0;
            line-height: 1.08;
        }

        [data-testid="stSidebar"] [data-testid="stCaptionContainer"],
        [data-testid="stSidebar"] small {
            color: rgba(219, 229, 235, 0.72) !important;
            text-transform: uppercase;
            letter-spacing: .08em;
            font-size: .68rem;
            font-weight: 700;
        }

        [data-testid="stSidebar"] hr {
            border-color: rgba(255, 255, 255, 0.13);
        }

        [data-testid="stSidebar"] [role="radiogroup"] label,
        [data-testid="stSidebar"] [data-baseweb="select"] > div {
            border: 1px solid rgba(255, 255, 255, 0.12);
            background: rgba(255, 255, 255, 0.055);
            border-radius: var(--ds-radius-sm);
            margin-bottom: .32rem;
            transition: transform var(--ds-fast), background var(--ds-fast), border-color var(--ds-fast);
        }

        [data-testid="stSidebar"] [role="radiogroup"] label:hover {
            transform: translateX(2px);
            background: rgba(255, 255, 255, 0.11);
            border-color: rgba(255, 255, 255, 0.24);
        }

        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
            background: linear-gradient(90deg, rgba(217, 149, 33, 0.24), rgba(255, 255, 255, 0.08));
            border-color: rgba(217, 149, 33, 0.66);
            box-shadow: inset 3px 0 0 var(--ds-amber);
        }

        h1, h2, h3 {
            color: var(--ds-ink);
            letter-spacing: -0.01em;
        }

        h1 {
            font-size: clamp(1.9rem, 2.2vw, 2.55rem);
            font-weight: 800;
            line-height: 1.08;
            margin-bottom: .25rem;
        }

        h2, h3 {
            font-weight: 760;
        }

        div[data-testid="stHeadingWithActionElements"]:has(h2) {
            display: none;
        }

        p, li, label, [data-testid="stMarkdownContainer"] {
            color: var(--ds-ink);
        }

        [data-testid="stCaptionContainer"] {
            color: var(--ds-muted);
            line-height: 1.45;
        }

        [data-testid="stVerticalBlockBorderWrapper"] {
            border: 1px solid rgba(44, 100, 180, 0.20);
            border-radius: var(--ds-radius) !important;
            background: rgba(14, 21, 32, 0.85);
            box-shadow: var(--ds-shadow);
        }

        div[data-testid="stMetric"] {
            background: linear-gradient(145deg, #111a27, #0d1520);
            border: 1px solid rgba(44, 100, 180, 0.22);
            border-top: 1px solid rgba(44, 100, 180, 0.40);
            border-radius: var(--ds-radius);
            padding: .85rem .95rem;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.06),
                0 20px 40px rgba(0,0,0,0.40);
            position: relative;
            overflow: hidden;
        }

        div[data-testid="stMetric"]::before {
            content: "";
            position: absolute;
            bottom: 0; left: 10%; right: 10%;
            height: 1px;
            background: linear-gradient(90deg, transparent, #f59e0b, transparent);
        }

        div[data-testid="stMetric"] label {
            color: var(--ds-muted) !important;
            font-weight: 600;
            font-size: .76rem;
            text-transform: uppercase;
            letter-spacing: .06em;
        }

        div[data-testid="stMetricValue"] {
            color: var(--ds-ink);
            font-weight: 800;
            text-shadow: 0 0 40px rgba(245, 158, 11, 0.20);
        }

        div[data-testid="stMetricDelta"] {
            font-weight: 600;
        }

        div[data-testid="stDataFrame"],
        div[data-testid="stDataEditor"] {
            background: rgba(8, 13, 20, 0.95);
            border: 1px solid rgba(44, 100, 180, 0.22);
            border-radius: var(--ds-radius);
            overflow: hidden;
            box-shadow: 0 14px 34px rgba(0, 0, 0, 0.30);
        }

        [data-testid="stDataFrame"] div,
        [data-testid="stDataEditor"] div {
            font-size: .88rem;
        }

        button[kind="primary"], .stButton > button[kind="primary"] {
            background: linear-gradient(175deg, #f59e0b, #d97706);
            color: #080d14;
            font-weight: 700;
            border: none;
            box-shadow:
                0 1px 0 rgba(255,255,255,0.25) inset,
                0 0 0 1px rgba(245,158,11,0.60),
                0 8px 24px rgba(245,158,11,0.28);
        }

        .stButton > button {
            border-radius: var(--ds-radius-sm);
            border: 1px solid rgba(44, 100, 180, 0.25);
            background: rgba(14, 21, 32, 0.80);
            color: var(--ds-ink);
            transition: transform var(--ds-fast), box-shadow var(--ds-fast), border-color var(--ds-fast);
            font-weight: 600;
            letter-spacing: 0;
        }

        .stButton > button:hover {
            transform: translateY(-1px);
            border-color: rgba(44, 100, 180, 0.55);
            box-shadow: 0 8px 20px rgba(0, 0, 0, 0.30);
        }

        [data-baseweb="input"] > div,
        [data-baseweb="textarea"] textarea,
        [data-baseweb="select"] > div {
            border-radius: var(--ds-radius-sm);
            border-color: rgba(44, 100, 180, 0.25);
            background-color: rgba(8, 13, 20, 0.90);
            transition: box-shadow var(--ds-fast), border-color var(--ds-fast);
        }

        [data-baseweb="input"] input,
        [data-baseweb="textarea"] textarea {
            color: var(--ds-ink) !important;
            caret-color: var(--ds-blue);
        }

        [data-baseweb="input"] input::placeholder,
        [data-baseweb="textarea"] textarea::placeholder {
            color: var(--ds-faint) !important;
            opacity: 1;
        }

        [data-baseweb="input"] > div:focus-within,
        [data-baseweb="textarea"] textarea:focus,
        [data-baseweb="select"] > div:focus-within {
            border-color: #3b82f6 !important;
            box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.18);
        }

        .stButton > button:disabled,
        .stButton > button:disabled:hover,
        button:disabled,
        button:disabled:hover {
            color: var(--ds-faint) !important;
            background: rgba(14, 21, 32, 0.50) !important;
            border-color: rgba(44, 100, 180, 0.12) !important;
            box-shadow: none !important;
            transform: none !important;
        }

        [data-testid="stExpander"] {
            background: rgba(10, 16, 26, 0.90);
            border: 1px solid rgba(44, 100, 180, 0.20);
            border-radius: var(--ds-radius);
            box-shadow: 0 8px 24px rgba(0, 0, 0, 0.32);
            overflow: hidden;
        }

        [data-testid="stExpander"] summary {
            font-weight: 600;
            color: var(--ds-ink);
            background: rgba(14, 21, 35, 0.95);
            border-bottom: 1px solid rgba(44, 100, 180, 0.15);
        }

        [data-baseweb="tab-list"] {
            gap: .35rem;
            border-bottom: 1px solid rgba(44, 100, 180, 0.18);
        }

        [data-baseweb="tab"] {
            border-radius: var(--ds-radius-sm) var(--ds-radius-sm) 0 0;
            color: var(--ds-muted);
            font-weight: 600;
            transition: background var(--ds-fast), color var(--ds-fast);
        }

        [data-baseweb="tab"][aria-selected="true"] {
            background: rgba(245, 158, 11, 0.08);
            color: #f59e0b;
            box-shadow: inset 0 -3px 0 #f59e0b;
            font-weight: 700;
        }

        [data-testid="stAlert"] {
            background: rgba(8, 13, 20, 0.92);
            border-left: 4px solid currentColor;
            border-radius: var(--ds-radius);
            color: var(--ds-muted);
        }

        .ds-brand-shell {
            border: 1px solid rgba(255,255,255,.12);
            border-radius: 8px;
            padding: .9rem .85rem;
            background:
                linear-gradient(135deg, rgba(255,255,255,.12), rgba(255,255,255,.04));
            margin-bottom: 1rem;
        }

        .ds-brand-mark {
            display: inline-grid;
            place-items: center;
            width: 34px;
            height: 34px;
            border-radius: 8px;
            background: linear-gradient(135deg, #d99521, #f5c76b);
            color: #102c42;
            font-weight: 900;
            margin-right: .55rem;
            box-shadow: 0 10px 28px rgba(217,149,33,.24);
        }

        .ds-brand-row {
            display: flex;
            align-items: center;
            gap: .2rem;
        }

        .ds-brand-title {
            font-size: 1.08rem;
            font-weight: 860;
            color: #ffffff;
            line-height: 1.05;
        }

        .ds-brand-subtitle {
            margin-top: .18rem;
            color: rgba(219,229,235,.72);
            font-size: .74rem;
            font-weight: 650;
        }

        .ds-sidebar-chip {
            display: inline-flex;
            align-items: center;
            gap: .35rem;
            padding: .22rem .5rem;
            border-radius: 999px;
            background: rgba(47, 143, 91, .18);
            border: 1px solid rgba(47,143,91,.42);
            color: #dff8e8;
            font-size: .72rem;
            font-weight: 760;
            margin-bottom: .35rem;
        }

        .ds-motion-note {
            display: inline-block;
            border: 1px solid rgba(217,149,33,.34);
            background:
                linear-gradient(90deg, rgba(217,149,33,.10), rgba(44,116,167,.08));
            color: var(--ds-navy);
            border-radius: 999px;
            padding: .18rem .55rem;
            font-size: .72rem;
            font-weight: 760;
        }

        .ds-badge {
            display:inline-flex;
            align-items:center;
            gap:.32rem;
            padding:3px 10px;
            border-radius:999px;
            font-size:12px;
            font-weight:760;
            letter-spacing:0;
            border:1px solid rgba(18,50,74,.08);
            box-shadow: inset 0 1px 0 rgba(255,255,255,.72);
        }

        .ds-ai-shimmer {
            height: 8px;
            max-width: 260px;
            border-radius: 999px;
            background: linear-gradient(90deg, #e8edf1 0%, #f7faf9 45%, #dfe8ee 78%);
            background-size: 280px 100%;
            animation: ds-shimmer 1.8s linear infinite;
            margin-top: .35rem;
        }

        .ds-home-hero {
            display: grid;
            grid-template-columns: minmax(0, 1fr) auto;
            gap: 1rem;
            align-items: end;
            padding: 1.05rem 1.15rem;
            margin-bottom: 1rem;
            border: 1px solid rgba(18, 50, 74, 0.10);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(135deg, rgba(18, 50, 74, 0.98), rgba(30, 70, 109, 0.94) 58%, rgba(217, 149, 33, 0.18)),
                repeating-linear-gradient(135deg, rgba(255,255,255,.08) 0 1px, transparent 1px 12px);
            box-shadow: 0 22px 60px rgba(18, 50, 74, 0.18);
        }

        .ds-home-hero h1 {
            color: #ffffff;
            margin: .15rem 0 .35rem;
        }

        .ds-home-kicker {
            color: #f4c76d;
            font-size: .73rem;
            text-transform: uppercase;
            letter-spacing: .08em;
            font-weight: 820;
        }

        .ds-home-hero-copy {
            color: rgba(235, 242, 246, .86);
            max-width: 880px;
            font-size: .96rem;
            line-height: 1.5;
        }

        .ds-home-hero-meta {
            min-width: 260px;
            border: 1px solid rgba(255,255,255,.15);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.08);
            padding: .75rem .85rem;
            color: rgba(255,255,255,.88);
        }

        .ds-home-meta-label {
            color: rgba(219,229,235,.72);
            font-size: .68rem;
            text-transform: uppercase;
            letter-spacing: .08em;
            font-weight: 800;
        }

        .ds-home-meta-value {
            color: #ffffff;
            font-weight: 820;
            margin-bottom: .4rem;
        }

        .ds-section-title {
            display: flex;
            align-items: center;
            justify-content: space-between;
            gap: .8rem;
            margin: 1rem 0 .45rem;
        }

        .ds-section-title h3 {
            margin: 0;
            font-size: 1rem;
            text-transform: uppercase;
            letter-spacing: .055em;
        }

        .ds-panel {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.88);
            box-shadow: var(--ds-shadow);
            padding: 1rem;
            margin-bottom: 1rem;
        }

        .ds-health-card {
            border: 1px solid rgba(18, 50, 74, 0.10);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(244,247,248,.94));
            box-shadow: var(--ds-shadow);
            padding: 1rem;
            margin-bottom: 1rem;
        }

        .ds-health-top {
            display: flex;
            align-items: center;
            gap: 1rem;
        }

        .ds-health-ring {
            width: 112px;
            height: 112px;
            border-radius: 999px;
            display: grid;
            place-items: center;
            background: conic-gradient(var(--ds-green) 0 78%, #e2e8ed 78% 100%);
            box-shadow: inset 0 0 0 9px #ffffff, 0 14px 32px rgba(18,50,74,.10);
            flex: 0 0 auto;
        }

        .ds-health-ring-inner {
            width: 76px;
            height: 76px;
            border-radius: 999px;
            background: #ffffff;
            display: grid;
            place-items: center;
            text-align: center;
            color: var(--ds-ink);
            font-weight: 860;
            line-height: 1.05;
        }

        .ds-health-ring-inner span {
            display: block;
            color: var(--ds-green);
            font-size: .7rem;
            text-transform: uppercase;
            letter-spacing: .05em;
        }

        .ds-health-list {
            display: grid;
            gap: .45rem;
            margin-top: .85rem;
        }

        .ds-health-item {
            display: flex;
            justify-content: space-between;
            gap: .7rem;
            border-bottom: 1px solid rgba(217,224,231,.72);
            padding-bottom: .4rem;
            font-size: .86rem;
        }

        .ds-health-item:last-child {
            border-bottom: 0;
            padding-bottom: 0;
        }

        .ds-health-item strong {
            color: var(--ds-ink);
        }

        .ds-health-item span {
            color: var(--ds-muted);
            font-weight: 740;
        }

        .ds-empty-command {
            border: 1px dashed rgba(44,116,167,.35);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.80);
            padding: 1.25rem;
            box-shadow: var(--ds-shadow);
        }

        .ds-page-head {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: 1.1rem;
            margin-bottom: .85rem;
        }

        .ds-page-head-body {
            display: flex;
            align-items: flex-start;
            gap: 1.1rem;
            flex: 1;
            min-width: 0;
            overflow: hidden;
        }

        .ds-page-icon {
            display: flex;
            align-items: center;
            justify-content: center;
            width: 58px; height: 58px;
            border-radius: 14px;
            flex-shrink: 0;
            margin-top: .1rem;
        }

        .ds-page-icon svg {
            width: 28px; height: 28px;
            stroke-width: 1.6;
            fill: none;
            stroke-linecap: round;
            stroke-linejoin: round;
        }

        .ds-page-head h1 {
            margin: .15rem 0 .25rem;
            overflow-wrap: break-word;
            word-break: break-word;
            white-space: normal;
            max-width: 100%;
        }

        .ds-page-kicker {
            color: var(--ds-blue);
            font-size: .72rem;
            font-weight: 820;
            letter-spacing: .08em;
            text-transform: uppercase;
        }

        .ds-page-copy {
            color: var(--ds-muted);
            max-width: 720px;
            line-height: 1.48;
            font-size: .96rem;
        }

        .ds-page-meta {
            min-width: 230px;
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.86);
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .82rem;
        }

        @media (max-width: 1180px) {
            .ds-page-head {
                flex-direction: column;
            }

            .ds-page-meta {
                min-width: 0;
                width: 100%;
            }
        }

        .ds-register-band {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.96), rgba(247,249,250,.92));
            box-shadow: var(--ds-shadow);
            padding: .9rem 1rem;
            margin-bottom: .8rem;
        }

        /* ── unified panel title row (all pages share this) ─── */
        .ds-register-title-row,
        .ds-compare-card-title,
        .ds-proc-workbench-head,
        .ds-proc-title-row,
        .ds-proc-result-title,
        .ds-equip-title-row,
        .ds-tender-title-row,
        .ds-rfi-title-row,
        .ds-defect-title-row,
        .ds-action-title-row,
        .ds-ai-title-row,
        .ds-knowledge-title-row,
        .ds-audit-title-row,
        .ds-panel-title-row {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: .75rem;
            margin-bottom: .55rem;
        }

        .ds-register-title-row h3,
        .ds-compare-card-title h3,
        .ds-proc-workbench-head h3,
        .ds-proc-title-row h3,
        .ds-proc-result-title h3,
        .ds-equip-title-row h3,
        .ds-tender-title-row h3,
        .ds-rfi-title-row h3,
        .ds-defect-title-row h3,
        .ds-action-title-row h3,
        .ds-ai-title-row h3,
        .ds-knowledge-title-row h3,
        .ds-audit-title-row h3,
        .ds-panel-title-row h3 {
            margin: 0;
            color: var(--ds-ink);
            font-size: .94rem;
            text-transform: uppercase;
            letter-spacing: .045em;
        }

        .ds-register-title-row span,
        .ds-compare-card-title span,
        .ds-proc-workbench-head span,
        .ds-proc-title-row span,
        .ds-proc-result-title span,
        .ds-equip-title-row span,
        .ds-tender-title-row span,
        .ds-rfi-title-row span,
        .ds-defect-title-row span,
        .ds-action-title-row span,
        .ds-ai-title-row span,
        .ds-knowledge-title-row span,
        .ds-audit-title-row span,
        .ds-panel-title-row span {
            display: block;
            margin-top: .18rem;
            color: var(--ds-muted);
            font-size: .78rem;
            line-height: 1.35;
        }

        .ds-doc-inspector {
            border: 1px solid rgba(18,50,74,.10);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(244,247,248,.94));
            box-shadow: var(--ds-shadow);
            padding: .95rem;
            margin-bottom: 1rem;
        }

        .ds-doc-title {
            display: flex;
            align-items: flex-start;
            justify-content: space-between;
            gap: .7rem;
            margin-bottom: .7rem;
        }

        .ds-doc-title h3 {
            margin: 0;
            font-size: 1rem;
            line-height: 1.18;
        }

        .ds-doc-preview {
            height: 160px;
            border: 1px solid #cfd9e1;
            border-radius: var(--ds-radius-sm);
            background:
                linear-gradient(90deg, rgba(18,50,74,.08) 1px, transparent 1px),
                linear-gradient(180deg, rgba(18,50,74,.08) 1px, transparent 1px),
                linear-gradient(135deg, transparent 0 42%, rgba(44,116,167,.18) 42% 43%, transparent 43%),
                #f8faf9;
            background-size: 20px 20px, 20px 20px, 100% 100%, 100% 100%;
            position: relative;
            overflow: hidden;
            margin: .55rem 0 .75rem;
        }

        .ds-doc-preview::before,
        .ds-doc-preview::after {
            content: "";
            position: absolute;
            border: 2px solid rgba(18,50,74,.28);
            border-radius: 4px;
        }

        .ds-doc-preview::before {
            inset: 24px 34px 56px 28px;
        }

        .ds-doc-preview::after {
            width: 58px;
            height: 44px;
            right: 34px;
            bottom: 26px;
        }

        .ds-doc-meta-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: .5rem;
            margin-bottom: .75rem;
        }

        .ds-doc-meta {
            border: 1px solid rgba(217,224,231,.9);
            border-radius: var(--ds-radius-sm);
            background: rgba(255,255,255,.78);
            padding: .48rem .55rem;
        }

        .ds-doc-meta-label {
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-doc-meta-value {
            color: var(--ds-ink);
            font-weight: 760;
            font-size: .86rem;
            margin-top: .12rem;
            overflow-wrap: anywhere;
        }

        .ds-register-empty {
            min-height: 220px;
            display: grid;
            place-items: center;
            text-align: center;
            border: 1px dashed rgba(44,116,167,.35);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.72);
            color: var(--ds-muted);
            padding: 1.2rem;
        }

        /* ─────────────────────────────────────────────────────────────────────
           REGISTER GROUPED VIEW — hierarchical document shelf
        ───────────────────────────────────────────────────────────────────── */
        .ds-reg-view { display: flex; flex-direction: column; gap: 0.45rem; }

        .ds-reg-series {
            border-radius: 10px;
            overflow: hidden;
        }

        .ds-reg-series-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.52rem 0.85rem;
            position: sticky; top: 0; z-index: 2;
        }

        .ds-reg-series-name {
            font-family: "Syne", sans-serif;
            font-size: 0.72rem; font-weight: 700;
            letter-spacing: 0.09em; text-transform: uppercase;
        }

        .ds-reg-series-count {
            font-family: "DM Mono", monospace;
            font-size: 0.65rem;
            padding: 0.08rem 0.45rem;
            border-radius: 999px;
        }

        .ds-reg-subseries-header { padding-left: 1.1rem !important; }

        .ds-reg-slot {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.52rem 0.85rem;
            border-top: 1px solid transparent;
            gap: 0.7rem;
            transition: background 160ms ease;
        }

        .ds-reg-subseries-slot { padding-left: 1.4rem; }

        .ds-reg-slot-main { flex: 1; min-width: 0; }

        .ds-reg-slot-placeholder {
            font-family: "DM Mono", monospace;
            font-size: 0.62rem;
            text-transform: uppercase;
            letter-spacing: 0.05em;
            margin-bottom: 0.12rem;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }

        .ds-reg-slot-family {
            font-size: 0.83rem; font-weight: 500;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }

        .ds-reg-slot-filename {
            font-family: "DM Mono", monospace;
            font-size: 0.64rem;
            margin-top: 0.08rem;
            white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
            opacity: 0.65;
        }

        .ds-reg-slot-meta {
            display: flex; align-items: center;
            gap: 0.35rem; flex-shrink: 0;
        }

        .ds-reg-rev {
            font-family: "DM Mono", monospace;
            font-size: 0.68rem; font-weight: 600;
            padding: 0.1rem 0.42rem;
            border-radius: 4px;
            min-width: 1.6rem; text-align: center;
        }

        .ds-reg-status {
            font-size: 0.62rem; font-weight: 700;
            letter-spacing: 0.05em; text-transform: uppercase;
            padding: 0.1rem 0.48rem; border-radius: 4px;
            white-space: nowrap;
        }

        .ds-reg-tag {
            font-family: "DM Mono", monospace;
            font-size: 0.60rem;
            padding: 0.1rem 0.38rem; border-radius: 3px;
            white-space: nowrap;
        }

        .ds-reg-priority-dot {
            width: 6px; height: 6px;
            border-radius: 999px; flex-shrink: 0;
        }

        .ds-reg-slot--superseded { opacity: 0.50; }
        .ds-reg-slot--void       { opacity: 0.35; }

        .ds-reg-slot-filename {
            font-family: "DM Mono", monospace;
            font-size: 0.60rem;
            opacity: 0.55;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
            margin-top: 0.1rem;
        }

        .ds-reg-slot-tags {
            display: flex;
            flex-wrap: wrap;
            gap: 0.25rem;
            margin-top: 0.22rem;
        }

        .ds-reg-subseries-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: 0.32rem 0.85rem 0.32rem 1.4rem;
            font-size: 0.72rem;
            font-weight: 600;
            letter-spacing: 0.04em;
            text-transform: uppercase;
        }

        .ds-reg-series-count {
            font-size: 0.62rem;
            font-weight: 500;
            opacity: 0.6;
            font-family: "DM Mono", monospace;
        }

        .ds-compare-summary {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-compare-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.88);
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
        }

        .ds-compare-stat-label {
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-compare-stat-value {
            color: var(--ds-ink);
            font-size: 1.45rem;
            line-height: 1.1;
            font-weight: 860;
            margin-top: .18rem;
        }

        .ds-diff-lines {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius-sm);
            background: #fbfcfb;
            overflow: hidden;
            font-family: "Cascadia Mono", "Consolas", monospace;
            font-size: .78rem;
        }

        .ds-diff-line {
            display: grid;
            grid-template-columns: 2.2rem 1fr;
            gap: .55rem;
            padding: .28rem .55rem;
            border-bottom: 1px solid rgba(217,224,231,.72);
        }

        .ds-diff-line:last-child {
            border-bottom: 0;
        }

        .ds-diff-line.add {
            background: rgba(47,143,91,.10);
            color: #246B43;
        }

        .ds-diff-line.del {
            background: rgba(199,71,53,.10);
            color: #9B2D20;
        }

        .ds-diff-line.neutral {
            color: var(--ds-muted);
        }

        .ds-ai-review-stats {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .55rem;
            margin: .72rem 0 .75rem;
        }

        .ds-ai-review-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius-sm);
            background: rgba(255,255,255,.82);
            padding: .52rem .62rem;
        }

        .ds-ai-review-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.08rem;
            line-height: 1.08;
            margin-bottom: .1rem;
        }

        .ds-ai-review-stat span {
            color: var(--ds-faint);
            font-size: .64rem;
            font-weight: 820;
            letter-spacing: .07em;
            text-transform: uppercase;
        }

        .ds-ai-compare-table-wrap {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.9);
            overflow-x: auto;
            box-shadow: 0 12px 28px rgba(18,50,74,.055);
            margin: .45rem 0 .85rem;
        }

        .ds-ai-compare-table {
            border-collapse: collapse;
            width: 100%;
            min-width: 760px;
            font-size: .78rem;
        }

        .ds-ai-compare-table th {
            background: #f2f6f9;
            color: #43566b;
            font-size: .64rem;
            letter-spacing: .07em;
            text-transform: uppercase;
            text-align: left;
            padding: .58rem .62rem;
            border-bottom: 1px solid var(--ds-line);
            white-space: nowrap;
        }

        .ds-ai-compare-table td {
            padding: .55rem .62rem;
            border-bottom: 1px solid rgba(217,224,231,.72);
            color: var(--ds-ink);
            vertical-align: top;
        }

        .ds-ai-compare-table tr:last-child td {
            border-bottom: 0;
        }

        .ds-ai-compare-table tr.match td {
            background: rgba(47,143,91,.07);
        }

        .ds-ai-compare-table tr.changed td {
            background: rgba(199,71,53,.08);
        }

        .ds-ai-compare-table tr.needs-review td,
        .ds-ai-compare-table tr.missing td {
            background: rgba(217,149,33,.10);
        }

        .ds-ai-status-pill {
            display: inline-flex;
            align-items: center;
            border-radius: 999px;
            font-size: .66rem;
            font-weight: 820;
            padding: .18rem .48rem;
            white-space: nowrap;
        }

        .ds-ai-status-pill.match {
            background: #DCF3E5;
            color: #246B43;
        }

        .ds-ai-status-pill.changed {
            background: #FBE1DC;
            color: #9B2D20;
        }

        .ds-ai-status-pill.needs-review,
        .ds-ai-status-pill.missing {
            background: #FFF1D2;
            color: #90610C;
        }

        .ds-ai-note-grid {
            display: grid;
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: .65rem;
            margin-top: .75rem;
        }

        .ds-ai-note-card {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.86);
            padding: .72rem .78rem;
            min-height: 112px;
        }

        .ds-ai-note-card h4 {
            color: var(--ds-ink);
            font-size: .84rem;
            line-height: 1.2;
            margin: 0 0 .4rem;
        }

        .ds-ai-note-card div {
            color: var(--ds-muted);
            font-size: .8rem;
            line-height: 1.45;
        }

        .ds-stepper {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .5rem;
            margin: .75rem 0 .85rem;
        }

        .ds-step {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.82);
            padding: .62rem .7rem;
            display: flex;
            align-items: center;
            gap: .55rem;
            box-shadow: 0 10px 24px rgba(18,50,74,.045);
        }

        .ds-step.active {
            border-color: rgba(44,116,167,.45);
            background: linear-gradient(180deg, rgba(235,244,251,.96), rgba(255,255,255,.92));
            box-shadow: inset 0 -3px 0 var(--ds-blue), 0 12px 30px rgba(18,50,74,.07);
        }

        .ds-step.done {
            border-color: rgba(47,143,91,.34);
            background: rgba(220,243,229,.48);
        }

        .ds-step-index {
            width: 24px;
            height: 24px;
            border-radius: 999px;
            display: grid;
            place-items: center;
            background: #e7edf2;
            color: var(--ds-navy);
            font-weight: 840;
            font-size: .75rem;
            flex: 0 0 auto;
        }

        .ds-step.active .ds-step-index {
            background: var(--ds-blue);
            color: #fff;
            box-shadow: 0 0 0 4px rgba(44,116,167,.14);
        }

        .ds-step.done .ds-step-index {
            background: var(--ds-green);
            color: #fff;
        }

        .ds-step-label {
            color: var(--ds-ink);
            font-size: .78rem;
            font-weight: 800;
        }

        .ds-tag-summary {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: .55rem;
            margin: .55rem 0 .8rem;
        }

        .ds-tag-stat {
            border: 1px solid rgba(217,224,231,.92);
            border-radius: var(--ds-radius-sm);
            background: rgba(255,255,255,.80);
            padding: .48rem .55rem;
        }

        .ds-tag-stat strong {
            display: block;
            font-size: 1.02rem;
            color: var(--ds-ink);
        }

        .ds-tag-stat span {
            color: var(--ds-faint);
            font-size: .65rem;
            text-transform: uppercase;
            letter-spacing: .06em;
            font-weight: 820;
        }

        .ds-tag-table-legend {
            font-size: 0.78rem;
            line-height: 1.55;
            padding: 0.55rem 0.85rem;
            border-radius: 8px;
            border-left: 3px solid var(--ds-accent);
            margin-bottom: 0.75rem;
            background: var(--ds-surface);
        }

        .ds-tag-table-legend strong { font-weight: 700; }
        .ds-tag-table-legend em { font-style: italic; opacity: 0.9; }

        /* ── Value corroboration matrix ────────────────────────────────────── */
        .ds-tag-value-table-wrap {
            overflow-x: auto;
            border-radius: 10px;
            border: 1px solid var(--ds-line);
            margin-top: 0.65rem;
        }

        .ds-tag-value-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 0.83rem;
        }

        .ds-tag-value-table thead tr { border-bottom: 2px solid var(--ds-line); }

        .ds-tag-value-table th {
            padding: 0.5rem 0.85rem;
            font-size: 0.68rem;
            font-weight: 700;
            letter-spacing: 0.05em;
            text-transform: uppercase;
            text-align: left;
            white-space: nowrap;
        }

        .ds-tag-value-row {
            border-bottom: 1px solid var(--ds-line);
            transition: background 140ms ease;
        }

        .ds-tag-value-row:last-child { border-bottom: none; }
        .ds-tag-row--first { border-top: 2px solid var(--ds-line); }

        .ds-tag-value-tag {
            font-family: "DM Mono", monospace;
            font-size: 0.78rem;
            font-weight: 600;
            padding: 0.55rem 0.85rem;
            vertical-align: top;
            white-space: nowrap;
        }

        .ds-tag-value-attr {
            font-size: 0.72rem;
            font-weight: 500;
            text-transform: capitalize;
            padding: 0.45rem 0.75rem;
            white-space: nowrap;
        }

        .ds-tag-value-cell {
            font-family: "DM Mono", monospace;
            font-size: 0.80rem;
            padding: 0.45rem 0.85rem;
            min-width: 5rem;
        }

        .ds-tag-val--missing   { opacity: 0.35; font-style: italic; }
        .ds-tag-val--canonical { font-weight: 600; color: #0369a1; }

        .ds-tag-value-status { padding: 0.4rem 0.75rem; white-space: nowrap; }

        .ds-tag-pill {
            display: inline-block;
            font-size: 0.62rem;
            font-weight: 700;
            letter-spacing: 0.04em;
            text-transform: uppercase;
            padding: 0.15rem 0.5rem;
            border-radius: 4px;
        }

        .ds-tag-pill--match      { background: rgba(16,185,129,0.12); color: #065f46; border: 1px solid rgba(16,185,129,0.25); }
        .ds-tag-pill--mismatch   { background: rgba(239,68,68,0.10);  color: #991b1b; border: 1px solid rgba(239,68,68,0.25); }
        .ds-tag-pill--partial    { background: rgba(245,158,11,0.10); color: #78350f; border: 1px solid rgba(245,158,11,0.25); }
        .ds-tag-pill--unverified { background: rgba(107,114,128,0.10); color: #374151; border: 1px solid rgba(107,114,128,0.20); }
        .ds-tag-pill--missing    { background: rgba(107,114,128,0.10); color: #374151; border: 1px solid rgba(107,114,128,0.20); }
        .ds-tag-pill--canonical  { background: rgba(3,105,161,0.10);  color: #0369a1; border: 1px solid rgba(3,105,161,0.25); }

        .ds-proc-stepper {
            margin-top: .35rem;
        }

        .ds-proc-summary {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .65rem;
            margin: .55rem 0 .85rem;
        }

        .ds-proc-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-proc-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-green);
        }

        .ds-proc-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-proc-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-proc-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.35rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-proc-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-equip-summary {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-equip-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-equip-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-equip-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-equip-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-equip-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
            overflow-wrap: anywhere;
        }

        .ds-equip-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        /* ── Equipment Document Search — tag-grouped results ── */
        .ds-equip-results {
            display: flex;
            flex-direction: column;
            gap: .7rem;
            margin-top: .5rem;
        }
        .ds-equip-tag-card {
            border: 1px solid var(--ds-line);
            border-left: 3px solid var(--ds-blue);
            border-radius: var(--ds-radius);
            background: linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            overflow: hidden;
        }
        .ds-equip-tag-header {
            display: flex;
            align-items: center;
            justify-content: space-between;
            padding: .55rem .9rem;
            background: rgba(59,130,246,.04);
            border-bottom: 1px solid var(--ds-line);
        }
        .ds-equip-tag-name {
            font-family: "DM Mono", "Fira Code", monospace;
            font-size: .87rem;
            font-weight: 700;
            color: var(--ds-ink);
            letter-spacing: .04em;
        }
        .ds-equip-tag-chips { display: flex; gap: .3rem; align-items: center; }
        .ds-equip-chip {
            font-size: .6rem;
            font-weight: 800;
            text-transform: uppercase;
            letter-spacing: .065em;
            padding: .16rem .48rem;
            border-radius: 99px;
            background: rgba(59,130,246,.08);
            color: var(--ds-blue);
            border: 1px solid rgba(59,130,246,.18);
        }
        .ds-equip-doc-row {
            padding: .5rem .9rem;
            border-bottom: 1px solid var(--ds-line);
        }
        .ds-equip-doc-row:last-child { border-bottom: none; }
        .ds-equip-doc-header {
            display: flex;
            align-items: center;
            gap: .4rem;
            margin-bottom: .4rem;
            flex-wrap: nowrap;
            overflow: hidden;
        }
        .ds-equip-doc-icon {
            width: 12px;
            height: 12px;
            color: var(--ds-faint);
            flex-shrink: 0;
        }
        .ds-equip-doc-name {
            font-size: .74rem;
            font-weight: 600;
            color: var(--ds-muted);
            max-width: 400px;
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            flex-shrink: 1;
        }
        .ds-equip-doc-series {
            font-size: .62rem;
            color: var(--ds-faint);
            padding: .1rem .36rem;
            background: rgba(0,0,0,.04);
            border-radius: 4px;
            white-space: nowrap;
            flex-shrink: 0;
        }
        .ds-equip-doc-rev {
            font-size: .62rem;
            font-family: "DM Mono", monospace;
            color: var(--ds-faint);
            white-space: nowrap;
            flex-shrink: 0;
        }
        .ds-equip-fact-table {
            width: 100%;
            border-collapse: collapse;
            font-size: .74rem;
            table-layout: fixed;
        }
        .ds-equip-fact-table thead th {
            padding: .26rem .52rem;
            text-align: left;
            font-size: .58rem;
            font-weight: 800;
            text-transform: uppercase;
            letter-spacing: .07em;
            color: var(--ds-faint);
            border-bottom: 1px solid var(--ds-line);
        }
        .ds-equip-fact-row td {
            padding: .28rem .52rem;
            border-bottom: 1px solid rgba(44,100,180,.05);
            vertical-align: middle;
            overflow: hidden;
        }
        .ds-equip-fact-row:last-child td { border-bottom: none; }
        .ds-equip-fact-row.mentioned { opacity: .4; }
        .ds-equip-fact-attr {
            font-family: "DM Mono", monospace;
            font-size: .69rem;
            color: var(--ds-muted);
        }
        .ds-equip-fact-value { font-weight: 650; }
        .ds-equip-fact-evidence {
            font-size: .69rem;
            color: var(--ds-muted);
            overflow: hidden;
            text-overflow: ellipsis;
            white-space: nowrap;
            cursor: help;
        }
        .ds-equip-fact-conf {
            text-align: right;
            font-size: .69rem;
            font-family: "DM Mono", monospace;
        }
        .ds-equip-conf--high { color: var(--ds-green); }
        .ds-equip-conf--med  { color: var(--ds-amber); }
        .ds-equip-conf--low  { color: var(--ds-red); }
        .ds-equip-canon {
            display: inline-block;
            font-size: .68rem;
            padding: .1rem .38rem;
            border-radius: 4px;
            white-space: nowrap;
        }
        .ds-equip-canon--match { background: rgba(16,185,129,.1); color: #059669; }
        .ds-equip-canon--diff  { background: rgba(245,158,11,.1); color: #d97706; }
        .ds-equip-canon--none  { color: var(--ds-faint); }

        .ds-tender-summary {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-tender-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-tender-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-tender-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-tender-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-tender-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
            overflow-wrap: anywhere;
        }

        .ds-tender-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-tender-risk {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            padding: .9rem 1rem;
            margin: .45rem 0 .75rem;
            background:
                radial-gradient(circle at 100% 0%, rgba(217,149,33,.16), transparent 38%),
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(247,249,248,.94));
            box-shadow: 0 14px 34px rgba(18,50,74,.07);
        }

        .ds-tender-risk span {
            display: block;
            color: var(--ds-faint);
            font-size: .67rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-tender-risk strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.55rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-tender-risk em {
            display: block;
            color: var(--ds-muted);
            font-style: normal;
            font-size: .78rem;
            margin-top: .35rem;
        }

        .ds-tender-risk.high {
            border-color: rgba(199,71,53,.32);
            background:
                radial-gradient(circle at 100% 0%, rgba(199,71,53,.14), transparent 38%),
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(247,249,248,.94));
        }

        .ds-rfi-summary {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-rfi-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-rfi-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-rfi-stat.risk::before {
            background: var(--ds-red);
        }

        .ds-rfi-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-rfi-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-rfi-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-defect-summary {
            display: grid;
            grid-template-columns: repeat(6, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-defect-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-defect-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-defect-stat.risk::before {
            background: var(--ds-red);
        }

        .ds-defect-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-defect-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-defect-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-action-summary {
            display: grid;
            grid-template-columns: repeat(6, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-action-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-action-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-action-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-action-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-action-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-action-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-ai-summary {
            display: grid;
            grid-template-columns: repeat(4, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-ai-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-ai-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-green);
        }

        .ds-ai-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-ai-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-ai-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-ai-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-knowledge-summary {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-knowledge-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-knowledge-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-green);
        }

        .ds-knowledge-stat.risk::before {
            background: var(--ds-amber);
        }

        .ds-knowledge-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-knowledge-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-knowledge-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        .ds-audit-summary {
            display: grid;
            grid-template-columns: repeat(5, minmax(0, 1fr));
            gap: .65rem;
            margin: .75rem 0 .85rem;
        }

        .ds-audit-stat {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background:
                linear-gradient(180deg, rgba(255,255,255,.98), rgba(246,249,248,.94));
            box-shadow: 0 12px 30px rgba(18,50,74,.055);
            padding: .72rem .8rem;
            position: relative;
            overflow: hidden;
        }

        .ds-audit-stat::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: var(--ds-blue);
        }

        .ds-audit-stat.ai::before {
            background: var(--ds-green);
        }

        .ds-audit-stat.risk::before {
            background: var(--ds-red);
        }

        .ds-audit-stat span {
            display: block;
            color: var(--ds-faint);
            font-size: .66rem;
            text-transform: uppercase;
            letter-spacing: .07em;
            font-weight: 820;
        }

        .ds-audit-stat strong {
            display: block;
            color: var(--ds-ink);
            font-size: 1.25rem;
            line-height: 1.1;
            margin-top: .18rem;
        }

        .ds-audit-stat em {
            display: block;
            margin-top: .2rem;
            color: var(--ds-muted);
            font-size: .72rem;
            font-style: normal;
            font-weight: 720;
        }

        @media (prefers-reduced-motion: reduce) {
            *, *::before, *::after {
                animation-duration: 0.001ms !important;
                transition-duration: 0.001ms !important;
            }
        }

        @media (max-width: 900px) {
            .block-container {
                padding-left: 1rem;
                padding-right: 1rem;
            }

            h1 {
                font-size: 1.75rem;
            }

            .ds-home-hero {
                grid-template-columns: 1fr;
            }

            .ds-compare-summary {
                grid-template-columns: 1fr;
            }

            .ds-ai-review-stats,
            .ds-ai-note-grid {
                grid-template-columns: 1fr;
            }

            .ds-stepper,
            .ds-tag-summary,
            .ds-proc-summary,
            .ds-equip-summary,
            .ds-tender-summary,
            .ds-rfi-summary,
            .ds-defect-summary,
            .ds-action-summary,
            .ds-ai-summary,
            .ds-knowledge-summary,
            .ds-audit-summary {
                grid-template-columns: 1fr;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # ── Light-mode: override dark variables + global background ────────────
    if mode == "light":
        st.markdown(
            """
            <style>
            :root {
                --ds-bg:        #f2f4f7;
                --ds-surface:   #ffffff;
                --ds-surface-2: #f0f3f6;
                --ds-ink:       #0f1c2a;
                --ds-muted:     #4a6378;
                --ds-faint:     #8499ae;
                --ds-line:      #dae1ea;
                --ds-navy:      #0f1c2a;
                --ds-navy-2:    #1e466d;
                --ds-amber:     #d97706;
                --ds-green:     #059669;
                --ds-red:       #dc2626;
                --ds-blue:      #2563eb;
                --ds-shadow:    0 18px 48px rgba(15, 28, 42, 0.08);
            }

            html, body, [data-testid="stAppViewContainer"] {
                background:
                    radial-gradient(circle at 15% 0%, rgba(44,100,167,0.07), transparent 28%),
                    radial-gradient(rgba(15,28,42,0.055) 1.2px, transparent 1.2px),
                    linear-gradient(175deg, #f5f6f3 0%, #f2f4f1 50%, #edf0ed 100%) !important;
                background-size: auto, 28px 28px, 100% 100% !important;
                background-attachment: fixed !important;
                color: #0f1c2a;
            }

            [data-testid="stHeader"] {
                background: rgba(243,245,242,0.90) !important;
                backdrop-filter: blur(16px) !important;
                border-bottom: 1px solid rgba(200,214,224,0.65) !important;
                box-shadow:
                    0 1px 0 rgba(255,255,255,0.85),
                    0 4px 16px rgba(15,28,42,0.04) !important;
            }

            p, li, label,
            [data-testid="stMarkdownContainer"],
            [data-testid="stMarkdownContainer"] p,
            [data-testid="stMarkdownContainer"] li {
                color: #0f1c2a;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )

def render_premium_overlay() -> None:
    """Blueprint Command / Blueprint Day — theme overlay on top of render_theme().

    Dark mode → Blueprint Command (engineering command center).
    Light mode → Blueprint Day (clean professional light).
    Uses Syne + DM Sans + DM Mono fonts in both modes. Surgical selectors only —
    never `*` or broad ancestors that would clobber Material Symbols icon font.
    """
    mode = st.session_state.get("ds_theme_mode", "dark")

    # ── Fonts + shared tokens (same in both modes) ──────────────────────────
    st.markdown(
        """
        <style>
        /* ─────────────────────────────────────────────────────────────────────
           BLUEPRINT COMMAND FONTS  (Syne · DM Sans · DM Mono)
        ───────────────────────────────────────────────────────────────────── */
        @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;500;600;700;800&family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700&family=DM+Mono:wght@400;500&display=swap');

        /* ─────────────────────────────────────────────────────────────────────
           BLUEPRINT COMMAND TOKENS
        ───────────────────────────────────────────────────────────────────── */
        :root {
            --ds-font-display: "Syne", sans-serif;
            --ds-font-body:    "DM Sans", sans-serif;
            --ds-font-mono:    "DM Mono", monospace;

            /* Blueprint palette extensions */
            --bp-amber:      #f59e0b;
            --bp-amber-dim:  #d97706;
            --bp-amber-glow: rgba(245, 158, 11, 0.18);
            --bp-blue:       #3b82f6;
            --bp-blue-glow:  rgba(59, 130, 246, 0.15);
            --bp-border:     rgba(44, 100, 180, 0.18);
            --bp-border-hi:  rgba(44, 100, 180, 0.35);

            /* Elevation shadow system */
            --ds-shadow-xs: 0 1px 3px rgba(0,0,0,.18);
            --ds-shadow-sm: 0 4px 12px rgba(0,0,0,.22), 0 1px 3px rgba(0,0,0,.12);
            --ds-shadow-md: 0 10px 28px rgba(0,0,0,.32), 0 3px 8px rgba(0,0,0,.14);
            --ds-shadow-lg: 0 20px 50px rgba(0,0,0,.42), 0 6px 16px rgba(0,0,0,.16);
            --ds-shadow-xl: 0 36px 80px rgba(0,0,0,.52), 0 10px 24px rgba(0,0,0,.18);

            --ds-ease-spring: cubic-bezier(0.34, 1.56, 0.64, 1);
            --ds-ease-out:    cubic-bezier(0.16, 1, 0.3, 1);
        }

        /* ─────────────────────────────────────────────────────────────────────
           KEYFRAMES  — Blueprint Command animation suite
        ───────────────────────────────────────────────────────────────────── */
        @keyframes prem-rise {
            0%   { opacity: 0; transform: translateY(14px); }
            100% { opacity: 1; transform: translateY(0); }
        }

        @keyframes prem-shimmer {
            0%   { background-position: -500px 0; }
            100% { background-position: 500px 0; }
        }

        @keyframes prem-bar-grow {
            from { transform: scaleY(0); }
            to   { transform: scaleY(1); }
        }

        /* Amber glow pulse on metric tiles and logo */
        @keyframes amber-breathe {
            0%, 100% { filter: drop-shadow(0 0 6px rgba(245,158,11,0.10)); }
            50%       { filter: drop-shadow(0 0 18px rgba(245,158,11,0.40)); }
        }

        /* Logo ambient glow */
        @keyframes prem-logo-glow {
            0%, 100% { filter: drop-shadow(0 0 4px rgba(245,158,11,0.08)); }
            48%       { filter: drop-shadow(0 0 14px rgba(245,158,11,0.38)); }
        }

        /* Blueprint scan line — single pass on page load */
        @keyframes scan-line {
            from { transform: translateY(-100vh); opacity: 0.7; }
            to   { transform: translateY(100vh);  opacity: 0; }
        }

        /* Floating orb decoration */
        @keyframes prem-orb-float {
            0%, 100% { transform: translateY(0) scale(1); }
            55%       { transform: translateY(-8px) scale(1.03); }
        }

        @keyframes prem-slide-in-left {
            from { opacity: 0; transform: translateX(-10px); }
            to   { opacity: 1; transform: translateX(0); }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    # ── Mode-specific visual layer ───────────────────────────────────────────
    if mode == "dark":
        st.markdown(
            """
            <style>
        /* ─────────────────────────────────────────────────────────────────────
           TYPOGRAPHY  —  surgical selectors only, never `*`
           (preserves Streamlit's Material Symbols Rounded icon font)
        ───────────────────────────────────────────────────────────────────── */
        html, body,
        [data-testid="stAppViewContainer"],
        [data-testid="stMarkdownContainer"],
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li,
        [data-testid="stMarkdownContainer"] a,
        [data-testid="stCaptionContainer"],
        [data-testid="stCaptionContainer"] p,
        [data-testid="stWidgetLabel"],
        [data-testid="stWidgetLabel"] label,
        [data-testid="stWidgetLabel"] p,
        [data-baseweb="input"] input,
        [data-baseweb="textarea"] textarea,
        .stButton button,
        [data-baseweb="tab"] button,
        [data-baseweb="select"] div[class],
        [data-testid="stDataFrame"] div,
        [data-testid="stDataEditor"] div {
            font-family: var(--ds-font-body) !important;
        }

        /* Syne display font — headings and large numbers */
        h1, h2, h3, h4 {
            font-family: var(--ds-font-display) !important;
            letter-spacing: -0.02em;
        }

        .ds-brand-title,
        .ds-compare-stat-value,
        .ds-proc-stat strong,
        .ds-equip-stat strong,
        .ds-tender-stat strong,
        div[data-testid="stMetricValue"] > div,
        div[data-testid="stMetricValue"] {
            font-family: var(--ds-font-display) !important;
        }

        code, pre, .ds-diff-lines {
            font-family: var(--ds-font-mono) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           BLUEPRINT CANVAS — dark grid, already set in render_theme()
           This pass reinforces attachment and adds the diagonal accent
        ───────────────────────────────────────────────────────────────────── */
        html, body, [data-testid="stAppViewContainer"] {
            background:
                linear-gradient(
                    135deg,
                    transparent 0%,
                    transparent calc(50% - 0.5px),
                    rgba(44, 100, 180, 0.04) calc(50% - 0.5px),
                    rgba(44, 100, 180, 0.04) calc(50% + 0.5px),
                    transparent calc(50% + 0.5px)
                ),
                linear-gradient(rgba(44,100,180,0.12) 1px, transparent 1px),
                linear-gradient(90deg, rgba(44,100,180,0.12) 1px, transparent 1px),
                linear-gradient(rgba(44,100,180,0.06) 1px, transparent 1px),
                linear-gradient(90deg, rgba(44,100,180,0.06) 1px, transparent 1px),
                #080d14 !important;
            background-size:
                100% 100%,
                60px 60px,
                60px 60px,
                20px 20px,
                20px 20px,
                100% 100% !important;
            background-attachment: fixed !important;
        }

        /* Page load scan line */
        .block-container::before {
            content: "";
            position: fixed;
            inset: 0 0 auto 0;
            height: 2px;
            background: linear-gradient(90deg, transparent, #f59e0b 40%, #3b82f6 60%, transparent);
            animation: scan-line 1.4s ease-out both;
            pointer-events: none;
            z-index: 9999;
        }

        /* ─────────────────────────────────────────────────────────────────────
           TOPBAR — dark command bar
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stHeader"] {
            background: rgba(5, 9, 18, 0.94) !important;
            backdrop-filter: blur(20px) !important;
            border-bottom: 1px solid rgba(44, 100, 180, 0.18) !important;
            box-shadow: 0 1px 0 rgba(44,100,180,0.08), 0 4px 16px rgba(0,0,0,0.40) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           PAGE CONTAINER — entrance
        ───────────────────────────────────────────────────────────────────── */
        .block-container {
            max-width: 1540px !important;
            padding-top: 1.6rem !important;
            animation: prem-rise 380ms var(--ds-ease-out) both !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           ██████████  SIDEBAR  ██████████
           Blueprint Command: deep dark, amber top glow, blueprint grid lines
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stSidebar"] {
            background:
                radial-gradient(ellipse 80% 25% at 50% 0%, rgba(245,158,11,0.09), transparent),
                radial-gradient(ellipse 60% 35% at 50% 100%, rgba(59,130,246,0.06), transparent),
                repeating-linear-gradient(
                    0deg,
                    transparent,
                    transparent 59px,
                    rgba(44,100,180,0.06) 59px,
                    rgba(44,100,180,0.06) 60px
                ),
                linear-gradient(180deg, #050912 0%, #080d18 60%, #070b15 100%) !important;
            border-right: 1px solid rgba(44,100,180,0.15) !important;
            box-shadow: 8px 0 40px rgba(0,0,0,0.70), 1px 0 0 rgba(44,100,180,0.10) !important;
        }

        /* Nav items */
        [data-testid="stSidebar"] [role="radiogroup"] label {
            border: 1px solid rgba(44,100,180,0.14) !important;
            background: rgba(255,255,255,0.028) !important;
            border-radius: 8px !important;
            color: rgba(232, 237, 245, 0.80) !important;
            transition:
                transform 180ms var(--ds-ease-out),
                background 180ms ease,
                border-color 180ms ease,
                box-shadow 180ms ease !important;
        }

        [data-testid="stSidebar"] [role="radiogroup"] label:hover {
            transform: translateX(3px) !important;
            background: rgba(44,100,180,0.08) !important;
            border-color: rgba(44,100,180,0.28) !important;
            box-shadow: 0 4px 12px rgba(0,0,0,0.24) !important;
        }

        /* Active — amber left bar + ambient glow */
        [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
            background: linear-gradient(
                90deg,
                rgba(245,158,11,0.16) 0%,
                rgba(245,158,11,0.05) 50%,
                transparent 100%
            ) !important;
            border-color: rgba(245,158,11,0.35) !important;
            box-shadow:
                inset 4px 0 0 #f59e0b,
                0 0 24px rgba(245,158,11,0.08) !important;
            color: #f59e0b !important;
        }

        /* Brand shell */
        .ds-brand-shell {
            background: rgba(255,255,255,0.04) !important;
            border: 1px solid rgba(44,100,180,0.18) !important;
            border-top: 1px solid rgba(44,100,180,0.30) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.06),
                0 8px 24px rgba(0,0,0,0.32) !important;
        }

        /* ── Brand mark — SVG logo container ─────────────────────────────── */
        .ds-brand-mark {
            width: 46px !important;
            height: 46px !important;
            flex: 0 0 46px !important;
            border-radius: 0 !important;
            background: none !important;
            box-shadow: none !important;
            animation: none !important;
            font-size: 0 !important;
            line-height: 0 !important;
            display: grid !important;
            place-items: center !important;
            margin-right: .7rem !important;
        }

        /* SVG logo — amber glow breathing */
        .ds-brand-mark svg {
            display: block !important;
            width: 46px !important;
            height: 46px !important;
            animation: prem-logo-glow 3.6s ease-in-out infinite !important;
        }

        .ds-brand-title {
            font-family: var(--ds-font-display) !important;
            font-size: 1.08rem !important;
            font-weight: 700 !important;
            letter-spacing: -0.01em !important;
            color: #ffffff !important;
        }

        /* "Scheduler" half — lighter weight */
        .ds-wordmark-light {
            font-weight: 400 !important;
            opacity: 0.60 !important;
        }

        .ds-brand-subtitle {
            color: rgba(143,163,190,0.80) !important;
            font-size: .72rem !important;
            letter-spacing: .04em !important;
        }

        .ds-sidebar-chip {
            background: rgba(16,185,129,0.14) !important;
            border: 1px solid rgba(16,185,129,0.35) !important;
            color: rgba(167,243,208,0.90) !important;
        }

        /* ── Sidebar ambient bottom glow ─────────────────────────────────── */
        [data-testid="stSidebar"]::before {
            content: "" !important;
            position: fixed !important;
            bottom: 0 !important;
            left: 0 !important;
            width: 280px !important;
            height: 140px !important;
            background:
                radial-gradient(ellipse at 30% 90%, rgba(245,158,11,0.08) 0%, transparent 55%),
                radial-gradient(ellipse at 80% 95%, rgba(59,130,246,0.07) 0%, transparent 45%) !important;
            pointer-events: none !important;
            z-index: 0 !important;
        }

        /* ── Staggered column entrance animations ────────────────────────── */
        [data-testid="stColumn"] {
            animation: prem-rise 360ms var(--ds-ease-out) both !important;
        }

        [data-testid="stColumn"]:nth-child(1) { animation-delay:   0ms !important; }
        [data-testid="stColumn"]:nth-child(2) { animation-delay:  55ms !important; }
        [data-testid="stColumn"]:nth-child(3) { animation-delay: 110ms !important; }
        [data-testid="stColumn"]:nth-child(4) { animation-delay: 165ms !important; }
        [data-testid="stColumn"]:nth-child(5) { animation-delay: 220ms !important; }
        [data-testid="stColumn"]:nth-child(6) { animation-delay: 275ms !important; }

        /* ─────────────────────────────────────────────────────────────────────
           HEADINGS — Syne display font
        ───────────────────────────────────────────────────────────────────── */
        h1 {
            font-size: clamp(2.0rem, 2.4vw, 2.8rem) !important;
            font-weight: 800 !important;
            letter-spacing: -0.025em !important;
            line-height: 1.08 !important;
            color: var(--ds-ink) !important;
        }

        h2 {
            font-weight: 700 !important;
            letter-spacing: -0.016em !important;
            color: var(--ds-ink) !important;
        }

        h3 {
            font-weight: 700 !important;
            letter-spacing: -0.010em !important;
            color: var(--ds-ink) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           ██████████  METRIC CARDS  ██████████
           Dark glass · amber underglow · glowing numbers · hover lift
        ───────────────────────────────────────────────────────────────────── */
        div[data-testid="stMetric"] {
            background: linear-gradient(145deg, #111a27, #0d1520) !important;
            border: 1px solid rgba(44, 100, 180, 0.22) !important;
            border-top: 1px solid rgba(44, 100, 180, 0.42) !important;
            border-radius: 12px !important;
            padding: 1.1rem 1.15rem 1rem !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.06),
                0 20px 40px rgba(0,0,0,0.42) !important;
            position: relative !important;
            overflow: hidden !important;
            transition:
                transform 200ms var(--ds-ease-out),
                box-shadow 200ms var(--ds-ease-out) !important;
            animation: prem-rise 380ms var(--ds-ease-out) both !important;
        }

        div[data-testid="stMetric"]:hover {
            transform: translateY(-3px) scale(1.008) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.08),
                0 28px 56px rgba(0,0,0,0.52),
                0 0 0 1px rgba(245,158,11,0.15) !important;
        }

        /* Amber underglow line */
        div[data-testid="stMetric"]::before {
            content: "" !important;
            position: absolute !important;
            bottom: 0 !important;
            left: 10% !important;
            right: 10% !important;
            height: 1px !important;
            background: linear-gradient(90deg, transparent, #f59e0b, transparent) !important;
            transform-origin: center !important;
            animation: prem-bar-grow 700ms var(--ds-ease-out) 100ms both !important;
        }

        /* Corner ambient glow */
        div[data-testid="stMetric"]::after {
            content: "" !important;
            position: absolute !important;
            top: -28px !important;
            right: -28px !important;
            width: 90px !important;
            height: 90px !important;
            border-radius: 999px !important;
            background: radial-gradient(circle, rgba(59,130,246,0.08) 0%, transparent 70%) !important;
            pointer-events: none !important;
        }

        div[data-testid="stMetric"] label,
        div[data-testid="stMetric"] label p {
            font-family: var(--ds-font-body) !important;
            font-size: .70rem !important;
            font-weight: 600 !important;
            text-transform: uppercase !important;
            letter-spacing: .08em !important;
            color: #4d6278 !important;
        }

        div[data-testid="stMetricValue"] {
            font-family: var(--ds-font-display) !important;
            font-size: 2.8rem !important;
            font-weight: 800 !important;
            letter-spacing: -0.04em !important;
            line-height: 1.05 !important;
            color: #e8edf5 !important;
            text-shadow: 0 0 40px rgba(245, 158, 11, 0.22) !important;
        }

        div[data-testid="stMetricDelta"] {
            font-family: var(--ds-font-body) !important;
            font-size: .78rem !important;
            font-weight: 600 !important;
            margin-top: .2rem !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           ██████████  BUTTONS  ██████████
           Primary: bold amber — black text, glow shadow
           Secondary: dark glass
        ───────────────────────────────────────────────────────────────────── */
        button[kind="primary"],
        .stButton > button[kind="primary"] {
            position: relative !important;
            overflow: hidden !important;
            background: linear-gradient(175deg, #f59e0b, #d97706) !important;
            color: #080d14 !important;
            font-family: var(--ds-font-body) !important;
            font-weight: 700 !important;
            border: none !important;
            border-radius: 8px !important;
            box-shadow:
                0 1px 0 rgba(255,255,255,0.25) inset,
                0 0 0 1px rgba(245,158,11,0.60),
                0 8px 24px rgba(245,158,11,0.28) !important;
            transition:
                transform 360ms cubic-bezier(0.34,1.56,0.64,1),
                box-shadow 320ms cubic-bezier(0.16,1,0.3,1) !important;
        }

        button[kind="primary"]:hover,
        .stButton > button[kind="primary"]:hover {
            background: linear-gradient(175deg, #fbbf24, #f59e0b) !important;
            transform: translateY(-6px) !important;
            box-shadow:
                0 1px 0 rgba(255,255,255,0.28) inset,
                0 0 0 1px rgba(245,158,11,0.80),
                0 18px 40px rgba(245,158,11,0.45) !important;
        }

        button[kind="primary"]:active,
        .stButton > button[kind="primary"]:active {
            transform: translateY(0) !important;
            transition: transform 120ms cubic-bezier(0.16,1,0.3,1) !important;
        }

        /* Secondary buttons */
        .stButton > button,
        .stDownloadButton > button,
        .stFormSubmitButton > button {
            border-radius: 8px !important;
            font-family: var(--ds-font-body) !important;
            font-weight: 600 !important;
            background: rgba(14,21,32,0.80) !important;
            border: 1px solid rgba(44,100,180,0.25) !important;
            color: var(--ds-ink) !important;
            transition:
                transform 340ms cubic-bezier(0.34,1.56,0.64,1),
                box-shadow 300ms cubic-bezier(0.16,1,0.3,1),
                border-color 200ms ease !important;
        }

        .stButton > button:hover,
        .stDownloadButton > button:hover,
        .stFormSubmitButton > button:hover {
            transform: translateY(-5px) !important;
            border-color: rgba(44,100,180,0.55) !important;
            box-shadow: 0 12px 28px rgba(0,0,0,0.36) !important;
        }

        .stButton > button:active,
        .stDownloadButton > button:active,
        .stFormSubmitButton > button:active {
            transform: translateY(0) !important;
            transition: transform 120ms cubic-bezier(0.16,1,0.3,1) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           FORM FIELDS — dark inputs with blue focus ring
        ───────────────────────────────────────────────────────────────────── */
        [data-baseweb="input"] > div,
        [data-baseweb="textarea"] textarea,
        [data-baseweb="select"] > div {
            border-radius: 8px !important;
            border-color: rgba(44,100,180,0.25) !important;
            background: rgba(8,13,20,0.90) !important;
            color: var(--ds-ink) !important;
            transition:
                box-shadow 180ms ease,
                border-color 180ms ease !important;
        }

        [data-baseweb="input"] > div:focus-within,
        [data-baseweb="textarea"] textarea:focus,
        [data-baseweb="select"] > div:focus-within {
            border-color: #3b82f6 !important;
            box-shadow: 0 0 0 3px rgba(59,130,246,0.18) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           EXPANDERS — dark glass (without touching icon spans)
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stExpander"] {
            background: rgba(10, 16, 26, 0.90) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-radius: 10px !important;
            box-shadow: 0 8px 24px rgba(0,0,0,0.36) !important;
            overflow: hidden !important;
            transition: box-shadow 200ms var(--ds-ease-out) !important;
        }

        [data-testid="stExpander"]:hover {
            box-shadow: 0 12px 32px rgba(0,0,0,0.45) !important;
        }

        [data-testid="stExpander"] > details > summary,
        [data-testid="stExpander"] summary {
            background: rgba(14,21,35,0.95) !important;
            border-bottom: 1px solid rgba(44,100,180,0.15) !important;
            border-radius: 10px 10px 0 0 !important;
            padding: .65rem .85rem !important;
        }

        /* Expander summary label — font only, NOT icon spans */
        [data-testid="stExpander"] summary p,
        [data-testid="stExpander"] summary [data-testid="stExpanderToggleIcon"] + p {
            font-family: var(--ds-font-body) !important;
            font-weight: 600 !important;
            color: var(--ds-ink) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           TABS — amber underline on active
        ───────────────────────────────────────────────────────────────────── */
        [data-baseweb="tab-list"] {
            gap: .20rem !important;
            border-bottom: 1px solid rgba(44,100,180,0.22) !important;
            padding-bottom: 0 !important;
        }

        [data-baseweb="tab"] {
            font-weight: 500 !important;
            font-size: .875rem !important;
            border-radius: 8px 8px 0 0 !important;
            color: var(--ds-muted) !important;
            padding: .48rem .95rem !important;
            transition: color 140ms ease, background 140ms ease !important;
        }

        [data-baseweb="tab"] button {
            font-family: var(--ds-font-body) !important;
        }

        [data-baseweb="tab"]:hover {
            background: rgba(59,130,246,0.07) !important;
            color: var(--ds-ink) !important;
        }

        [data-baseweb="tab"][aria-selected="true"] {
            background: rgba(245,158,11,0.08) !important;
            color: #f59e0b !important;
            font-weight: 700 !important;
            box-shadow: inset 0 -3px 0 #f59e0b !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           DATA TABLES — dark glass wrapper
           config.toml is base=light so the canvas inside renders with light
           colors. We invert the iframe with CSS filter so it appears dark.
           invert(1): white→#070503, navy text→cream, blue→amber (our accent).
        ───────────────────────────────────────────────────────────────────── */
        div[data-testid="stDataFrame"],
        div[data-testid="stDataEditor"] {
            background: #080e1a !important;
            border: 1px solid rgba(44,100,180,0.28) !important;
            border-top: 1px solid rgba(44,100,180,0.50) !important;
            border-radius: 10px !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 12px 32px rgba(0,0,0,0.45) !important;
            overflow: hidden !important;
        }

        /* Invert the light-theme canvas to produce a dark-looking grid */
        div[data-testid="stDataFrame"] iframe,
        div[data-testid="stDataEditor"] iframe {
            filter: invert(1) !important;
        }

        /* Toolbar strip above data editors */
        div[data-testid="stDataFrame"] [data-testid="stElementToolbar"],
        div[data-testid="stDataEditor"] [data-testid="stElementToolbar"] {
            background: rgba(8,13,20,0.90) !important;
            border-bottom: 1px solid rgba(44,100,180,0.18) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           VERTICAL BLOCK WRAPPERS
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stVerticalBlockBorderWrapper"] {
            background: rgba(14,21,32,0.85) !important;
            border: 1px solid rgba(44,100,180,0.22) !important;
            border-top: 1px solid rgba(44,100,180,0.36) !important;
            border-radius: 12px !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 16px 40px rgba(0,0,0,0.36) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           ALERT / INFO BLOCKS — dark tinted
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stAlert"] {
            background: rgba(8,13,20,0.92) !important;
            border-radius: 8px !important;
            border-left-width: 4px !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           CUSTOM SCROLLBAR — blueprint blue
        ───────────────────────────────────────────────────────────────────── */
        ::-webkit-scrollbar              { width: 5px; height: 5px; }
        ::-webkit-scrollbar-track        { background: #080d14; }
        ::-webkit-scrollbar-thumb        { background: rgba(44,100,180,0.35); border-radius: 999px; }
        ::-webkit-scrollbar-thumb:hover  { background: rgba(245,158,11,0.50); }

        /* ─────────────────────────────────────────────────────────────────────
           HOME HERO — dark command bridge
        ───────────────────────────────────────────────────────────────────── */
        .ds-home-hero {
            background:
                radial-gradient(ellipse 60% 60% at 90%  5%,  rgba(245,158,11,0.14), transparent 65%),
                radial-gradient(ellipse 50% 45% at 10% 95%,  rgba(59,130,246,0.12), transparent 60%),
                linear-gradient(148deg, #05090f 0%, #090e18 45%, #080c16 80%, #060b14 100%),
                repeating-linear-gradient(
                    135deg,
                    rgba(44,100,180,0.06) 0 1px,
                    transparent 1px 20px
                ) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-top: 1px solid rgba(44,100,180,0.38) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 32px 80px rgba(0,0,0,0.56) !important;
            border-radius: 14px !important;
            animation: prem-rise 440ms var(--ds-ease-out) both !important;
        }

        .ds-home-kicker {
            color: #f59e0b !important;
            font-family: var(--ds-font-body) !important;
            font-weight: 700 !important;
            letter-spacing: .12em !important;
        }

        .ds-home-hero h1 {
            font-family: var(--ds-font-display) !important;
            color: #e8edf5 !important;
            letter-spacing: -0.02em !important;
        }

        .ds-home-hero-copy {
            color: rgba(143,163,190,0.92) !important;
        }

        /* Floating decorative orb on meta card */
        .ds-home-hero-meta {
            background: rgba(255,255,255,0.04) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            position: relative !important;
            overflow: visible !important;
        }

        .ds-home-hero-meta::before {
            content: "" !important;
            position: absolute !important;
            top: -16px !important;
            right: -12px !important;
            width: 56px !important;
            height: 56px !important;
            border-radius: 999px !important;
            background: radial-gradient(circle, rgba(245,158,11,0.22) 0%, transparent 70%) !important;
            animation: prem-orb-float 4.2s ease-in-out infinite !important;
            pointer-events: none !important;
        }

        .ds-home-hero-meta::after {
            content: "" !important;
            position: absolute !important;
            bottom: -12px !important;
            right: 18px !important;
            width: 30px !important;
            height: 30px !important;
            border-radius: 4px !important;
            border: 1.5px solid rgba(59,130,246,0.38) !important;
            transform: rotate(22deg) !important;
            animation: prem-orb-float 6s ease-in-out 0.8s infinite !important;
            pointer-events: none !important;
        }

        .ds-home-meta-label {
            color: #4d6278 !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           PANEL CARDS (.ds-panel, .ds-health-card, .ds-register-band, etc.)
           Dark glass: translucent surface + bright top edge
        ───────────────────────────────────────────────────────────────────── */
        .ds-panel,
        .ds-health-card,
        .ds-doc-inspector,
        .ds-register-band {
            background: rgba(14, 21, 32, 0.85) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-top: 1px solid rgba(44,100,180,0.36) !important;
            border-radius: 12px !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 24px 48px rgba(0,0,0,0.40) !important;
        }

        .ds-register-band {
            transition: box-shadow 180ms var(--ds-ease-out), transform 180ms var(--ds-ease-out) !important;
        }

        .ds-register-band:hover {
            transform: translateX(2px) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.07),
                0 24px 48px rgba(0,0,0,0.50),
                0 0 0 1px rgba(245,158,11,0.15) !important;
        }

        /* Tag reconciliation legend box */
        .ds-tag-table-legend {
            background: rgba(10,16,26,0.65) !important;
            border-left-color: #f59e0b !important;
            color: #8fa3be !important;
        }
        .ds-tag-table-legend strong { color: #e8edf5 !important; }

        /* Value corroboration matrix — dark */
        .ds-tag-value-table-wrap {
            border-color: rgba(44,100,180,0.22) !important;
            background: rgba(10,16,26,0.65) !important;
        }
        .ds-tag-value-table thead tr { border-bottom-color: rgba(44,100,180,0.28) !important; }
        .ds-tag-value-table th { color: #4d6278 !important; }
        .ds-tag-value-row { border-bottom-color: rgba(44,100,180,0.10) !important; }
        .ds-tag-value-row:hover { background: rgba(44,100,180,0.06) !important; }
        .ds-tag-row--first { border-top-color: rgba(44,100,180,0.22) !important; }
        .ds-tag-row--mismatch { background: rgba(239,68,68,0.05) !important; }
        .ds-tag-row--unverified { background: rgba(107,114,128,0.04) !important; }
        .ds-tag-value-tag { color: #f59e0b !important; }
        .ds-tag-value-attr { color: #8fa3be !important; }
        .ds-tag-value-cell { color: #c8d8e8 !important; }
        .ds-tag-val--canonical { color: #38bdf8 !important; font-weight: 600; }
        .ds-tag-value-status {}
        .ds-tag-pill--match      { background: rgba(16,185,129,0.14) !important; color: #34d399 !important; border-color: rgba(16,185,129,0.30) !important; }
        .ds-tag-pill--mismatch   { background: rgba(239,68,68,0.14) !important; color: #f87171 !important; border-color: rgba(239,68,68,0.30) !important; }
        .ds-tag-pill--partial    { background: rgba(245,158,11,0.12) !important; color: #fbbf24 !important; border-color: rgba(245,158,11,0.28) !important; }
        .ds-tag-pill--unverified,
        .ds-tag-pill--missing    { background: rgba(77,98,120,0.18) !important; color: #4d6278 !important; border-color: rgba(77,98,120,0.25) !important; }
        .ds-tag-pill--canonical  { background: rgba(56,189,248,0.12) !important; color: #38bdf8 !important; border-color: rgba(56,189,248,0.28) !important; }

        /* Equipment tag cards — dark */
        .ds-equip-tag-card { background: linear-gradient(145deg,#111a27,#0d1520) !important; border-color: rgba(44,100,180,.20) !important; border-left-color: #3b82f6 !important; }
        .ds-equip-tag-header { background: rgba(59,130,246,.05) !important; border-bottom-color: rgba(44,100,180,.15) !important; }
        .ds-equip-tag-name { color: #e8edf5 !important; }
        .ds-equip-chip { background: rgba(59,130,246,.13) !important; color: #60a5fa !important; border-color: rgba(59,130,246,.28) !important; }
        .ds-equip-doc-row { border-bottom-color: rgba(44,100,180,.09) !important; }
        .ds-equip-doc-name { color: #8fa3be !important; }
        .ds-equip-doc-series { background: rgba(255,255,255,.04) !important; color: #4d6278 !important; }
        .ds-equip-doc-rev, .ds-equip-doc-icon { color: #4d6278 !important; }
        .ds-equip-fact-table thead th { color: #4d6278 !important; border-bottom-color: rgba(44,100,180,.14) !important; }
        .ds-equip-fact-row td { border-bottom-color: rgba(44,100,180,.06) !important; color: #c8d8e8 !important; }
        .ds-equip-fact-attr { color: #8fa3be !important; }
        .ds-equip-fact-evidence { color: #8fa3be !important; }
        .ds-equip-conf--high { color: #34d399 !important; }
        .ds-equip-conf--med  { color: #fbbf24 !important; }
        .ds-equip-conf--low  { color: #f87171 !important; }
        .ds-equip-canon--match { background: rgba(16,185,129,.12) !important; color: #34d399 !important; }
        .ds-equip-canon--diff  { background: rgba(245,158,11,.12) !important; color: #fbbf24 !important; }
        .ds-equip-canon--none  { color: #4d6278 !important; }

        /* ─────────────────────────────────────────────────────────────────────
           STAT CARDS — dark glass with left accent bar, hover lift
        ───────────────────────────────────────────────────────────────────── */
        .ds-compare-stat,
        .ds-proc-stat,
        .ds-equip-stat,
        .ds-tender-stat,
        .ds-tag-stat,
        .ds-ai-review-stat {
            background: linear-gradient(145deg, #111a27, #0d1520) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-top: 1px solid rgba(44,100,180,0.36) !important;
            border-radius: 10px !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 12px 28px rgba(0,0,0,0.36) !important;
            transition:
                transform 200ms var(--ds-ease-out),
                box-shadow 200ms var(--ds-ease-out) !important;
        }

        .ds-compare-stat:hover,
        .ds-proc-stat:hover,
        .ds-equip-stat:hover,
        .ds-tender-stat:hover,
        .ds-tag-stat:hover {
            transform: translateY(-3px) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.07),
                0 20px 40px rgba(0,0,0,0.48) !important;
        }

        /* Stat labels and values — light on dark */
        .ds-compare-stat-label,
        .ds-proc-stat span,
        .ds-equip-stat span,
        .ds-tender-stat span,
        .ds-tag-stat span {
            color: #4d6278 !important;
        }

        .ds-compare-stat-value {
            font-family: var(--ds-font-display) !important;
            font-size: 1.85rem !important;
            font-weight: 800 !important;
            letter-spacing: -0.035em !important;
            color: #e8edf5 !important;
        }

        .ds-proc-stat strong,
        .ds-equip-stat strong,
        .ds-tender-stat strong,
        .ds-tag-stat strong {
            font-family: var(--ds-font-display) !important;
            font-size: 1.6rem !important;
            font-weight: 800 !important;
            letter-spacing: -0.025em !important;
            color: #e8edf5 !important;
        }

        /* Accent bars animated */
        .ds-proc-stat::before,
        .ds-equip-stat::before,
        .ds-tender-stat::before {
            width: 4px !important;
            border-radius: 0 3px 3px 0 !important;
            animation: prem-bar-grow 600ms var(--ds-ease-out) 120ms both !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           AI COMPARE TABLE — dark grid
        ───────────────────────────────────────────────────────────────────── */
        .ds-ai-compare-table-wrap {
            background: rgba(8,13,20,0.92) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-radius: 10px !important;
            box-shadow: 0 12px 28px rgba(0,0,0,0.32) !important;
        }

        .ds-ai-compare-table th {
            background: rgba(14,21,32,0.96) !important;
            color: #4d6278 !important;
            font-family: var(--ds-font-body) !important;
            font-weight: 700 !important;
            letter-spacing: .07em !important;
            border-bottom: 1px solid rgba(44,100,180,0.18) !important;
        }

        .ds-ai-compare-table td {
            color: var(--ds-ink) !important;
            border-bottom: 1px solid rgba(44,100,180,0.10) !important;
        }

        .ds-ai-compare-table tr.match td {
            background: rgba(16,185,129,0.08) !important;
        }

        .ds-ai-compare-table tr.changed td {
            background: rgba(239,68,68,0.08) !important;
        }

        .ds-ai-compare-table tr.needs-review td,
        .ds-ai-compare-table tr.missing td {
            background: rgba(245,158,11,0.08) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           AI NOTE CARDS — dark glass
        ───────────────────────────────────────────────────────────────────── */
        .ds-ai-note-card {
            background: rgba(14,21,32,0.85) !important;
            border: 1px solid rgba(44,100,180,0.18) !important;
            border-radius: 10px !important;
            box-shadow: 0 8px 20px rgba(0,0,0,0.30) !important;
            transition: transform 200ms var(--ds-ease-out), box-shadow 200ms var(--ds-ease-out) !important;
        }

        .ds-ai-note-card:hover {
            transform: translateY(-3px) !important;
            box-shadow: 0 16px 36px rgba(0,0,0,0.44) !important;
        }

        .ds-ai-note-card h4 {
            color: var(--ds-ink) !important;
        }

        .ds-ai-note-card div {
            color: var(--ds-muted) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           HEALTH RING — dark glass inner circle
        ───────────────────────────────────────────────────────────────────── */
        .ds-health-ring {
            box-shadow:
                inset 0 0 0 9px #0d1520,
                0 0 0 1px rgba(16,185,129,0.22),
                0 16px 36px rgba(0,0,0,0.40) !important;
            animation: prem-orb-float 6s ease-in-out infinite !important;
        }

        .ds-health-ring-inner {
            background: #0d1520 !important;
            color: #e8edf5 !important;
        }

        .ds-health-item {
            border-bottom-color: rgba(44,100,180,0.14) !important;
        }

        .ds-health-item strong {
            color: var(--ds-ink) !important;
        }

        .ds-health-item span {
            color: var(--ds-muted) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           STEPPER STEPS — dark glass
        ───────────────────────────────────────────────────────────────────── */
        .ds-step {
            background: rgba(14,21,32,0.80) !important;
            border: 1px solid rgba(44,100,180,0.18) !important;
            border-radius: 10px !important;
            transition: box-shadow 200ms var(--ds-ease-out) !important;
        }

        .ds-step.active {
            border-color: rgba(59,130,246,0.40) !important;
            background: linear-gradient(180deg, rgba(59,130,246,0.08), rgba(14,21,32,0.80)) !important;
            box-shadow: inset 0 -3px 0 #3b82f6, 0 12px 30px rgba(0,0,0,0.32) !important;
        }

        .ds-step.done {
            border-color: rgba(16,185,129,0.30) !important;
            background: rgba(16,185,129,0.06) !important;
        }

        .ds-step-label {
            color: var(--ds-ink) !important;
        }

        .ds-step-index {
            background: rgba(44,100,180,0.20) !important;
            color: var(--ds-ink) !important;
        }

        .ds-step.active .ds-step-index {
            background: #3b82f6 !important;
            color: #ffffff !important;
        }

        .ds-step.done .ds-step-index {
            background: #10b981 !important;
            color: #ffffff !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           PAGE ICON — dark glass tile with amber SVG glow
        ───────────────────────────────────────────────────────────────────── */
        .ds-page-icon {
            background: linear-gradient(145deg, #111a27 0%, #0c1520 100%) !important;
            border: 1px solid rgba(44,100,180,0.30) !important;
            border-top: 1px solid rgba(44,100,180,0.55) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.06),
                0 12px 32px rgba(0,0,0,0.45),
                0 0 0 1px rgba(0,0,0,0.20) !important;
            animation: prem-rise 400ms cubic-bezier(0.16,1,0.3,1) 60ms both,
                       amber-breathe 5s ease-in-out 1s infinite !important;
        }

        .ds-page-icon svg {
            stroke: #f59e0b !important;
            filter: drop-shadow(0 0 7px rgba(245,158,11,0.45)) !important;
            transition: filter 300ms ease !important;
        }

        .ds-page-icon:hover svg {
            filter: drop-shadow(0 0 14px rgba(245,158,11,0.75)) !important;
        }

        /* Stagger page-head children entrance */
        .ds-page-head { animation: prem-rise 350ms cubic-bezier(0.16,1,0.3,1) both !important; }
        .ds-page-kicker { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 40ms both !important; }
        .ds-page-head h1 { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 80ms both !important; }
        .ds-page-copy  { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 130ms both !important; }
        .ds-page-meta  { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 180ms both !important; }

        /* ─────────────────────────────────────────────────────────────────────
           PAGE KICKER — amber/blue gradient text
        ───────────────────────────────────────────────────────────────────── */
        .ds-page-kicker {
            background: linear-gradient(90deg, #3b82f6 0%, #f59e0b 100%) !important;
            -webkit-background-clip: text !important;
            -webkit-text-fill-color: transparent !important;
            background-clip: text !important;
            font-family: var(--ds-font-body) !important;
            font-weight: 700 !important;
            letter-spacing: .09em !important;
        }

        .ds-home-hero .ds-home-kicker {
            -webkit-text-fill-color: #f59e0b !important;
            background: none !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           PAGE META CARD — dark glass
        ───────────────────────────────────────────────────────────────────── */
        .ds-page-meta {
            border-radius: 12px !important;
            background: rgba(14,21,32,0.85) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
            border-top: 1px solid rgba(44,100,180,0.36) !important;
            box-shadow:
                inset 0 1px 0 rgba(255,255,255,0.05),
                0 16px 40px rgba(0,0,0,0.36) !important;
        }

        .ds-page-meta p, .ds-page-meta div {
            color: var(--ds-ink) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           DIVIDERS
        ───────────────────────────────────────────────────────────────────── */
        hr {
            border-color: rgba(44,100,180,0.18) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           EMPTY STATES
        ───────────────────────────────────────────────────────────────────── */
        .ds-register-empty,
        .ds-empty-command {
            background: rgba(8,13,20,0.70) !important;
            border-color: rgba(44,100,180,0.25) !important;
            color: var(--ds-muted) !important;
            border-radius: 10px !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           DOC INSPECTOR / META — dark surface
        ───────────────────────────────────────────────────────────────────── */
        .ds-doc-meta {
            background: rgba(14,21,32,0.80) !important;
            border: 1px solid rgba(44,100,180,0.18) !important;
            border-radius: 8px !important;
        }

        .ds-doc-meta-label {
            color: #4d6278 !important;
        }

        .ds-doc-meta-value {
            color: var(--ds-ink) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           DOCUMENT PREVIEW — dark blueprint grid
        ───────────────────────────────────────────────────────────────────── */
        .ds-doc-preview {
            background:
                linear-gradient(rgba(44,100,180,0.10) 1px, transparent 1px),
                linear-gradient(90deg, rgba(44,100,180,0.10) 1px, transparent 1px),
                linear-gradient(rgba(44,100,180,0.05) 1px, transparent 1px),
                linear-gradient(90deg, rgba(44,100,180,0.05) 1px, transparent 1px),
                linear-gradient(135deg, transparent 0 42%, rgba(245,158,11,0.08) 42% 43%, transparent 43%),
                #080d14 !important;
            background-size:
                40px 40px,
                40px 40px,
                8px 8px,
                8px 8px,
                100% 100%,
                100% 100% !important;
            border-color: rgba(44,100,180,0.22) !important;
        }

        .ds-doc-preview::before,
        .ds-doc-preview::after {
            border-color: rgba(44,100,180,0.30) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           DIFF LINES — dark surface
        ───────────────────────────────────────────────────────────────────── */
        .ds-diff-lines {
            background: rgba(5,9,18,0.96) !important;
            border: 1px solid rgba(44,100,180,0.18) !important;
            border-radius: 8px !important;
            font-size: .80rem !important;
            line-height: 1.6 !important;
        }

        .ds-diff-line {
            border-bottom-color: rgba(44,100,180,0.10) !important;
        }

        .ds-diff-line.add {
            background: rgba(16,185,129,0.10) !important;
            color: #34d399 !important;
        }

        .ds-diff-line.del {
            background: rgba(239,68,68,0.10) !important;
            color: #f87171 !important;
        }

        .ds-diff-line.neutral {
            color: var(--ds-muted) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           BADGE / PILLS — dark tinted
        ───────────────────────────────────────────────────────────────────── */
        .ds-badge {
            font-family: var(--ds-font-body) !important;
            font-size: .69rem !important;
            font-weight: 700 !important;
            letter-spacing: .035em !important;
            border-radius: 999px !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           SECTION TITLE — amber/blue gradient left bar
        ───────────────────────────────────────────────────────────────────── */
        .ds-section-title h3 {
            position: relative !important;
            padding-left: .78rem !important;
            color: var(--ds-ink) !important;
        }

        .ds-section-title h3::before {
            content: "" !important;
            position: absolute !important;
            left: 0 !important;
            top: 10% !important;
            bottom: 10% !important;
            width: 3px !important;
            border-radius: 999px !important;
            background: linear-gradient(180deg, #3b82f6, #f59e0b) !important;
            animation: prem-bar-grow 500ms var(--ds-ease-out) both !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           AI SHIMMER BAR — blue→amber→blue
        ───────────────────────────────────────────────────────────────────── */
        .ds-ai-shimmer {
            background: linear-gradient(
                90deg,
                rgba(59,130,246,0.20)   0%,
                rgba(245,158,11,0.40)  45%,
                rgba(59,130,246,0.20)  78%
            ) !important;
            background-size: 360px 100% !important;
            animation: prem-shimmer 1.6s linear infinite !important;
            height: 6px !important;
            border-radius: 999px !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           COMPARISON STAT NUMBERS — entrance animation
        ───────────────────────────────────────────────────────────────────── */
        .ds-compare-stat-value,
        .ds-tag-stat strong,
        .ds-ai-review-stat strong {
            animation: prem-rise 420ms var(--ds-ease-out) both !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           AI REVIEW STATS — dark surface
        ───────────────────────────────────────────────────────────────────── */
        .ds-ai-review-stat {
            background: rgba(14,21,32,0.85) !important;
        }

        .ds-ai-review-stat strong {
            color: #e8edf5 !important;
        }

        .ds-ai-review-stat span {
            color: #4d6278 !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           AI STATUS PILLS — dark surfaces
        ───────────────────────────────────────────────────────────────────── */
        .ds-ai-status-pill.match {
            background: rgba(16,185,129,0.15) !important;
            color: #34d399 !important;
        }

        .ds-ai-status-pill.changed {
            background: rgba(239,68,68,0.15) !important;
            color: #f87171 !important;
        }

        .ds-ai-status-pill.needs-review,
        .ds-ai-status-pill.missing {
            background: rgba(245,158,11,0.15) !important;
            color: #fbbf24 !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           SELECT BOXES — slight lift on focus
        ───────────────────────────────────────────────────────────────────── */
        [data-baseweb="select"]:focus-within {
            transform: translateY(-1px) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           WIDGET LABELS
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stWidgetLabel"] p {
            font-size: .82rem !important;
            font-weight: 600 !important;
            letter-spacing: .02em !important;
            color: var(--ds-muted) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           CAPTION TEXT
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stCaptionContainer"] p {
            font-size: .81rem !important;
            line-height: 1.50 !important;
            color: var(--ds-muted) !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           MARKDOWN BODY TEXT
        ───────────────────────────────────────────────────────────────────── */
        [data-testid="stMarkdownContainer"] p,
        [data-testid="stMarkdownContainer"] li {
            color: var(--ds-ink) !important;
        }

        [data-testid="stMarkdownContainer"] a {
            color: #3b82f6 !important;
        }

        [data-testid="stMarkdownContainer"] a:hover {
            color: #f59e0b !important;
        }

        /* ─────────────────────────────────────────────────────────────────────
           REGISTER GROUPED VIEW — dark Blueprint Command theme
        ───────────────────────────────────────────────────────────────────── */
        .ds-reg-series {
            border: 1px solid rgba(44,100,180,0.22) !important;
            background: rgba(10,16,26,0.70) !important;
        }

        .ds-reg-series-header {
            background: linear-gradient(90deg, rgba(245,158,11,0.08) 0%, rgba(44,100,180,0.04) 60%, transparent 100%) !important;
            border-bottom: 1px solid rgba(44,100,180,0.18) !important;
        }

        .ds-reg-series-name { color: #f59e0b !important; }

        .ds-reg-series-count {
            color: #4d6278 !important;
            background: rgba(44,100,180,0.12) !important;
        }

        .ds-reg-subseries-header {
            background: rgba(44,100,180,0.05) !important;
            border-bottom: 1px solid rgba(44,100,180,0.10) !important;
        }
        .ds-reg-subseries-header .ds-reg-series-name { color: #3b82f6 !important; }

        .ds-reg-slot { border-top-color: rgba(44,100,180,0.08) !important; }
        .ds-reg-slot:hover { background: rgba(44,100,180,0.07) !important; }

        .ds-reg-slot--selected {
            background: rgba(245,158,11,0.07) !important;
            border-left: 3px solid #f59e0b !important;
        }

        .ds-reg-slot-placeholder { color: #3b82f6 !important; }
        .ds-reg-slot-family { color: #e8edf5 !important; }
        .ds-reg-slot-filename { color: #4d6278 !important; }

        .ds-reg-rev {
            background: rgba(245,158,11,0.14) !important;
            color: #f59e0b !important;
            border: 1px solid rgba(245,158,11,0.28) !important;
        }

        .ds-reg-status--draft           { background: rgba(245,158,11,0.12) !important; color: #fbbf24 !important; border: 1px solid rgba(245,158,11,0.28) !important; }
        .ds-reg-status--for-review      { background: rgba(59,130,246,0.12) !important; color: #60a5fa !important; border: 1px solid rgba(59,130,246,0.28) !important; }
        .ds-reg-status--issued          { background: rgba(59,130,246,0.18) !important; color: #93c5fd !important; border: 1px solid rgba(59,130,246,0.35) !important; }
        .ds-reg-status--for-construction{ background: rgba(16,185,129,0.14) !important; color: #34d399 !important; border: 1px solid rgba(16,185,129,0.30) !important; }
        .ds-reg-status--superseded      { background: rgba(77,98,120,0.18) !important;  color: #4d6278 !important; border: 1px solid rgba(77,98,120,0.25) !important; }
        .ds-reg-status--void            { background: rgba(239,68,68,0.12) !important;  color: #f87171 !important; border: 1px solid rgba(239,68,68,0.25) !important; }

        .ds-reg-tag {
            color: #8fa3be !important;
            background: rgba(44,100,180,0.10) !important;
            border: 1px solid rgba(44,100,180,0.20) !important;
        }

        .ds-reg-priority-dot--critical { background: #ef4444 !important; box-shadow: 0 0 6px rgba(239,68,68,0.80) !important; }
        .ds-reg-priority-dot--high     { background: #f59e0b !important; box-shadow: 0 0 5px rgba(245,158,11,0.70) !important; }
        .ds-reg-priority-dot--medium   { background: #3b82f6 !important; }
        .ds-reg-priority-dot--low      { background: #4d6278 !important; }

        .ds-reg-series--unfiled { opacity: 0.75 !important; }
        .ds-reg-series--unfiled .ds-reg-series-name { color: #4d6278 !important; }

        </style>
        """,
        unsafe_allow_html=True,
    )

    else:
        # ── Blueprint Day — professional light theme ─────────────────────────
        st.markdown(
            """
            <style>
            /* ──────────────────────────────────────────────────────────────────
               BLUEPRINT DAY FONTS  (same Syne + DM Sans stack)
            ────────────────────────────────────────────────────────────────── */
            @import url('https://fonts.googleapis.com/css2?family=Syne:wght@400;500;600;700;800&family=DM+Sans:ital,opsz,wght@0,9..40,300;0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700&family=DM+Mono:wght@400;500&display=swap');

            /* ──────────────────────────────────────────────────────────────────
               TYPOGRAPHY — surgical selectors, never `*`
            ────────────────────────────────────────────────────────────────── */
            html, body,
            [data-testid="stAppViewContainer"],
            [data-testid="stMarkdownContainer"],
            [data-testid="stMarkdownContainer"] p,
            [data-testid="stMarkdownContainer"] li,
            [data-testid="stMarkdownContainer"] a,
            [data-testid="stCaptionContainer"],
            [data-testid="stCaptionContainer"] p,
            [data-testid="stWidgetLabel"],
            [data-testid="stWidgetLabel"] label,
            [data-testid="stWidgetLabel"] p,
            [data-baseweb="input"] input,
            [data-baseweb="textarea"] textarea,
            .stButton button,
            [data-baseweb="tab"] button,
            [data-baseweb="select"] div[class],
            [data-testid="stDataFrame"] div,
            [data-testid="stDataEditor"] div {
                font-family: "DM Sans", sans-serif !important;
            }

            h1, h2, h3, h4 {
                font-family: "Syne", sans-serif !important;
                letter-spacing: -0.02em;
            }

            .ds-brand-title,
            .ds-compare-stat-value,
            .ds-proc-stat strong,
            .ds-equip-stat strong,
            .ds-tender-stat strong,
            div[data-testid="stMetricValue"] > div,
            div[data-testid="stMetricValue"] {
                font-family: "Syne", sans-serif !important;
            }

            code, pre, .ds-diff-lines {
                font-family: "DM Mono", monospace !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               TOPBAR — crisp white bar with ink-blue border in light mode
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stHeader"] {
                background: rgba(250,252,254,0.95) !important;
                backdrop-filter: blur(18px) !important;
                border-bottom: 1px solid rgba(200,214,224,0.75) !important;
                box-shadow:
                    0 1px 0 rgba(255,255,255,0.90),
                    0 4px 16px rgba(15,28,42,0.05) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               PAGE CONTAINER
            ────────────────────────────────────────────────────────────────── */
            .block-container {
                max-width: 1540px !important;
                padding-top: 1.6rem !important;
                animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) both !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               SIDEBAR — stays dark (premium SaaS pattern)
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stSidebar"] {
                background:
                    radial-gradient(ellipse 80% 25% at 50% 0%, rgba(245,158,11,0.09), transparent),
                    radial-gradient(ellipse 60% 35% at 50% 100%, rgba(59,130,246,0.06), transparent),
                    linear-gradient(180deg, #050912 0%, #080d18 60%, #070b15 100%) !important;
                border-right: 1px solid rgba(44,100,180,0.15) !important;
                box-shadow: 8px 0 40px rgba(0,0,0,0.60) !important;
            }

            /* ── Force readable text inside the always-dark sidebar ── */
            [data-testid="stSidebar"] p,
            [data-testid="stSidebar"] span,
            [data-testid="stSidebar"] label,
            [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
            [data-testid="stSidebar"] [data-testid="stCaptionContainer"] p,
            [data-testid="stSidebar"] [data-testid="stWidgetLabel"] label,
            [data-testid="stSidebar"] [data-testid="stWidgetLabel"] p,
            [data-testid="stSidebar"] [data-baseweb="select"] div[class] {
                color: rgba(232,237,245,0.85) !important;
            }

            /* ── Sidebar selectbox — dark glass ── */
            [data-testid="stSidebar"] [data-baseweb="select"] > div {
                background: rgba(255,255,255,0.06) !important;
                border-color: rgba(44,100,180,0.28) !important;
                color: rgba(232,237,245,0.90) !important;
            }

            /* ── Sidebar st.write() code blocks (env/actor) ── */
            [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] code {
                background: rgba(255,255,255,0.08) !important;
                color: rgba(232,237,245,0.85) !important;
                border: 1px solid rgba(44,100,180,0.22) !important;
            }

            /* ── Theme toggle button — dark glass, not white ── */
            [data-testid="stSidebar"] .stButton > button {
                background: rgba(255,255,255,0.07) !important;
                border: 1px solid rgba(44,100,180,0.28) !important;
                color: rgba(232,237,245,0.90) !important;
            }

            [data-testid="stSidebar"] .stButton > button:hover {
                background: rgba(255,255,255,0.13) !important;
                border-color: rgba(245,158,11,0.45) !important;
                color: #f59e0b !important;
            }

            [data-testid="stSidebar"] [role="radiogroup"] label {
                border: 1px solid rgba(44,100,180,0.14) !important;
                background: rgba(255,255,255,0.028) !important;
                border-radius: 8px !important;
                color: rgba(232,237,245,0.80) !important;
                transition: transform 280ms cubic-bezier(0.34,1.56,0.64,1), background 220ms, border-color 220ms !important;
            }

            [data-testid="stSidebar"] [role="radiogroup"] label:hover {
                transform: translateX(3px) !important;
                background: rgba(44,100,180,0.08) !important;
                border-color: rgba(44,100,180,0.28) !important;
            }

            [data-testid="stSidebar"] [role="radiogroup"] label:has(input:checked) {
                background: linear-gradient(
                    90deg, rgba(245,158,11,0.16), rgba(245,158,11,0.05) 50%, transparent
                ) !important;
                border-color: rgba(245,158,11,0.35) !important;
                box-shadow: inset 4px 0 0 #f59e0b !important;
                color: #f59e0b !important;
            }

            .ds-brand-shell {
                background: rgba(255,255,255,0.04) !important;
                border: 1px solid rgba(44,100,180,0.18) !important;
                border-top: 1px solid rgba(44,100,180,0.30) !important;
            }

            .ds-brand-mark {
                width: 46px !important; height: 46px !important;
                flex: 0 0 46px !important;
                border-radius: 0 !important; background: none !important;
                box-shadow: none !important; font-size: 0 !important;
                line-height: 0 !important;
                display: grid !important; place-items: center !important;
                margin-right: .7rem !important;
            }

            .ds-brand-mark svg {
                display: block !important; width: 46px !important; height: 46px !important;
                animation: prem-logo-glow 3.6s ease-in-out infinite !important;
            }

            @keyframes prem-logo-glow {
                0%, 100% { filter: drop-shadow(0 0 4px rgba(245,158,11,0.10)); }
                48%       { filter: drop-shadow(0 0 14px rgba(245,158,11,0.42)); }
            }

            .ds-brand-title {
                font-family: "Syne", sans-serif !important;
                font-size: 1.08rem !important; font-weight: 700 !important;
                letter-spacing: -0.01em !important; color: #ffffff !important;
            }

            .ds-wordmark-light { font-weight: 400 !important; opacity: 0.60 !important; }
            .ds-brand-subtitle { color: rgba(143,163,190,0.80) !important; font-size: .72rem !important; }

            .ds-sidebar-chip {
                background: rgba(16,185,129,0.14) !important;
                border: 1px solid rgba(16,185,129,0.35) !important;
                color: rgba(167,243,208,0.90) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               STAGGERED COLUMNS
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stColumn"] { animation: prem-rise 360ms cubic-bezier(0.16,1,0.3,1) both !important; }
            [data-testid="stColumn"]:nth-child(1) { animation-delay:   0ms !important; }
            [data-testid="stColumn"]:nth-child(2) { animation-delay:  55ms !important; }
            [data-testid="stColumn"]:nth-child(3) { animation-delay: 110ms !important; }
            [data-testid="stColumn"]:nth-child(4) { animation-delay: 165ms !important; }
            [data-testid="stColumn"]:nth-child(5) { animation-delay: 220ms !important; }
            [data-testid="stColumn"]:nth-child(6) { animation-delay: 275ms !important; }

            /* ──────────────────────────────────────────────────────────────────
               HEADINGS
            ────────────────────────────────────────────────────────────────── */
            h1 {
                font-size: clamp(2.0rem, 2.4vw, 2.8rem) !important;
                font-weight: 800 !important; letter-spacing: -0.025em !important;
                color: #0f1c2a !important;
            }
            h2 { font-weight: 700 !important; letter-spacing: -0.016em !important; color: #0f1c2a !important; }
            h3 { font-weight: 700 !important; letter-spacing: -0.010em !important; color: #0f1c2a !important; }

            /* ──────────────────────────────────────────────────────────────────
               METRIC CARDS — white glass, navy→amber left bar
            ────────────────────────────────────────────────────────────────── */
            div[data-testid="stMetric"] {
                background: linear-gradient(170deg, #ffffff 0%, #f8fafc 100%) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 12px !important;
                padding: 1.1rem 1.15rem 1rem !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.95),
                    0 12px 28px rgba(15,28,42,0.07) !important;
                position: relative !important; overflow: hidden !important;
                transition: transform 200ms, box-shadow 200ms !important;
                animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) both !important;
            }

            div[data-testid="stMetric"]:hover {
                transform: translateY(-3px) scale(1.008) !important;
                box-shadow: inset 0 1px 0 rgba(255,255,255,0.95),
                    0 20px 44px rgba(15,28,42,0.11) !important;
            }

            div[data-testid="stMetric"]::before {
                content: "" !important;
                position: absolute !important; inset: 0 auto 0 0 !important;
                width: 5px !important;
                background: linear-gradient(180deg, #2563eb 0%, #d97706 100%) !important;
                transform-origin: bottom !important;
                animation: prem-bar-grow 600ms cubic-bezier(0.16,1,0.3,1) 80ms both !important;
                border-radius: 0 3px 3px 0 !important;
            }

            div[data-testid="stMetric"]::after {
                content: "" !important; position: absolute !important;
                top: -24px !important; right: -24px !important;
                width: 88px !important; height: 88px !important;
                border-radius: 999px !important;
                background: radial-gradient(circle, rgba(37,99,235,0.07) 0%, transparent 70%) !important;
                pointer-events: none !important;
            }

            div[data-testid="stMetric"] label,
            div[data-testid="stMetric"] label p {
                font-family: "DM Sans", sans-serif !important;
                font-size: .70rem !important; font-weight: 600 !important;
                text-transform: uppercase !important; letter-spacing: .08em !important;
                color: #8499ae !important;
            }

            div[data-testid="stMetricValue"] {
                font-family: "Syne", sans-serif !important;
                font-size: 2.6rem !important; font-weight: 800 !important;
                letter-spacing: -0.04em !important; line-height: 1.05 !important;
                color: #0f1c2a !important;
            }

            div[data-testid="stMetricDelta"] {
                font-family: "DM Sans", sans-serif !important;
                font-size: .78rem !important; font-weight: 600 !important; margin-top: .2rem !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               PRIMARY BUTTON — navy with shimmer
            ────────────────────────────────────────────────────────────────── */
            button[kind="primary"], .stButton > button[kind="primary"] {
                position: relative !important; overflow: hidden !important;
                background: linear-gradient(175deg, #1c5280 0%, #0d3354 100%) !important;
                color: #ffffff !important;
                font-family: "DM Sans", sans-serif !important; font-weight: 700 !important;
                border: 1px solid rgba(255,255,255,0.12) !important;
                border-radius: 8px !important;
                box-shadow:
                    0 1px 0 rgba(255,255,255,0.14) inset,
                    0 8px 22px rgba(15,28,42,0.22) !important;
                transition: transform 340ms cubic-bezier(0.34,1.56,0.64,1), box-shadow 320ms cubic-bezier(0.16,1,0.3,1) !important;
            }

            button[kind="primary"]:hover, .stButton > button[kind="primary"]:hover {
                background: linear-gradient(175deg, #22608e 0%, #143e64 100%) !important;
                transform: translateY(-5px) !important;
                box-shadow:
                    0 1px 0 rgba(255,255,255,0.16) inset,
                    0 18px 40px rgba(15,28,42,0.30) !important;
            }

            /* Shimmer sweep */
            button[kind="primary"]::before, .stButton > button[kind="primary"]::before {
                content: "" !important; position: absolute !important; inset: 0 !important;
                background: linear-gradient(
                    108deg, transparent 0%, rgba(255,255,255,0) 30%,
                    rgba(255,255,255,0.20) 50%, rgba(255,255,255,0) 70%, transparent 100%
                ) !important;
                background-size: 500px 100% !important;
                background-position: -500px 0 !important;
                background-repeat: no-repeat !important; pointer-events: none !important;
            }

            button[kind="primary"]:hover::before, .stButton > button[kind="primary"]:hover::before {
                animation: prem-shimmer 550ms cubic-bezier(0.16,1,0.3,1) forwards !important;
            }

            /* Secondary buttons */
            .stButton > button {
                border-radius: 8px !important;
                font-family: "DM Sans", sans-serif !important; font-weight: 600 !important;
                background: rgba(255,255,255,0.92) !important;
                border: 1px solid #dae1ea !important; color: #0f1c2a !important;
                transition: transform 340ms cubic-bezier(0.34,1.56,0.64,1), box-shadow 300ms cubic-bezier(0.16,1,0.3,1), border-color 200ms !important;
            }

            .stButton > button:hover {
                transform: translateY(-5px) !important;
                border-color: rgba(37,99,235,0.45) !important;
                background: #ffffff !important;
                box-shadow: 0 12px 28px rgba(15,28,42,0.13) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               FORM FIELDS — clean white with blue focus
            ────────────────────────────────────────────────────────────────── */
            [data-baseweb="input"] > div,
            [data-baseweb="textarea"] textarea,
            [data-baseweb="select"] > div {
                border-radius: 8px !important;
                border-color: #c8d6e2 !important;
                background: rgba(255,255,255,0.98) !important;
                color: #0f1c2a !important;
                transition: box-shadow 180ms, border-color 180ms !important;
            }

            [data-baseweb="input"] > div:focus-within,
            [data-baseweb="textarea"] textarea:focus,
            [data-baseweb="select"] > div:focus-within {
                border-color: #2563eb !important;
                box-shadow: 0 0 0 3px rgba(37,99,235,0.15) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               EXPANDERS — white card
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stExpander"] {
                background: rgba(255,255,255,0.94) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 10px !important;
                box-shadow: 0 6px 18px rgba(15,28,42,0.06) !important;
                overflow: hidden !important;
                transition: box-shadow 200ms !important;
            }

            [data-testid="stExpander"]:hover {
                box-shadow: 0 10px 28px rgba(15,28,42,0.09) !important;
            }

            [data-testid="stExpander"] > details > summary,
            [data-testid="stExpander"] summary {
                background: linear-gradient(90deg, rgba(15,28,42,0.03), rgba(215,147,6,0.02)) !important;
                border-bottom: 1px solid #dae1ea !important;
                border-radius: 10px 10px 0 0 !important;
                padding: .65rem .85rem !important;
            }

            [data-testid="stExpander"] summary p,
            [data-testid="stExpander"] summary [data-testid="stExpanderToggleIcon"] + p {
                font-family: "DM Sans", sans-serif !important;
                font-weight: 600 !important; color: #0f1c2a !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               TABS — amber underline on active
            ────────────────────────────────────────────────────────────────── */
            [data-baseweb="tab-list"] {
                gap: .20rem !important;
                border-bottom: 1.5px solid #dae1ea !important;
            }

            [data-baseweb="tab"] {
                font-weight: 500 !important; font-size: .875rem !important;
                border-radius: 8px 8px 0 0 !important;
                color: #8499ae !important; padding: .48rem .95rem !important;
                transition: color 140ms, background 140ms !important;
            }

            [data-baseweb="tab"] button { font-family: "DM Sans", sans-serif !important; }

            [data-baseweb="tab"]:hover {
                background: rgba(37,99,235,0.05) !important; color: #0f1c2a !important;
            }

            [data-baseweb="tab"][aria-selected="true"] {
                background: rgba(255,255,255,0.90) !important;
                color: #0f1c2a !important; font-weight: 700 !important;
                box-shadow: inset 0 -3px 0 #d97706 !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               DATA TABLES — clean light card
               config.toml is base=light so the canvas renders with light
               colors natively in this mode. No filter needed here.
            ────────────────────────────────────────────────────────────────── */
            div[data-testid="stDataFrame"],
            div[data-testid="stDataEditor"] {
                background: #ffffff !important;
                border: 1px solid #dae1ea !important;
                border-top: 2px solid #2563eb !important;
                border-radius: 10px !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.90),
                    0 4px 16px rgba(15,28,42,0.07) !important;
                overflow: hidden !important;
            }

            /* Explicitly undo the dark-mode invert so light mode is pristine */
            div[data-testid="stDataFrame"] iframe,
            div[data-testid="stDataEditor"] iframe {
                filter: none !important;
                color-scheme: light !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               VERTICAL BLOCK WRAPPERS
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stVerticalBlockBorderWrapper"] {
                background: rgba(255,255,255,0.90) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 12px !important;
                box-shadow: 0 12px 30px rgba(15,28,42,0.07) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               ALERTS
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stAlert"] {
                background: #ffffff !important;
                border-radius: 8px !important; border-left-width: 4px !important;
                box-shadow: 0 4px 12px rgba(15,28,42,0.05) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               SCROLLBAR — Blueprint Day light blue
            ────────────────────────────────────────────────────────────────── */
            ::-webkit-scrollbar              { width: 5px; height: 5px; }
            ::-webkit-scrollbar-track        { background: #f0f3f6; border-radius: 999px; }
            ::-webkit-scrollbar-thumb        { background: rgba(37,99,235,0.22); border-radius: 999px; }
            ::-webkit-scrollbar-thumb:hover  { background: rgba(215,119,6,0.45); }

            /* ──────────────────────────────────────────────────────────────────
               HOME HERO — navy dark panel (looks premium in light mode)
            ────────────────────────────────────────────────────────────────── */
            .ds-home-hero {
                background:
                    radial-gradient(ellipse 55% 55% at 90% 5%, rgba(215,119,6,0.20), transparent 65%),
                    radial-gradient(ellipse 45% 40% at 10% 95%, rgba(37,99,235,0.18), transparent 60%),
                    linear-gradient(148deg, #091724 0%, #112c44 45%, #0d2236 80%, #122a47 100%),
                    repeating-linear-gradient(145deg, rgba(255,255,255,0.025) 0 1px, transparent 1px 18px)
                    !important;
                border: 1px solid rgba(255,255,255,0.09) !important;
                box-shadow: 0 28px 72px rgba(0,0,0,0.20) !important;
                border-radius: 14px !important;
                animation: prem-rise 440ms cubic-bezier(0.16,1,0.3,1) both !important;
            }

            .ds-home-kicker {
                color: #d97706 !important; font-family: "DM Sans", sans-serif !important;
                font-weight: 700 !important; letter-spacing: .12em !important;
            }

            .ds-home-hero h1 {
                font-family: "Syne", sans-serif !important;
                color: #e8edf5 !important; letter-spacing: -0.02em !important;
            }

            .ds-home-hero-copy { color: rgba(143,163,190,0.92) !important; }

            /* ──────────────────────────────────────────────────────────────────
               PANEL CARDS — white glass
            ────────────────────────────────────────────────────────────────── */
            .ds-panel,
            .ds-health-card,
            .ds-doc-inspector,
            .ds-register-band {
                background: linear-gradient(170deg, #ffffff 0%, #f8fafc 100%) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 12px !important;
                box-shadow: 0 12px 28px rgba(15,28,42,0.07) !important;
            }

            .ds-register-band {
                transition: box-shadow 180ms, transform 180ms !important;
            }

            .ds-register-band:hover {
                transform: translateX(2px) !important;
                box-shadow: 0 16px 36px rgba(15,28,42,0.10) !important;
            }

            /* Tag reconciliation legend box — light mode */
            .ds-tag-table-legend {
                background: rgba(244,247,250,0.85) !important;
                border-left-color: #d97706 !important;
                color: #4a5568 !important;
            }
            .ds-tag-table-legend strong { color: #0f1c2a !important; }

            /* Value corroboration matrix — light mode */
            .ds-tag-value-table-wrap {
                border-color: #dae1ea !important;
                background: #ffffff !important;
            }
            .ds-tag-value-table thead tr { border-bottom-color: #dae1ea !important; }
            .ds-tag-value-table th { color: #8499ae !important; }
            .ds-tag-value-row { border-bottom-color: rgba(218,225,234,0.70) !important; }
            .ds-tag-value-row:hover { background: rgba(37,99,235,0.03) !important; }
            .ds-tag-row--first { border-top-color: #dae1ea !important; }
            .ds-tag-row--mismatch { background: rgba(220,38,38,0.04) !important; }
            .ds-tag-row--unverified { background: rgba(107,114,128,0.03) !important; }
            .ds-tag-value-tag { color: #b45309 !important; }
            .ds-tag-value-attr { color: #6b7280 !important; }
            .ds-tag-value-cell { color: #0f1c2a !important; }
            .ds-tag-val--canonical { color: #0369a1 !important; font-weight: 600; }
            .ds-tag-pill--match      { background: rgba(5,150,105,0.10) !important; color: #047857 !important; border-color: rgba(5,150,105,0.25) !important; }
            .ds-tag-pill--mismatch   { background: rgba(220,38,38,0.10) !important; color: #b91c1c !important; border-color: rgba(220,38,38,0.22) !important; }
            .ds-tag-pill--partial    { background: rgba(217,119,6,0.10) !important; color: #b45309 !important; border-color: rgba(217,119,6,0.25) !important; }
            .ds-tag-pill--unverified,
            .ds-tag-pill--missing    { background: rgba(132,153,174,0.12) !important; color: #8499ae !important; border-color: rgba(132,153,174,0.25) !important; }
            .ds-tag-pill--canonical  { background: rgba(3,105,161,0.10) !important; color: #0369a1 !important; border-color: rgba(3,105,161,0.25) !important; }

            /* Equipment tag cards — light */
            .ds-equip-tag-card { background: linear-gradient(170deg,#ffffff,#f8fafc) !important; border-color: #dae1ea !important; border-left-color: #2563eb !important; }
            .ds-equip-tag-header { background: rgba(37,99,235,.03) !important; border-bottom-color: #dae1ea !important; }
            .ds-equip-tag-name { color: #0f1c2a !important; }
            .ds-equip-chip { background: rgba(37,99,235,.07) !important; color: #1d4ed8 !important; border-color: rgba(37,99,235,.14) !important; }
            .ds-equip-doc-row { border-bottom-color: #edf0f4 !important; }
            .ds-equip-doc-name { color: #374151 !important; }
            .ds-equip-doc-series { background: rgba(0,0,0,.04) !important; color: #6b7280 !important; }
            .ds-equip-doc-rev, .ds-equip-doc-icon { color: #9ca3af !important; }
            .ds-equip-fact-table thead th { color: #8499ae !important; border-bottom-color: #dae1ea !important; }
            .ds-equip-fact-row td { border-bottom-color: rgba(218,225,234,.6) !important; color: #0f1c2a !important; }
            .ds-equip-fact-attr { color: #6b7280 !important; }
            .ds-equip-fact-evidence { color: #6b7280 !important; }
            .ds-equip-conf--high { color: #047857 !important; }
            .ds-equip-conf--med  { color: #b45309 !important; }
            .ds-equip-conf--low  { color: #b91c1c !important; }
            .ds-equip-canon--match { background: rgba(5,150,105,.10) !important; color: #047857 !important; }
            .ds-equip-canon--diff  { background: rgba(217,119,6,.10) !important; color: #b45309 !important; }
            .ds-equip-canon--none  { color: #9ca3af !important; }

            /* ──────────────────────────────────────────────────────────────────
               STAT CARDS — white glass with left accent bar (all variants)
            ────────────────────────────────────────────────────────────────── */
            .ds-compare-stat,
            .ds-proc-stat,
            .ds-equip-stat,
            .ds-tender-stat,
            .ds-tag-stat,
            .ds-rfi-stat,
            .ds-defect-stat,
            .ds-action-stat,
            .ds-ai-stat,
            .ds-knowledge-stat,
            .ds-audit-stat,
            .ds-ai-review-stat {
                background: linear-gradient(170deg, #ffffff 0%, #f7fafd 100%) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 10px !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.90),
                    0 8px 20px rgba(15,28,42,0.06) !important;
                transition: transform 200ms, box-shadow 200ms !important;
            }

            .ds-compare-stat:hover, .ds-proc-stat:hover,
            .ds-equip-stat:hover, .ds-tender-stat:hover, .ds-tag-stat:hover,
            .ds-rfi-stat:hover, .ds-defect-stat:hover, .ds-action-stat:hover,
            .ds-ai-stat:hover, .ds-knowledge-stat:hover, .ds-audit-stat:hover {
                transform: translateY(-3px) !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.90),
                    0 16px 36px rgba(15,28,42,0.10) !important;
            }

            /* Stat text colors */
            .ds-proc-stat span, .ds-equip-stat span, .ds-tender-stat span,
            .ds-rfi-stat span, .ds-defect-stat span, .ds-action-stat span,
            .ds-ai-stat span, .ds-knowledge-stat span, .ds-audit-stat span {
                color: #8499ae !important;
            }

            .ds-proc-stat em, .ds-equip-stat em, .ds-tender-stat em,
            .ds-rfi-stat em, .ds-defect-stat em, .ds-action-stat em,
            .ds-ai-stat em, .ds-knowledge-stat em, .ds-audit-stat em {
                color: #4a6378 !important;
            }

            .ds-compare-stat-value {
                font-family: "Syne", sans-serif !important;
                font-size: 1.85rem !important; font-weight: 800 !important;
                letter-spacing: -0.035em !important; color: #0f1c2a !important;
            }

            .ds-proc-stat strong, .ds-equip-stat strong, .ds-tender-stat strong,
            .ds-tag-stat strong, .ds-rfi-stat strong, .ds-defect-stat strong,
            .ds-action-stat strong, .ds-ai-stat strong, .ds-knowledge-stat strong,
            .ds-audit-stat strong {
                font-family: "Syne", sans-serif !important;
                font-size: 1.6rem !important; font-weight: 800 !important;
                letter-spacing: -0.025em !important; color: #0f1c2a !important;
            }

            .ds-proc-stat::before, .ds-equip-stat::before, .ds-tender-stat::before,
            .ds-rfi-stat::before, .ds-defect-stat::before, .ds-action-stat::before,
            .ds-ai-stat::before, .ds-knowledge-stat::before, .ds-audit-stat::before {
                width: 5px !important; border-radius: 0 3px 3px 0 !important;
                animation: prem-bar-grow 600ms cubic-bezier(0.16,1,0.3,1) 120ms both !important;
            }

            /* Compare stat label and muted text */
            .ds-compare-stat-label { color: #8499ae !important; }
            .ds-ai-review-stat strong { color: #0f1c2a !important; }
            .ds-ai-review-stat span   { color: #8499ae !important; }

            /* ──────────────────────────────────────────────────────────────────
               HEALTH RING — white inner circle
            ────────────────────────────────────────────────────────────────── */
            .ds-health-ring {
                box-shadow: inset 0 0 0 9px #ffffff,
                    0 0 0 1px rgba(5,150,105,0.20), 0 14px 32px rgba(15,28,42,0.10) !important;
                animation: prem-orb-float 6s ease-in-out infinite !important;
            }

            .ds-health-ring-inner { background: #ffffff !important; color: #0f1c2a !important; }
            .ds-health-item { border-bottom-color: #dae1ea !important; }
            .ds-health-item strong { color: #0f1c2a !important; }
            .ds-health-item span { color: #4a6378 !important; }

            /* ──────────────────────────────────────────────────────────────────
               STEPPER — light glass
            ────────────────────────────────────────────────────────────────── */
            .ds-step {
                background: rgba(255,255,255,0.88) !important;
                border: 1px solid #dae1ea !important;
                border-radius: 10px !important;
                transition: box-shadow 200ms !important;
            }

            .ds-step.active {
                border-color: rgba(37,99,235,0.40) !important;
                background: linear-gradient(180deg, rgba(37,99,235,0.06), #ffffff) !important;
                box-shadow: inset 0 -3px 0 #2563eb, 0 10px 24px rgba(15,28,42,0.08) !important;
            }

            .ds-step.done {
                border-color: rgba(5,150,105,0.30) !important;
                background: rgba(5,150,105,0.05) !important;
            }

            .ds-step-label { color: #0f1c2a !important; }
            .ds-step-index { background: #e8edf2 !important; color: #0f1c2a !important; }
            .ds-step.active .ds-step-index { background: #2563eb !important; color: #fff !important; }
            .ds-step.done .ds-step-index { background: #059669 !important; color: #fff !important; }

            /* ──────────────────────────────────────────────────────────────────
               PAGE ICON — white card with blue SVG
            ────────────────────────────────────────────────────────────────── */
            .ds-page-icon {
                background: linear-gradient(145deg, #ffffff 0%, #f0f4f9 100%) !important;
                border: 1px solid #dae1ea !important;
                border-top: 1px solid #c8d6e2 !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.90),
                    0 8px 24px rgba(15,28,42,0.09) !important;
                animation: prem-rise 400ms cubic-bezier(0.16,1,0.3,1) 60ms both !important;
            }

            .ds-page-icon svg {
                stroke: #2563eb !important;
                filter: drop-shadow(0 0 5px rgba(37,99,235,0.25)) !important;
                transition: filter 300ms ease !important;
            }

            .ds-page-icon:hover svg {
                filter: drop-shadow(0 0 10px rgba(37,99,235,0.50)) !important;
            }

            /* Stagger page-head children entrance */
            .ds-page-head { animation: prem-rise 350ms cubic-bezier(0.16,1,0.3,1) both !important; }
            .ds-page-kicker { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 40ms both !important; }
            .ds-page-head h1 { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 80ms both !important; }
            .ds-page-copy  { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 130ms both !important; }
            .ds-page-meta  { animation: prem-rise 380ms cubic-bezier(0.16,1,0.3,1) 180ms both !important; }

            /* ──────────────────────────────────────────────────────────────────
               PAGE KICKER — gradient text (blue→amber)
            ────────────────────────────────────────────────────────────────── */
            .ds-page-kicker {
                background: linear-gradient(90deg, #2563eb 0%, #d97706 100%) !important;
                -webkit-background-clip: text !important;
                -webkit-text-fill-color: transparent !important;
                background-clip: text !important;
                font-family: "DM Sans", sans-serif !important;
                font-weight: 700 !important; letter-spacing: .09em !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               PAGE META CARD — white
            ────────────────────────────────────────────────────────────────── */
            .ds-page-meta {
                border-radius: 12px !important;
                background: rgba(255,255,255,0.94) !important;
                border: 1px solid #dae1ea !important;
                box-shadow: 0 8px 20px rgba(15,28,42,0.06) !important;
            }

            .ds-page-meta p, .ds-page-meta div { color: #0f1c2a !important; }

            /* ──────────────────────────────────────────────────────────────────
               DIVIDERS
            ────────────────────────────────────────────────────────────────── */
            hr { border-color: rgba(200,214,224,0.65) !important; }

            /* ──────────────────────────────────────────────────────────────────
               EMPTY STATES
            ────────────────────────────────────────────────────────────────── */
            .ds-register-empty, .ds-empty-command {
                background: rgba(255,255,255,0.80) !important;
                border-color: rgba(37,99,235,0.25) !important;
                color: #4a6378 !important; border-radius: 10px !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               REGISTER GROUPED VIEW — Blueprint Day light theme
            ────────────────────────────────────────────────────────────────── */
            .ds-reg-series {
                border: 1px solid #dae1ea !important;
                background: rgba(255,255,255,0.92) !important;
                box-shadow: 0 4px 14px rgba(15,28,42,0.06) !important;
            }

            .ds-reg-series-header {
                background: linear-gradient(90deg, rgba(217,119,6,0.06) 0%, rgba(37,99,235,0.03) 60%, transparent 100%) !important;
                border-bottom: 1px solid #dae1ea !important;
            }

            .ds-reg-series-name { color: #d97706 !important; }

            .ds-reg-series-count {
                color: #8499ae !important;
                background: rgba(37,99,235,0.08) !important;
            }

            .ds-reg-subseries-header {
                background: rgba(37,99,235,0.03) !important;
                border-bottom: 1px solid rgba(218,225,234,0.80) !important;
            }
            .ds-reg-subseries-header .ds-reg-series-name { color: #2563eb !important; }

            .ds-reg-slot { border-top-color: rgba(218,225,234,0.80) !important; }
            .ds-reg-slot:hover { background: rgba(37,99,235,0.04) !important; }

            .ds-reg-slot--selected {
                background: rgba(217,119,6,0.05) !important;
                border-left: 3px solid #d97706 !important;
            }

            .ds-reg-slot-placeholder { color: #2563eb !important; }
            .ds-reg-slot-family { color: #0f1c2a !important; }
            .ds-reg-slot-filename { color: #8499ae !important; }

            .ds-reg-rev {
                background: rgba(217,119,6,0.10) !important;
                color: #b45309 !important;
                border: 1px solid rgba(217,119,6,0.25) !important;
            }

            .ds-reg-status--draft           { background: rgba(217,119,6,0.10) !important; color: #b45309 !important; border: 1px solid rgba(217,119,6,0.25) !important; }
            .ds-reg-status--for-review      { background: rgba(37,99,235,0.10) !important; color: #1d4ed8 !important; border: 1px solid rgba(37,99,235,0.25) !important; }
            .ds-reg-status--issued          { background: rgba(37,99,235,0.15) !important; color: #2563eb !important; border: 1px solid rgba(37,99,235,0.30) !important; }
            .ds-reg-status--for-construction{ background: rgba(5,150,105,0.12) !important; color: #047857 !important; border: 1px solid rgba(5,150,105,0.25) !important; }
            .ds-reg-status--superseded      { background: rgba(132,153,174,0.12) !important; color: #8499ae !important; border: 1px solid rgba(132,153,174,0.25) !important; }
            .ds-reg-status--void            { background: rgba(220,38,38,0.10) !important; color: #b91c1c !important; border: 1px solid rgba(220,38,38,0.22) !important; }

            .ds-reg-tag {
                color: #4a6378 !important;
                background: rgba(37,99,235,0.06) !important;
                border: 1px solid rgba(37,99,235,0.15) !important;
            }

            .ds-reg-priority-dot--critical { background: #dc2626 !important; box-shadow: 0 0 5px rgba(220,38,38,0.60) !important; }
            .ds-reg-priority-dot--high     { background: #d97706 !important; box-shadow: 0 0 4px rgba(217,119,6,0.50) !important; }
            .ds-reg-priority-dot--medium   { background: #2563eb !important; }
            .ds-reg-priority-dot--low      { background: #8499ae !important; }

            .ds-reg-series--unfiled { opacity: 0.70 !important; }
            .ds-reg-series--unfiled .ds-reg-series-name { color: #8499ae !important; }

            /* ──────────────────────────────────────────────────────────────────
               DOC INSPECTOR
            ────────────────────────────────────────────────────────────────── */
            .ds-doc-meta {
                background: rgba(255,255,255,0.78) !important;
                border: 1px solid #dae1ea !important; border-radius: 8px !important;
            }

            .ds-doc-meta-label { color: #8499ae !important; }
            .ds-doc-meta-value { color: #0f1c2a !important; }

            /* ──────────────────────────────────────────────────────────────────
               DOCUMENT PREVIEW — light blueprint grid
            ────────────────────────────────────────────────────────────────── */
            .ds-doc-preview {
                background:
                    linear-gradient(rgba(37,99,235,0.07) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(37,99,235,0.07) 1px, transparent 1px),
                    linear-gradient(rgba(37,99,235,0.035) 1px, transparent 1px),
                    linear-gradient(90deg, rgba(37,99,235,0.035) 1px, transparent 1px),
                    linear-gradient(135deg, transparent 0 42%, rgba(37,99,235,0.08) 42% 43%, transparent 43%),
                    #f4f8fb !important;
                background-size: 40px 40px, 40px 40px, 8px 8px, 8px 8px, 100% 100%, 100% 100% !important;
                border-color: #c8d6e2 !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               DIFF LINES — light surface
            ────────────────────────────────────────────────────────────────── */
            .ds-diff-lines {
                background: #f9fbfc !important; border: 1px solid #dae1ea !important;
                border-radius: 8px !important; font-size: .80rem !important; line-height: 1.6 !important;
            }

            .ds-diff-line { border-bottom-color: rgba(218,225,234,0.72) !important; }
            .ds-diff-line.add { background: rgba(5,150,105,0.09) !important; color: #065f46 !important; }
            .ds-diff-line.del { background: rgba(220,38,38,0.09) !important; color: #991b1b !important; }
            .ds-diff-line.neutral { color: #4a6378 !important; }

            /* ──────────────────────────────────────────────────────────────────
               AI COMPARE TABLE — light grid
            ────────────────────────────────────────────────────────────────── */
            .ds-ai-compare-table-wrap {
                background: #ffffff !important;
                border: 1px solid #dae1ea !important;
                border-radius: 10px !important;
                box-shadow: 0 8px 20px rgba(15,28,42,0.06) !important;
            }

            .ds-ai-compare-table th {
                background: #f2f6f9 !important; color: #4a6378 !important;
                font-family: "DM Sans", sans-serif !important; font-weight: 700 !important;
                border-bottom: 1px solid #dae1ea !important;
            }

            .ds-ai-compare-table td { color: #0f1c2a !important; border-bottom: 1px solid rgba(218,225,234,0.72) !important; }
            .ds-ai-compare-table tr.match td { background: rgba(5,150,105,0.07) !important; }
            .ds-ai-compare-table tr.changed td { background: rgba(220,38,38,0.07) !important; }
            .ds-ai-compare-table tr.needs-review td, .ds-ai-compare-table tr.missing td { background: rgba(215,119,6,0.09) !important; }

            /* ──────────────────────────────────────────────────────────────────
               AI NOTE CARDS — white glass
            ────────────────────────────────────────────────────────────────── */
            .ds-ai-note-card {
                background: rgba(255,255,255,0.88) !important;
                border: 1px solid #dae1ea !important; border-radius: 10px !important;
                box-shadow: 0 6px 16px rgba(15,28,42,0.06) !important;
                transition: transform 200ms, box-shadow 200ms !important;
            }
            .ds-ai-note-card:hover { transform: translateY(-3px) !important; box-shadow: 0 12px 28px rgba(15,28,42,0.09) !important; }
            .ds-ai-note-card h4 { color: #0f1c2a !important; }
            .ds-ai-note-card div { color: #4a6378 !important; }

            /* ──────────────────────────────────────────────────────────────────
               AI STATUS PILLS — light tint
            ────────────────────────────────────────────────────────────────── */
            .ds-ai-status-pill.match { background: #dcf3e5 !important; color: #065f46 !important; }
            .ds-ai-status-pill.changed { background: #fbe1dc !important; color: #991b1b !important; }
            .ds-ai-status-pill.needs-review, .ds-ai-status-pill.missing { background: #fff1d2 !important; color: #92400e !important; }

            /* ──────────────────────────────────────────────────────────────────
               AI SHIMMER — blue→amber→blue
            ────────────────────────────────────────────────────────────────── */
            .ds-ai-shimmer {
                background: linear-gradient(90deg,
                    rgba(37,99,235,0.15) 0%,
                    rgba(215,119,6,0.35) 45%,
                    rgba(37,99,235,0.15) 78%) !important;
                background-size: 360px 100% !important;
                animation: prem-shimmer 1.6s linear infinite !important;
                height: 6px !important; border-radius: 999px !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               SECTION TITLE — blue→amber gradient left bar
            ────────────────────────────────────────────────────────────────── */
            .ds-section-title h3 { position: relative !important; padding-left: .78rem !important; color: #0f1c2a !important; }
            .ds-section-title h3::before {
                content: "" !important; position: absolute !important;
                left: 0 !important; top: 10% !important; bottom: 10% !important;
                width: 3px !important; border-radius: 999px !important;
                background: linear-gradient(180deg, #2563eb, #d97706) !important;
                animation: prem-bar-grow 500ms cubic-bezier(0.16,1,0.3,1) both !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               AI REVIEW STATS — white surface
            ────────────────────────────────────────────────────────────────── */
            .ds-ai-review-stat { background: rgba(255,255,255,0.85) !important; }
            .ds-ai-review-stat strong { color: #0f1c2a !important; }
            .ds-ai-review-stat span { color: #8499ae !important; }

            /* ──────────────────────────────────────────────────────────────────
               WIDGET LABELS + CAPTIONS
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stWidgetLabel"] p {
                font-size: .82rem !important; font-weight: 600 !important;
                letter-spacing: .02em !important; color: #4a6378 !important;
            }

            [data-testid="stCaptionContainer"] p {
                font-size: .81rem !important; line-height: 1.50 !important; color: #4a6378 !important;
            }

            [data-testid="stMarkdownContainer"] p,
            [data-testid="stMarkdownContainer"] li { color: #0f1c2a !important; }
            [data-testid="stMarkdownContainer"] a { color: #2563eb !important; }
            [data-testid="stMarkdownContainer"] a:hover { color: #d97706 !important; }

            /* ──────────────────────────────────────────────────────────────────
               VERTICAL BLOCK WRAPPERS — crisp white card
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stVerticalBlockBorderWrapper"] {
                background: rgba(255,255,255,0.92) !important;
                border: 1px solid #dae1ea !important;
                border-top: 1px solid #c8d6e2 !important;
                border-radius: 12px !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.90),
                    0 12px 30px rgba(15,28,42,0.07) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               CHECKBOXES / RADIO — blue accent in light mode
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stCheckbox"] label p,
            [data-testid="stRadio"] label p {
                color: #0f1c2a !important;
            }

            [data-baseweb="checkbox"] [role="checkbox"],
            [data-baseweb="radio"] [role="radio"] {
                border-color: #c8d6e2 !important;
            }

            [data-baseweb="checkbox"] [role="checkbox"][aria-checked="true"],
            [data-baseweb="radio"] [role="radio"][aria-checked="true"] {
                background: #2563eb !important;
                border-color: #2563eb !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               SELECT BOX DROPDOWN — white with ink text
            ────────────────────────────────────────────────────────────────── */
            [data-baseweb="popover"] ul {
                background: #ffffff !important;
                border: 1px solid #dae1ea !important;
                box-shadow: 0 16px 40px rgba(15,28,42,0.14) !important;
            }

            [data-baseweb="popover"] ul li {
                color: #0f1c2a !important;
            }

            [data-baseweb="popover"] ul li[aria-selected="true"] {
                background: rgba(37,99,235,0.07) !important;
                color: #0f1c2a !important;
            }

            [data-baseweb="popover"] ul li:hover {
                background: rgba(37,99,235,0.05) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               NUMBER INPUT — light
            ────────────────────────────────────────────────────────────────── */
            [data-testid="stNumberInput"] input,
            [data-testid="stTextInput"] input,
            [data-testid="stDateInput"] input {
                color: #0f1c2a !important;
                background: #ffffff !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               TENDER RISK CARD — warm white tint
            ────────────────────────────────────────────────────────────────── */
            .ds-tender-risk {
                background: linear-gradient(170deg, #ffffff, #fdf8f3) !important;
                border: 1px solid #e8dfd0 !important;
                box-shadow: 0 12px 28px rgba(15,28,42,0.07) !important;
            }

            .ds-tender-risk span  { color: #8499ae !important; }
            .ds-tender-risk strong { color: #0f1c2a !important; }
            .ds-tender-risk em    { color: #4a6378 !important; }

            .ds-tender-risk.high {
                background: linear-gradient(170deg, #fff8f7, #fff4f2) !important;
                border-color: rgba(220,38,38,0.25) !important;
            }

            /* ──────────────────────────────────────────────────────────────────
               SECTION DIVIDERS + SECTION TITLES
            ────────────────────────────────────────────────────────────────── */
            .ds-section-title h3 { color: #0f1c2a !important; }
            .ds-compare-stat-label, .ds-tag-stat span { color: #8499ae !important; }
            </style>
            """,
            unsafe_allow_html=True,
        )

    # Final overlay-level contrast patch. This must run after both Blueprint
    # Command and Blueprint Day blocks, because Streamlit/BaseWeb sometimes
    # reintroduce light button/dialog/card surfaces after the base theme.
    if mode == "dark":
        st.markdown(
            """
            <style>
            .ds-defect-stat,
            .ds-rfi-stat,
            .ds-action-stat,
            .ds-equip-stat,
            .ds-tender-stat,
            .ds-proc-stat,
            .ds-ai-stat,
            .ds-knowledge-stat,
            .ds-audit-stat,
            .ds-equip-tag-card {
                background: linear-gradient(170deg, #111a27 0%, #0d1520 100%) !important;
                border-color: rgba(44,100,180,0.28) !important;
                box-shadow:
                    inset 0 1px 0 rgba(255,255,255,0.06),
                    0 16px 34px rgba(0,0,0,0.34) !important;
            }

            .ds-defect-stat span,
            .ds-rfi-stat span,
            .ds-action-stat span,
            .ds-equip-stat span,
            .ds-tender-stat span,
            .ds-proc-stat span,
            .ds-ai-stat span,
            .ds-knowledge-stat span,
            .ds-audit-stat span,
            .ds-equip-fact-table th,
            .ds-equip-doc-rev,
            .ds-equip-doc-icon {
                color: #9fb3cc !important;
            }

            .ds-defect-stat strong,
            .ds-rfi-stat strong,
            .ds-action-stat strong,
            .ds-equip-stat strong,
            .ds-tender-stat strong,
            .ds-proc-stat strong,
            .ds-ai-stat strong,
            .ds-knowledge-stat strong,
            .ds-audit-stat strong,
            .ds-equip-tag-name,
            .ds-equip-doc-name,
            .ds-equip-fact-value {
                color: #f2f6fb !important;
            }

            .ds-defect-stat em,
            .ds-rfi-stat em,
            .ds-action-stat em,
            .ds-equip-stat em,
            .ds-tender-stat em,
            .ds-proc-stat em,
            .ds-ai-stat em,
            .ds-knowledge-stat em,
            .ds-audit-stat em,
            .ds-equip-fact-attr,
            .ds-equip-fact-evidence {
                color: #b8c7da !important;
            }

            .ds-equip-tag-header,
            .ds-equip-doc-row {
                background: rgba(44,100,180,0.06) !important;
                border-color: rgba(44,100,180,0.18) !important;
            }

            .stButton > button,
            .stDownloadButton > button,
            .stFormSubmitButton > button {
                background: #121c2a !important;
                color: #f2f6fb !important;
                border-color: rgba(44,100,180,0.36) !important;
            }

            .stButton > button:hover,
            .stDownloadButton > button:hover,
            .stFormSubmitButton > button:hover {
                background: #17263a !important;
                color: #ffffff !important;
                border-color: rgba(245,158,11,0.55) !important;
            }

            div[role="dialog"],
            div[data-testid="stDialog"] {
                background: #0e1724 !important;
                color: #f2f6fb !important;
                border: 1px solid rgba(44,100,180,0.30) !important;
                box-shadow: 0 28px 80px rgba(0,0,0,0.62) !important;
            }

            div[role="dialog"] h1,
            div[role="dialog"] h2,
            div[role="dialog"] h3,
            div[role="dialog"] p,
            div[role="dialog"] label,
            div[role="dialog"] span,
            div[role="dialog"] [data-testid="stMarkdownContainer"],
            div[role="dialog"] [data-testid="stCaptionContainer"] {
                color: #f2f6fb !important;
            }

            div[role="dialog"] [data-testid="stAlert"] {
                background: #16263a !important;
                color: #ffffff !important;
                border-color: rgba(59,130,246,0.45) !important;
            }

            div[role="dialog"] [data-baseweb="tab-list"] {
                border-bottom-color: rgba(159,179,204,0.30) !important;
            }

            div[role="dialog"] [data-baseweb="tab"],
            div[role="dialog"] [data-baseweb="tab"] button {
                color: #b8c7da !important;
            }

            div[role="dialog"] [data-baseweb="tab"][aria-selected="true"],
            div[role="dialog"] [data-baseweb="tab"][aria-selected="true"] button {
                color: #f59e0b !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            """
            <style>
            .ds-defect-stat span,
            .ds-rfi-stat span,
            .ds-action-stat span,
            .ds-equip-stat span,
            .ds-tender-stat span,
            .ds-proc-stat span,
            .ds-ai-stat span,
            .ds-knowledge-stat span,
            .ds-audit-stat span {
                color: #53677f !important;
            }

            .ds-defect-stat strong,
            .ds-rfi-stat strong,
            .ds-action-stat strong,
            .ds-equip-stat strong,
            .ds-tender-stat strong,
            .ds-proc-stat strong,
            .ds-ai-stat strong,
            .ds-knowledge-stat strong,
            .ds-audit-stat strong {
                color: #0f1c2a !important;
            }

            .ds-defect-stat em,
            .ds-rfi-stat em,
            .ds-action-stat em,
            .ds-equip-stat em,
            .ds-tender-stat em,
            .ds-proc-stat em,
            .ds-ai-stat em,
            .ds-knowledge-stat em,
            .ds-audit-stat em {
                color: #33475f !important;
            }

            div[role="dialog"] h1,
            div[role="dialog"] h2,
            div[role="dialog"] h3,
            div[role="dialog"] p,
            div[role="dialog"] label,
            div[role="dialog"] span,
            div[role="dialog"] [data-testid="stMarkdownContainer"],
            div[role="dialog"] [data-testid="stCaptionContainer"] {
                color: #0f1c2a !important;
            }
            </style>
            """,
            unsafe_allow_html=True,
        )


def status_badge(label: str, kind: str = "info") -> None:
    bg, fg = _BADGE_COLORS.get(kind, _BADGE_COLORS["info"])
    st.markdown(
        f"<span class='ds-badge' style='background:{bg};color:{fg}'>{label}</span>",
        unsafe_allow_html=True,
    )


def confirm_dialog(action_label: str, warn: str, key_prefix: str) -> bool:
    """Two-step confirm, per UI/UX §4.2."""
    col1, col2 = st.columns([2, 3])
    intent_key = f"{key_prefix}_intent"
    confirm_key = f"{key_prefix}_confirm"
    if st.session_state.get(intent_key):
        col1.warning(warn)
        return col2.button(f"✅ Confirm {action_label}", key=confirm_key, type="primary")
    if col1.button(action_label, key=f"{key_prefix}_intent_btn"):
        st.session_state[intent_key] = True
        st.rerun()
    return False


def navigate_with_prefill(
    target_page: str,
    prefill_key: str,
    prefill: dict,
) -> None:
    """Navigate to a page and pre-populate a form through session state.

    Uses ``_pending_nav`` rather than writing directly to the ``nav`` widget
    key. Writing widget-bound keys after the widget has been instantiated
    raises StreamlitAPIException in Streamlit ≥ 1.30. ``app.py`` reads
    ``_pending_nav`` at the top of each run, before ``render_sidebar``
    instantiates the radio, and applies it there safely.
    """
    st.session_state[prefill_key] = prefill
    st.session_state["_pending_nav"] = target_page
    st.rerun()


def _page_filter_key(page: str) -> str:
    project_id = st.session_state.get("sel_project_id")
    if project_id:
        return f"_filters_{project_id}_{page}"
    return f"_filters_{page}"


def get_page_filters(page: str) -> dict:
    """Retrieve persisted filter state for a page."""
    return st.session_state.get(_page_filter_key(page), {})


def set_page_filters(page: str, filters: dict) -> None:
    """Persist filter state for a page so it survives navigation."""
    st.session_state[_page_filter_key(page)] = filters


def render_sidebar(page_names: list[str] | None = None) -> str | None:
    """Persistent sidebar: wordmark + project selector + footer.

    Writes `st.session_state['sel_project_id']`. Never authoritative; the DB is.
    """
    choice: str | None = None
    with st.sidebar:
        inject_compact_css()
        st.markdown(
            """
            <div class="ds-brand-shell">
                <div class="ds-brand-row">
                    <span class="ds-brand-mark">
                        <svg width="46" height="46" viewBox="0 0 44 44" fill="none" xmlns="http://www.w3.org/2000/svg">
                          <defs>
                            <linearGradient id="dss-bg" x1="0" y1="0" x2="44" y2="44" gradientUnits="userSpaceOnUse">
                              <stop offset="0%" stop-color="#1d5078"/>
                              <stop offset="100%" stop-color="#0c2238"/>
                            </linearGradient>
                            <linearGradient id="dss-cal" x1="22" y1="24" x2="38" y2="38" gradientUnits="userSpaceOnUse">
                              <stop offset="0%" stop-color="#e8a828"/>
                              <stop offset="100%" stop-color="#c07a0c"/>
                            </linearGradient>
                          </defs>
                          <rect width="44" height="44" rx="11" fill="url(#dss-bg)"/>
                          <rect x="2" y="1" width="40" height="1" rx="0.5" fill="rgba(255,255,255,0.10)"/>
                          <rect x="14" y="8" width="13" height="17" rx="2.5" fill="rgba(255,255,255,0.20)" stroke="rgba(255,255,255,0.09)" stroke-width="0.75"/>
                          <rect x="16" y="13" width="7" height="1.2" rx="0.6" fill="rgba(255,255,255,0.16)"/>
                          <rect x="16" y="16" width="5.5" height="1.2" rx="0.6" fill="rgba(255,255,255,0.11)"/>
                          <rect x="7" y="5" width="14" height="18" rx="2.5" fill="rgba(255,255,255,0.96)"/>
                          <path d="M17.5 5 L21 5 L21 9 L17.5 9 Z" fill="rgba(44,100,150,0.13)"/>
                          <path d="M17.5 5 L21 9" stroke="rgba(180,200,220,0.60)" stroke-width="0.55"/>
                          <rect x="9.5" y="12" width="8.5" height="1.4" rx="0.7" fill="rgba(10,32,56,0.24)"/>
                          <rect x="9.5" y="15" width="6.5" height="1.4" rx="0.7" fill="rgba(10,32,56,0.17)"/>
                          <rect x="9.5" y="18" width="10" height="1.4" rx="0.7" fill="rgba(10,32,56,0.17)"/>
                          <rect x="22" y="24" width="16" height="14" rx="4" fill="url(#dss-cal)"/>
                          <line x1="22" y1="29" x2="38" y2="29" stroke="rgba(255,255,255,0.20)" stroke-width="0.75"/>
                          <rect x="24.5" y="30" width="2.8" height="2.8" rx="0.7" fill="rgba(255,255,255,0.88)"/>
                          <rect x="28.6" y="30" width="2.8" height="2.8" rx="0.7" fill="rgba(255,255,255,0.88)"/>
                          <rect x="32.7" y="30" width="2.8" height="2.8" rx="0.7" fill="rgba(255,255,255,0.45)"/>
                          <rect x="24.5" y="33.8" width="2.8" height="2.8" rx="0.7" fill="rgba(255,255,255,0.45)"/>
                          <rect x="28.6" y="33.8" width="2.8" height="2.8" rx="0.7" fill="rgba(255,255,255,0.75)"/>
                          <path d="M22 17.5 C24 17 25.5 13.5 27 12.5" stroke="rgba(232,170,42,0.85)" stroke-width="1.5" stroke-linecap="round" fill="none"/>
                          <path d="M25.5 11.2 L27.3 12.6 L26 14.4" stroke="rgba(232,170,42,0.85)" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
                        </svg>
                    </span>
                    <div>
                        <div class="ds-brand-title">DocSync<span class="ds-wordmark-light"> Scheduler</span></div>
                        <div class="ds-brand-subtitle">Construction command center</div>
                    </div>
                </div>
            </div>
            <span class="ds-sidebar-chip">● Local MVP · draft-safe AI</span>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        projects = _get_sidebar_projects()
        st.caption("Project")
        if not projects:
            st.info("No projects yet. Create one on Home.")
            st.session_state["sel_project_id"] = None
        else:
            labels = {p.project_id: p.name for p in projects}
            current = st.session_state.get("sel_project_id")
            if current not in labels:
                current = projects[0].project_id
            previous = st.session_state.get("sel_project_id")
            chosen = st.selectbox(
                "Select project",
                options=list(labels.keys()),
                index=list(labels.keys()).index(current),
                format_func=lambda k: labels[k],
                label_visibility="collapsed",
                key="sidebar_project_select",
            )
            st.session_state["sel_project_id"] = chosen
            if previous != chosen:
                st.session_state.pop("bubble_history", None)

        st.divider()
        if page_names:
            st.caption("Navigation")
            choice = st.radio(
                "Navigation",
                page_names,
                key="nav",
                label_visibility="collapsed",
            )
            st.markdown(
                "<span class='ds-motion-note'>Hover states · AI shimmer · success toasts</span>",
                unsafe_allow_html=True,
            )
            st.divider()
        st.caption("Environment")
        st.write(f"`{config.settings.app_env}`")
        st.caption("Actor")
        st.write(f"`{config.settings.default_actor}`")

        st.divider()
        _mode = st.session_state.get("ds_theme_mode", "dark")
        _icon = "☀️" if _mode == "dark" else "🌙"
        _label = "Light Mode" if _mode == "dark" else "Dark Mode"
        if st.button(
            f"{_icon}  {_label}",
            key="ds_theme_toggle",
            use_container_width=True,
        ):
            st.session_state["ds_theme_mode"] = "light" if _mode == "dark" else "dark"
            st.rerun()

        render_density_toggle()
        _render_whats_new_bell()

        from src.ui._chat_bubble import render_chat_bubble

        render_chat_bubble(st.session_state.get("sel_project_id"))
    return choice


def _render_whats_new_bell() -> None:
    """Render the Wave 2 what's-new bell in the sidebar."""
    project_id = st.session_state.get("sel_project_id")
    if not project_id:
        return
    from datetime import UTC, datetime, timedelta

    from src import config
    from src.services import whatsnew_service

    actor = config.settings.default_actor
    last_seen = whatsnew_service.last_seen(project_id, actor=actor)
    if last_seen is None:
        last_seen = (datetime.now(UTC) - timedelta(days=7)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    news = whatsnew_service.get_whats_new(project_id, last_seen)
    total = sum(len(items) for items in news.values())
    label = f"What's new ({total})" if total else "What's new"
    with st.expander(label, expanded=False):
        if not news:
            st.caption("Nothing new since your last visit.")
        else:
            for bucket, items in news.items():
                st.caption(f"{bucket} ({len(items)})")
                for item in items[:3]:
                    summary = (
                        item.get("subject")
                        or item.get("title")
                        or item.get("equipment_tag")
                        or item.get("event_type")
                        or "-"
                    )
                    st.write(f"- {summary}")
        if st.button("Mark as seen", key="_bell_mark_seen"):
            whatsnew_service.mark_seen(project_id, actor=actor)
            st.rerun()


# ---------------------------------------------------------------------------
# Wave 2 QoL helpers
# ---------------------------------------------------------------------------


def empty_state(
    icon: str,
    heading: str,
    body: str,
    action_label: str | None = None,
    action_fn=None,
) -> None:
    """Render a compact empty-state block with an optional action button."""
    st.markdown(
        f"""
        <div style="text-align:center;padding:2.5rem 1rem;color:#6c757d">
          <div style="font-size:2.5rem;margin-bottom:0.5rem">{icon}</div>
          <div style="font-size:1.1rem;font-weight:600;color:#343a40;margin-bottom:0.4rem">{heading}</div>
          <div style="font-size:0.9rem">{body}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if action_label and st.button(
        action_label,
        key=f"_empty_action_{heading[:20].replace(' ', '_')}",
    ):
        if action_fn:
            action_fn()


def push_nav_origin(
    label: str,
    page: str,
    prefill_key: str | None,
    prefill_data: dict | None,
) -> None:
    """Push a page onto a short back-navigation stack before navigating away."""
    stack: list[dict] = st.session_state.get("_nav_stack", [])
    stack.append(
        {
            "label": label,
            "page": page,
            "prefill_key": prefill_key,
            "prefill_data": prefill_data or {},
        }
    )
    st.session_state["_nav_stack"] = stack[-3:]


def render_back_breadcrumb() -> None:
    """Render a back button when a page was opened from another workflow."""
    stack: list[dict] = st.session_state.get("_nav_stack", [])
    if not stack:
        return
    last = stack[-1]
    label = last.get("label", "Previous page")
    if st.button(f"<- Back to {label}", key="_back_breadcrumb_btn"):
        stack.pop()
        st.session_state["_nav_stack"] = stack
        if last.get("prefill_key") and last.get("prefill_data"):
            navigate_with_prefill(
                last["page"],
                last["prefill_key"],
                last["prefill_data"],
            )
        else:
            st.session_state["_pending_nav"] = last["page"]
            st.rerun()


def push_undo(label: str, undo_fn) -> None:
    """Store one short-lived undo callback for destructive status changes."""
    import time

    st.session_state["_undo_buffer"] = {
        "label": label,
        "fn": undo_fn,
        "expires_at": time.time() + 60,
    }


def render_undo_toast() -> None:
    """Render an undo banner for the current undo buffer, if it is still valid."""
    import time

    buf = st.session_state.get("_undo_buffer")
    if not buf:
        return
    if time.time() > buf["expires_at"]:
        st.session_state.pop("_undo_buffer", None)
        return
    col_msg, col_action = st.columns([5, 1])
    col_msg.info(f"Last action: **{buf['label']}**")
    if col_action.button("Undo", key="_undo_btn"):
        try:
            buf["fn"]()
        except Exception:  # noqa: BLE001
            pass
        st.session_state.pop("_undo_buffer", None)
        st.rerun()


def render_saved_views_toolbar(
    page_key: str,
    project_id: str,
    current_filters: dict,
    on_load,
) -> None:
    """Render save/load controls for persisted filter views."""
    from src import config
    from src.services import saved_views_service

    views = saved_views_service.list_views(project_id, page_key)
    col_load, col_save = st.columns([2, 2])
    if views:
        options = {view.label: view for view in views}
        choice = col_load.selectbox(
            "Load saved view",
            ["-"] + list(options.keys()),
            key=f"_sv_load_{page_key}",
            label_visibility="collapsed",
        )
        if choice != "-":
            on_load(options[choice].filters)
    with col_save.expander("Save current filters"):
        label = st.text_input(
            "View name",
            key=f"_sv_label_{page_key}",
            placeholder="e.g. High priority open",
        )
        if st.button("Save", key=f"_sv_save_{page_key}") and label.strip():
            try:
                saved_views_service.save_view(
                    project_id,
                    page_key,
                    label.strip(),
                    current_filters,
                    actor=config.settings.default_actor,
                )
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success("View saved.")
                st.rerun()


def inject_compact_css() -> None:
    """Inject compact-density CSS when compact mode is enabled."""
    if not st.session_state.get("_compact_mode"):
        return
    st.markdown(
        """
        <style>
        .block-container { padding-top: 0.5rem !important; padding-bottom: 0.5rem !important; }
        [data-testid="stVerticalBlock"] > div { gap: 0.35rem !important; }
        [data-testid="stMetricValue"] { font-size: 1.3rem !important; }
        [data-testid="stMetricLabel"] { font-size: 0.72rem !important; }
        .stExpander { margin-bottom: 0.3rem !important; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_density_toggle() -> None:
    """Render the compact-mode toggle for sidebar use."""
    st.sidebar.checkbox(
        "Compact view",
        key="_compact_mode",
        help="Reduce padding for tablet and phone use.",
    )


def render_related_items_panel(
    project_id: str,
    entity_type: str,
    entity_id: str,
) -> None:
    """Render the Wave 2 related-items panel for a selected record."""
    with st.expander("Related items", expanded=False):
        from src.services import links_service

        related = links_service.related_items(project_id, entity_type, entity_id)
        any_found = False

        if related.get("rfis"):
            any_found = True
            st.caption("RFIs")
            for row in related["rfis"]:
                cols = st.columns([4, 1])
                cols[0].write(f"{row.get('subject', '')[:80]} - {row.get('status', '')}")
                if cols[1].button("Open", key=f"_rel_rfi_{row['rfi_id']}"):
                    navigate_with_prefill(
                        "RFIs",
                        "rfis_prefill",
                        {"entity_id": row["rfi_id"], "status_filter": "All"},
                    )

        if related.get("defects"):
            any_found = True
            st.caption("Defects")
            for row in related["defects"]:
                cols = st.columns([4, 1])
                cols[0].write(f"{row.get('description', '')[:80]} - {row.get('status', '')}")
                if cols[1].button("Open", key=f"_rel_defect_{row['defect_id']}"):
                    navigate_with_prefill(
                        "Defects",
                        "defects_prefill",
                        {"entity_id": row["defect_id"], "status_filter": "All"},
                    )

        if related.get("actions"):
            any_found = True
            st.caption("Actions")
            for row in related["actions"]:
                cols = st.columns([4, 1])
                cols[0].write(f"{row.get('title', '')[:80]} - {row.get('status', '')}")
                if cols[1].button("Open", key=f"_rel_action_{row['action_id']}"):
                    navigate_with_prefill(
                        "Action Register",
                        "actions_prefill",
                        {"entity_id": row["action_id"]},
                    )

        if related.get("documents"):
            any_found = True
            st.caption("Documents")
            for row in related["documents"]:
                cols = st.columns([4, 1])
                cols[0].write(f"{row.get('filename', '')[:80]} - {row.get('status', '')}")
                if cols[1].button("Open", key=f"_rel_doc_{row['document_id']}"):
                    navigate_with_prefill(
                        "Document Register",
                        "register_prefill",
                        {"document_id": row["document_id"]},
                    )

        if related.get("equipment_tags"):
            any_found = True
            st.caption("Equipment tags")
            for row in related["equipment_tags"]:
                tag = row.get("equipment_tag", "")
                cols = st.columns([4, 1])
                cols[0].write(tag)
                if cols[1].button("Open", key=f"_rel_tag_{tag}"):
                    navigate_with_prefill(
                        "Equipment Document Search",
                        "eqdoc_prefill",
                        {"equipment_tag": tag},
                    )

        if not any_found:
            st.caption("No related items found.")


def render_save_status_badge(is_saved: bool, is_draft: bool = False) -> None:
    """Render a small inline status chip: Saved (green) | Draft only (amber) | Not saved (red)."""
    if is_saved:
        st.markdown(
            "<span style='background:#d4edda;color:#155724;padding:2px 8px;border-radius:4px;font-size:0.78rem;font-weight:600'>✓ Saved</span>",
            unsafe_allow_html=True,
        )
    elif is_draft:
        st.markdown(
            "<span style='background:#fff3cd;color:#856404;padding:2px 8px;border-radius:4px;font-size:0.78rem;font-weight:600'>⚠ Draft only</span>",
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            "<span style='background:#f8d7da;color:#721c24;padding:2px 8px;border-radius:4px;font-size:0.78rem;font-weight:600'>✗ Not saved</span>",
            unsafe_allow_html=True,
        )


def render_last_changed(changed_at: str | None, changed_by: str | None) -> None:
    """Render a muted 'Last changed by X at Y' caption. Safe if either is None."""
    if not changed_at and not changed_by:
        return
    parts = []
    if changed_by:
        parts.append(f"by **{changed_by}**")
    if changed_at:
        # Show date only — strip time portion for readability
        date_part = changed_at[:10] if changed_at else ""
        parts.append(f"on {date_part}")
    st.caption(f"Last changed {' '.join(parts)}")


def render_copy_summary(entity_type: str, row: dict) -> None:
    """Show a collapsible 'Copy summary' block as a selectable text area."""
    def _val(obj, key, default=""):
        if isinstance(obj, dict):
            val = obj.get(key, default)
        else:
            val = getattr(obj, key, default)
        return val if val is not None else default

    with st.expander("📋 Copy summary", expanded=False):
        if entity_type == "rfi":
            text = (
                f"RFI: {_val(row, 'title')}\n"
                f"Status: {_val(row, 'status')}\n"
                f"Raised: {_val(row, 'raised_date')} by {_val(row, 'raised_by')}\n"
                f"Due: {_val(row, 'due_date')}\n"
            )
        elif entity_type == "defect":
            text = (
                f"Defect: {_val(row, 'description')[:120]}\n"
                f"Severity: {_val(row, 'severity')} | Status: {_val(row, 'status')}\n"
                f"Location: {_val(row, 'location')} | Tag: {_val(row, 'equipment_tag')}\n"
                f"Raised: {_val(row, 'raised_date')} | Target close: {_val(row, 'target_close_date')}\n"
            )
        elif entity_type == "action":
            text = (
                f"Action: {_val(row, 'title')}\n"
                f"Priority: {_val(row, 'priority')} | Status: {_val(row, 'status')}\n"
                f"Assignee: {_val(row, 'assignee')} | Due: {_val(row, 'due_date')}\n"
                f"Description: {_val(row, 'description')[:120]}\n"
            )
        else:
            text = str(row)
        st.code(text, language=None)



_SOURCE_LABELS = {
    "manual": ("Manual entry", "#6c757d"),
    "register": ("Register fact", "#0d6efd"),
    "ai_draft": ("AI draft", "#fd7e14"),
    "compare": ("Compare", "#6f42c1"),
    "tag_reconciliation": ("Tag reconciliation", "#198754"),
    "canonical": ("Canonical", "#0dcaf0"),
}


def render_source_label(source: str) -> None:
    """Render a small coloured pill showing data provenance."""
    label, color = _SOURCE_LABELS.get(source, ("Unknown", "#6c757d"))
    st.markdown(
        f"<span style='background:{color}22;color:{color};padding:1px 6px;border-radius:3px;font-size:0.72rem;border:1px solid {color}44'>{label}</span>",
        unsafe_allow_html=True,
    )


def render_record_health_strip(
    open_issue_count: int,
    linked_doc_count: int,
    linked_action_count: int,
    audit_event_count: int,
) -> None:
    """Compact one-line health strip for a record detail panel."""
    cols = st.columns(4)
    cols[0].metric("Open issues", open_issue_count)
    cols[1].metric("Linked docs", linked_doc_count)
    cols[2].metric("Linked actions", linked_action_count)
    cols[3].metric("Audit events", audit_event_count)


def render_ask_about_button(entity_type: str, entity_id: str, label: str) -> None:
    """Render a small 'Ask about this' button that navigates to Knowledge Chat."""
    if st.button(f"💬 Ask about this", key=f"ask_{entity_type}_{entity_id}", help="Open Knowledge Chat about this record"):
        navigate_with_prefill("Project Knowledge", "knowledge_prefill", {
            "prefill_query": f"Tell me about {label}",
            "prefill_context": f"{entity_type}:{entity_id}",
        })
