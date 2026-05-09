"""Shared UI widgets. Imported by every page.

Per Architecture §7.7 and UI/UX §4 — keep these presentational only. No service
calls that mutate state; no direct DB or file I/O.
"""

from __future__ import annotations

import streamlit as st

from src import config
from src.services import project_service

_BADGE_COLORS = {
    "info": ("#DDEAF5", "#1E466D"),
    "success": ("#DCF3E5", "#246B43"),
    "warning": ("#FFF1D2", "#90610C"),
    "critical": ("#FBE1DC", "#9B2D20"),
    "muted": ("#E8ECEF", "#50606E"),
}


def render_theme() -> None:
    """Inject the command-center visual system for the Streamlit shell."""
    st.markdown(
        """
        <style>
        :root {
            --ds-bg: #f6f7f4;
            --ds-surface: #ffffff;
            --ds-surface-2: #f0f3f5;
            --ds-ink: #17222e;
            --ds-muted: #637184;
            --ds-faint: #8b96a5;
            --ds-line: #d9e0e7;
            --ds-navy: #12324a;
            --ds-navy-2: #1e466d;
            --ds-amber: #d99521;
            --ds-green: #2f8f5b;
            --ds-red: #c74735;
            --ds-blue: #2c74a7;
            --ds-shadow: 0 18px 48px rgba(18, 50, 74, 0.08);
            --ds-radius: 8px;
            --ds-radius-sm: 6px;
            --ds-fast: 160ms ease;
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
                radial-gradient(circle at 18% 0%, rgba(44, 116, 167, 0.08), transparent 28%),
                linear-gradient(180deg, #f8f9f6 0%, var(--ds-bg) 46%, #eef2f4 100%);
            color: var(--ds-ink);
            font-family: "Inter", "Segoe UI", system-ui, -apple-system, BlinkMacSystemFont, sans-serif;
        }

        [data-testid="stHeader"] {
            background: rgba(246, 247, 244, 0.82);
            backdrop-filter: blur(14px);
            border-bottom: 1px solid rgba(217, 224, 231, 0.76);
        }

        .block-container {
            max-width: 1440px;
            padding-top: 2rem;
            padding-bottom: 3.5rem;
            animation: ds-rise 260ms ease both;
        }

        [data-testid="stSidebar"] {
            background:
                linear-gradient(180deg, #102c42 0%, #163852 58%, #203747 100%);
            border-right: 1px solid rgba(255, 255, 255, 0.08);
            box-shadow: 14px 0 38px rgba(18, 50, 74, 0.14);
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
            letter-spacing: 0;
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
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius) !important;
            background: rgba(255, 255, 255, 0.84);
            box-shadow: var(--ds-shadow);
        }

        div[data-testid="stMetric"] {
            background:
                linear-gradient(180deg, rgba(255,255,255,.97), rgba(247,249,248,.95));
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            padding: .85rem .95rem;
            box-shadow: 0 12px 30px rgba(18, 50, 74, 0.055);
            position: relative;
            overflow: hidden;
        }

        div[data-testid="stMetric"]::before {
            content: "";
            position: absolute;
            inset: 0 auto 0 0;
            width: 4px;
            background: linear-gradient(180deg, var(--ds-blue), var(--ds-amber));
        }

        div[data-testid="stMetric"] label {
            color: var(--ds-muted) !important;
            font-weight: 760;
            font-size: .76rem;
            text-transform: uppercase;
            letter-spacing: .05em;
        }

        div[data-testid="stMetricValue"] {
            color: var(--ds-ink);
            font-weight: 820;
        }

        div[data-testid="stMetricDelta"] {
            font-weight: 740;
        }

        div[data-testid="stDataFrame"],
        div[data-testid="stDataEditor"] {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            overflow: hidden;
            box-shadow: 0 14px 34px rgba(18, 50, 74, 0.06);
        }

        [data-testid="stDataFrame"] div,
        [data-testid="stDataEditor"] div {
            font-size: .88rem;
        }

        button[kind="primary"], .stButton > button[kind="primary"] {
            background: linear-gradient(180deg, #214e73 0%, #153951 100%);
            color: #fff;
            border: 1px solid rgba(255,255,255,.12);
            box-shadow: 0 12px 26px rgba(18, 50, 74, 0.18);
        }

        .stButton > button {
            border-radius: var(--ds-radius-sm);
            border: 1px solid #cdd6de;
            transition: transform var(--ds-fast), box-shadow var(--ds-fast), border-color var(--ds-fast);
            font-weight: 720;
            letter-spacing: 0;
        }

        .stButton > button:hover {
            transform: translateY(-1px);
            border-color: var(--ds-blue);
            box-shadow: 0 10px 26px rgba(18, 50, 74, 0.12);
        }

        [data-baseweb="input"] > div,
        [data-baseweb="textarea"] textarea,
        [data-baseweb="select"] > div {
            border-radius: var(--ds-radius-sm);
            border-color: #cad4dc;
            background-color: rgba(255,255,255,.98);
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
            border-color: var(--ds-blue) !important;
            box-shadow: 0 0 0 3px rgba(44, 116, 167, 0.14);
        }

        .stButton > button:disabled,
        .stButton > button:disabled:hover,
        button:disabled,
        button:disabled:hover {
            color: rgba(23, 34, 46, .42) !important;
            background: #eef2f4 !important;
            border-color: #d8e0e7 !important;
            box-shadow: none !important;
            transform: none !important;
        }

        [data-testid="stExpander"] {
            border: 1px solid var(--ds-line);
            border-radius: var(--ds-radius);
            background: rgba(255,255,255,.86);
            box-shadow: 0 8px 24px rgba(18, 50, 74, 0.045);
            overflow: hidden;
        }

        [data-testid="stExpander"] summary {
            font-weight: 760;
            color: var(--ds-ink);
            background: linear-gradient(90deg, rgba(18, 50, 74, 0.045), rgba(217, 149, 33, 0.035));
        }

        [data-baseweb="tab-list"] {
            gap: .35rem;
            border-bottom: 1px solid var(--ds-line);
        }

        [data-baseweb="tab"] {
            border-radius: var(--ds-radius-sm) var(--ds-radius-sm) 0 0;
            color: var(--ds-muted);
            font-weight: 720;
            transition: background var(--ds-fast), color var(--ds-fast);
        }

        [data-baseweb="tab"][aria-selected="true"] {
            background: #ffffff;
            color: var(--ds-navy);
            box-shadow: inset 0 -3px 0 var(--ds-amber);
        }

        [data-testid="stAlert"] {
            border-radius: var(--ds-radius);
            border: 1px solid rgba(18, 50, 74, 0.08);
            box-shadow: 0 10px 28px rgba(18, 50, 74, 0.05);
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
            align-items: flex-end;
            justify-content: space-between;
            gap: 1rem;
            margin-bottom: .85rem;
        }

        .ds-page-head h1 {
            margin: .15rem 0 .25rem;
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
            max-width: 760px;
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
                align-items: flex-start;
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


def render_sidebar(page_names: list[str] | None = None) -> str | None:
    """Persistent sidebar: wordmark + project selector + footer.

    Writes `st.session_state['sel_project_id']`. Never authoritative; the DB is.
    """
    choice: str | None = None
    with st.sidebar:
        st.markdown(
            """
            <div class="ds-brand-shell">
                <div class="ds-brand-row">
                    <span class="ds-brand-mark">DS</span>
                    <div>
                        <div class="ds-brand-title">DocSync Scheduler</div>
                        <div class="ds-brand-subtitle">Construction command center</div>
                    </div>
                </div>
            </div>
            <span class="ds-sidebar-chip">● Local MVP · draft-safe AI</span>
            """,
            unsafe_allow_html=True,
        )
        st.divider()

        projects = project_service.list_projects()
        st.caption("Project")
        if not projects:
            st.info("No projects yet. Create one on Home.")
            st.session_state["sel_project_id"] = None
        else:
            labels = {p.project_id: p.name for p in projects}
            current = st.session_state.get("sel_project_id")
            if current not in labels:
                current = projects[0].project_id
            chosen = st.selectbox(
                "Select project",
                options=list(labels.keys()),
                index=list(labels.keys()).index(current),
                format_func=lambda k: labels[k],
                label_visibility="collapsed",
                key="sidebar_project_select",
            )
            st.session_state["sel_project_id"] = chosen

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
    return choice
