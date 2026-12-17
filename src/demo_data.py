"""Synthetic demo customers and verified CloudDesk CRM knowledge base."""

from __future__ import annotations

from typing import Any, Dict, List

from src.database import Database

DEMO_CUSTOMERS: List[Dict[str, Any]] = [
    {
        "id": "cust_alex_morgan",
        "name": "Alex Morgan",
        "email": "alex.morgan@northstar-ops.example",
        "company": "Northstar Operations",
        "plan_tier": "Growth (Demo)",
        "product_name": "CloudDesk CRM",
        "is_demo": True,
        "bank_id": "supportmind-cust-alex-morgan",
        "demo_scenario": {
            "label": "Synthetic Demo Scenario",
            "suggested_first_issue": (
                "Hi, my CloudDesk CRM email integration stopped syncing new inbox "
                "messages this morning. Please keep troubleshooting steps short and direct."
            ),
            "suggested_followup_issue": (
                "The email sync issue came back again after my password update. "
                "What should I do?"
            ),
            "scenario_summary": "Email integration stopped syncing; prefers short, direct troubleshooting instructions.",
            "seed_memory_text": (
                "[Seeded demonstration memory] Customer Alex Morgan uses CloudDesk CRM. "
                "Previous issue: Email integration stopped syncing. "
                "Previous confirmed resolution: Reconnect the email account and refresh OAuth permissions. "
                "Communication preference: Wants short, direct troubleshooting instructions."
            ),
        },
    },
    {
        "id": "cust_priya_sharma",
        "name": "Priya Sharma",
        "email": "priya.sharma@veridian-retail.example",
        "company": "Veridian Retail Group",
        "plan_tier": "Business (Demo)",
        "product_name": "CloudDesk CRM",
        "is_demo": True,
            "bank_id": "supportmind-cust-priya-sharma",
        "demo_scenario": {
            "label": "Synthetic Demo Scenario",
            "suggested_first_issue": (
                "Hello, after importing our Q3 leads CSV into CloudDesk CRM, we are "
                "seeing duplicate customer records. I prefer detailed step-by-step explanations."
            ),
            "suggested_followup_issue": (
                "We imported another partner list and have duplicate contacts again. "
                "Can you guide me through fixing this?"
            ),
            "scenario_summary": "Duplicate customer records; prefers detailed step-by-step explanations.",
            "seed_memory_text": (
                "[Seeded demonstration memory] Customer Priya Sharma uses CloudDesk CRM. "
                "Previous issue: Duplicate customer records after contact import. "
                "Previous confirmed resolution: Use the deduplication workflow and merge matching records. "
                "Communication preference: Prefers detailed step-by-step explanations."
            ),
        },
    },
    {
        "id": "cust_daniel_carter",
        "name": "Daniel Carter",
        "email": "daniel.carter@apex-logistics.example",
        "company": "Apex Logistics",
        "plan_tier": "Enterprise (Demo)",
        "product_name": "CloudDesk CRM",
        "is_demo": True,
        "bank_id": "supportmind-cust-daniel-carter",
        "demo_scenario": {
            "label": "Synthetic Demo Scenario",
            "suggested_first_issue": (
                "Our CloudDesk CRM analytics dashboard loads slowly whenever our sales "
                "reps open it. Please keep your explanation concise with technical details."
            ),
            "suggested_followup_issue": (
                "Dashboard latency spiked again for our regional views. Any quick technical steps?"
            ),
            "scenario_summary": "Dashboard loads slowly; prefers concise explanations with technical details.",
            "seed_memory_text": (
                "[Seeded demonstration memory] Customer Daniel Carter uses CloudDesk CRM. "
                "Previous issue: Dashboard loads slowly. "
                "Previous confirmed resolution: Reduce unnecessary filters and clear outdated cached data. "
                "Communication preference: Prefers concise explanations with technical details."
            ),
        },
    },
]


