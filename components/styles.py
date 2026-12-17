"""Shared CSS styles and safe HTML helpers for SupportMind AI."""

from __future__ import annotations

import html
import streamlit as st


def esc(value: object) -> str:
    """HTML-escape any dynamic text before rendering inside markup."""
    return html.escape(str(value or ""), quote=True)


def inject_global_styles() -> None:
    """Inject cohesive SaaS styling (navy/indigo + light neutral palette)."""
    st.markdown(
        """
        <style>
        /* Layout & Typography */
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2.5rem;
            max-width: 1320px;
        }
        html, body, [class*="css"] {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            color: #0F172A;
        }

        /* Sidebar styling */
        section[data-testid="stSidebar"] {
            background-color: #0F172A;
            color: #E2E8F0;
            border-right: 1px solid #1E293B;
        }
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] p,
        section[data-testid="stSidebar"] span,
        section[data-testid="stSidebar"] div {
            color: #E2E8F0;
        }
        section[data-testid="stSidebar"] .stSelectbox div[data-baseweb="select"] > div {
            background-color: #1E293B;
            border-color: #334155;
            color: #F8FAFC;
        }
        section[data-testid="stSidebar"] .stButton > button {
            background-color: #1E293B;
            color: #F8FAFC;
            border: 1px solid #334155;
            border-radius: 8px;
            font-weight: 500;
        }
        section[data-testid="stSidebar"] .stButton > button:hover {
            background-color: #312E81;
            border-color: #6366F1;
        }

        /* Cards & Panels */
        .sm-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 12px;
            padding: 1.15rem 1.25rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            margin-bottom: 0.9rem;
            overflow-wrap: break-word;
        }
        .sm-card-subtle {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 0.95rem 1.1rem;
            margin-bottom: 0.75rem;
            overflow-wrap: break-word;
        }
        .sm-hero {
            background: #1E293B;
            color: #F8FAFC;
            border: 1px solid #334155;
            border-radius: 14px;
            padding: 1.4rem 1.6rem;
            margin-bottom: 1.15rem;
        }
        .sm-hero h1, .sm-hero h2, .sm-hero p {
            color: #F8FAFC;
            margin: 0;
        }

        /* Metric cards */
        .sm-metric {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-top: 3px solid #4F46E5;
            border-radius: 10px;
            padding: 1rem 1.1rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }
        .sm-metric-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
            margin-bottom: 0.35rem;
        }
        .sm-metric-value {
            font-size: 1.65rem;
            font-weight: 700;
            color: #0F172A;
            line-height: 1.2;
        }
        .sm-metric-sub {
            font-size: 0.8rem;
            color: #475569;
            margin-top: 0.3rem;
        }

        /* Badges */
        .sm-badge {
            display: inline-block;
            padding: 0.18rem 0.55rem;
            border-radius: 999px;
            font-size: 0.74rem;
            font-weight: 600;
            letter-spacing: 0.02em;
            line-height: 1.4;
            margin-right: 0.35rem;
        }
        .sm-badge-indigo {
            background: #EEF2FF;
            color: #3730A3;
            border: 1px solid #C7D2FE;
        }
        .sm-badge-slate {
            background: #F1F5F9;
            color: #334155;
            border: 1px solid #CBD5E1;
        }
        .sm-badge-green {
            background: #ECFDF5;
            color: #065F46;
            border: 1px solid #A7F3D0;
        }
        .sm-badge-amber {
            background: #FFFBEB;
            color: #92400E;
            border: 1px solid #FDE68A;
        }
        .sm-badge-red {
            background: #FEF2F2;
            color: #991B1B;
            border: 1px solid #FECACA;
        }

        /* Status rows in dark sidebar */
        .sm-status-pill {
            padding: 0.45rem 0.65rem;
            border-radius: 8px;
            font-size: 0.8rem;
            font-weight: 500;
            margin-bottom: 0.45rem;
            border: 1px solid #334155;
            background: #1E293B;
        }
        .sm-dot {
            display: inline-block;
            width: 8px;
            height: 8px;
            border-radius: 50%;
            margin-right: 0.45rem;
        }
        .sm-dot-ok { background: #10B981; }
        .sm-dot-warn { background: #F59E0B; }
        .sm-dot-err { background: #EF4444; }

        /* Workflow diagram */
        .sm-flow-wrap {
            display: flex;
            flex-direction: column;
            align-items: center;
            gap: 0.35rem;
            padding: 0.6rem 0;
        }
        .sm-flow-step {
            width: 100%;
            max-width: 480px;
            background: #F8FAFC;
            border: 1px solid #CBD5E1;
            border-left: 4px solid #4F46E5;
            border-radius: 8px;
            padding: 0.6rem 0.95rem;
            text-align: center;
            font-size: 0.9rem;
            font-weight: 600;
            color: #1E293B;
        }
        .sm-flow-step-highlight {
            background: #EEF2FF;
            border-color: #A5B4FC;
            border-left: 4px solid #4338CA;
            color: #1E1B4B;
        }
        .sm-flow-arrow {
            font-size: 0.95rem;
            font-weight: 700;
            color: #4F46E5;
            line-height: 1;
        }

        /* Memory item card */
        .sm-mem-item {
            background: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-left: 3px solid #4F46E5;
            border-radius: 8px;
            padding: 0.7rem 0.9rem;
            margin-bottom: 0.55rem;
            font-size: 0.87rem;
            color: #1E293B;
        }
        .sm-mem-meta {
            font-size: 0.74rem;
            color: #64748B;
            margin-top: 0.3rem;
        }

        /* Comparison columns */
        .sm-compare-box {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 1rem 1.1rem;
            height: 100%;
            overflow-wrap: break-word;
        }
        .sm-compare-box-hindsight {
            border-color: #A5B4FC;
            border-top: 3px solid #4F46E5;
            background: #FAFBFF;
        }
        .sm-compare-box-baseline {
            border-top: 3px solid #94A3B8;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