VERIFIED_KB_ARTICLES: List[Dict[str, Any]] = [
    {
        "id": "kb_email_oauth_sync",
        "product_name": "CloudDesk CRM",
        "category": "Integrations",
        "title": "Email Integration Not Syncing (OAuth & Connection Refresh)",
        "symptoms": (
            "Inbound or outbound emails stop appearing in CloudDesk CRM, or email sync "
            "stops working after an authentication or password change."
        ),
        "verified_steps": [
            "Verified CloudDesk CRM guidance: Reconnect the email account integration and refresh OAuth permissions.",
            "General troubleshooting (not a CloudDesk-specific UI path): Check whether a recent mailbox password change, MFA change, or revoked consent invalidated the existing OAuth session, and re-authorize access if prompted.",
            "General troubleshooting: Confirm what exact error message or sync status the customer sees if reconnecting does not restore syncing.",
        ],
        "escalation_criteria": (
            "If reconnecting the email account and refreshing OAuth permissions fails or produces "
            "a persistent authorization error, recommend contacting human support with the exact error message. "
            "Do not promise automated escalation or specific Tier-2 SLA timelines."
        ),
        "policy_notes": (
            "Strict grounding boundary: Do NOT invent exact CloudDesk menu paths, button labels, "
            "OAuth scope names, or password-change instructions. Never ask the customer to share "
            "their email password, OAuth token, or API key."
        ),
    },
    {
        "id": "kb_duplicate_records",
        "product_name": "CloudDesk CRM",
        "category": "Data Management",
        "title": "Resolving Duplicate Customer Records via Deduplication Workflow",
        "symptoms": (
            "Multiple profiles exist for the same customer or contact, such as after contact imports "
            "or repeated record creation."
        ),
        "verified_steps": [
            "Verified CloudDesk CRM guidance: Use the CloudDesk CRM deduplication workflow to identify and merge matching customer records.",
            "General troubleshooting (not a CloudDesk-specific UI path): Review candidate duplicate pairs carefully before merging, and verify matching identifiers such as email address or company name.",
            "General troubleshooting: Before large imports or merges, check whether your import file contains duplicate rows and back up or export key contact fields if unsure.",
        ],
        "escalation_criteria": (
            "If the deduplication workflow cannot resolve the duplicates or shows unexpected conflicts, "
            "recommend contacting human support with sample record IDs or error details. "
            "Do not promise automated escalation or specific backend team SLAs."
        ),
        "policy_notes": (
            "Strict grounding boundary: Do NOT invent exact CloudDesk menu paths, button names, "
            "or unverified import checkbox names. Warn users to review records carefully before merging."
        ),
    },
    {
        "id": "kb_dashboard_performance",
        "product_name": "CloudDesk CRM",
        "category": "Performance",
        "title": "Improving Slow Dashboard Load Times",
        "symptoms": (
            "CloudDesk CRM dashboards or analytics views load slowly or experience latency."
        ),
        "verified_steps": [
            "Verified CloudDesk CRM guidance: Reduce unnecessary active dashboard filters and clear outdated cached data.",
            "General troubleshooting (not a CloudDesk-specific UI path): Narrow large date ranges or heavy filter combinations, clear stale browser cache/site data, and test whether a simpler view loads faster.",
            "General troubleshooting: Ask for browser console/network timing details or error messages if latency continues across views.",
        ],
        "escalation_criteria": (
            "If performance remains slow after reducing filters and clearing outdated cached data, "
            "recommend contacting human support with the workspace details, timestamp, and any observed error messages. "
            "Do not promise engineering SLAs or guaranteed load times."
        ),
        "policy_notes": (
            "Strict grounding boundary: Do NOT invent exact CloudDesk menu paths, button labels, "
            "specific page-load millisecond guarantees, or internal engineering escalation tiers."
        ),
    },
    {
        "id": "kb_billing_policies_escalation",
        "product_name": "CloudDesk CRM",
        "category": "Policies & Escalation",
        "title": "Billing, Refunds, SLAs, and Account Policy Boundaries",
        "symptoms": (
            "Questions about refunds, pricing discounts, custom SLA guarantees, warranty terms, "
            "contract amendments, or permission overrides."
        ),
        "verified_steps": [
            "Verified boundary: Billing eligibility, refunds, custom SLA commitments, warranty terms, and contract pricing cannot be verified or approved by this automated support agent.",
            "Ask the customer to share only non-sensitive reference details (such as their workspace name or general question) if they plan to contact human support.",
            "Recommend reaching out to a human support representative for authoritative confirmation—without claiming that this agent can directly create an internal billing ticket or guarantee an outcome.",
        ],
        "escalation_criteria": (
            "Always direct requests involving refunds, credit adjustments, legal/SLA commitments, "
            "or security permission overrides to human support without inventing policies."
        ),
        "policy_notes": (
            "Strict anti-hallucination policy: Never invent refund windows, warranty durations, "
            "pricing tiers, discount percentages, SLA uptime guarantees, or internal escalation team promises."
        ),
    },
]


def load_demo_data(db: Database) -> Dict[str, int]:
    """Load synthetic demo customers and verified CloudDesk CRM KB into SQLite.

    Does NOT create fake Hindsight memories.
    """
    customer_count = 0
    for customer in DEMO_CUSTOMERS:
        db.upsert_customer(
            customer_id=customer["id"],
            name=customer["name"],
            email=customer["email"],
            company=customer["company"],
            plan_tier=customer["plan_tier"],
            product_name=customer["product_name"],
            is_demo=customer["is_demo"],
            bank_id=customer["bank_id"],
            demo_scenario=customer["demo_scenario"],
        )
        customer_count += 1

    kb_count = 0
    for article in VERIFIED_KB_ARTICLES:
        db.upsert_kb_article(
            article_id=article["id"],
            product_name=article["product_name"],
            category=article["category"],
            title=article["title"],
            symptoms=article["symptoms"],
            verified_steps=article["verified_steps"],
            escalation_criteria=article["escalation_criteria"],
            policy_notes=article["policy_notes"],
        )
        kb_count += 1

    return {"customers_loaded": customer_count, "kb_articles_loaded": kb_count}
