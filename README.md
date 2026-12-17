# SupportMind AI — A Memory-Powered Customer Support Agent

**Hackathon:** HackWithHyderabad 4.0 — *AI Agents That Learn Using Hindsight*

SupportMind AI is an evidence-grounded SaaS customer support agent that maintains persistent cross-session customer memory using **Hindsight** (`hindsight-client`), generates fast, policy-safe responses via **Groq** (`openai/gpt-oss-120b`), and stores application metadata and conversation transcripts in **SQLite**.

---

## Problem Being Solved

Traditional AI support chatbots are stateless: every time a customer opens a new support ticket or returns days later, the agent forgets their product environment, past troubleshooting steps, previously confirmed resolutions, and communication preferences. Customers are forced to repeat themselves, and agents give generic advice.

SupportMind AI solves this by giving each customer a dedicated, persistent **Hindsight memory bank** that retains experiences across sessions, recalls relevant historical context before answering, reflects on patterns across interactions, and visibly proves how remembered context improves support quality.

---

## Key Features

- **Persistent Cross-Session Memory (Hindsight):** Each customer maps to a stable Hindsight `bank_id` (`supportmind-cust-...`) so memories survive new conversations and app restarts.
- **Live Memory Insights Panel:** Displays real memories recalled from Hindsight (`"Recalled from persistent Hindsight memory"`), categorized into previous issues, solutions, preferences, environment context, and follow-ups—or honestly displays `"No relevant past memory found."`
- **Memory Learning Visualization:** Tracks progression from First Interaction → Later Interaction → Returning Customer → Repeated Issue, with a live side-by-side comparison of **"Without remembered context"** vs. **"With Hindsight-recalled context"** using actual retrieved memories.
- **Strict Anti-Hallucination Grounding:** Separates Verified Knowledge Base steps, Customer-Provided Info, Recalled Hindsight Memory, and Unknown Information. Never invents refund policies, pricing, SLAs, or unconfirmed resolutions.
- **Verified Service Diagnostics:** Real connectivity and model verification for Groq (`client.models.list()`) and Hindsight (`get_version()` + bank probe)—status indicators only turn green after live verification.
- **Synthetic Demo Suite:** 3 realistic CloudDesk CRM demo profiles (`Alex Morgan`, `Priya Sharma`, `Daniel Carter`) with optional explicitly labeled demonstration memory seeding.

---

## Architecture

```text
Customer Message (Streamlit UI)
        │
        ▼
SupportAgentService (src/agent_service.py)
  ├─► 1. Verified KB Match (SQLite knowledge_base)
  ├─► 2. RECALL: HindsightService.recall_customer_memory(bank_id, query)
  ├─► 3. REFLECT: HindsightService.reflect_on_customer(bank_id, query) [when memories exist]
  ├─► 4. LLM Inference: Groq API (openai/gpt-oss-120b) with grounded prompt
  │       └─► Optional baseline inference without recalled memory for comparison
  └─► 5. RETAIN: HindsightService.retain_customer_memory(bank_id, interaction)
        │
        ▼
SQLite (Metadata, Sessions, Transcripts, Tickets, Memory Audit Events)
```

---

## How Hindsight Is Used (`retain`, `recall`, `reflect`)

SupportMind AI integrates the official `hindsight-client` Python SDK (`Hindsight` class) in `src/hindsight_service.py` and `src/memory_service.py`:

1. **Stable Customer Memory Banks (`create_bank`)**: Every customer gets a persistent bank ID (`supportmind-cust-<slug>`). Creating a new chat session does **not** create a new bank.
2. **Recall (`recall`)**: Before generating a reply, the agent queries the customer's bank across `world`, `experience`, and `observation` memory types, validates `customer_id` attribution, and injects only actual returned items into the prompt.
3. **Reflect (`reflect`)**: When memories are recalled, SupportMind AI invokes Hindsight's `reflect` API to synthesize recurring issues, confirmed resolutions, and communication preferences across sessions.
4. **Retain (`retain`)**: After each successful turn (and when the customer confirms an issue is resolved), the agent stores structured interaction context, explicit customer preferences, and confirmed vs. unconfirmed resolution status into Hindsight (with potential secrets redacted).

---

## Technology Stack

- **Frontend / UI:** Python 3.11+, Streamlit
- **LLM Inference:** Groq Python SDK (`openai/gpt-oss-120b`, configurable via `GROQ_MODEL`)
- **Persistent Long-Term Memory:** Hindsight Cloud (`hindsight-client`, `https://api.hindsight.vectorize.io`)
- **Application Metadata & Tickets:** SQLite (`sqlite3`)
- **Testing:** `pytest` + `streamlit.testing.v1.AppTest`

---

## Installation & Setup

### 1. Clone / Open Project Directory
```powershell
cd "C:\Users\vadla\OneDrive\Desktop\HYD"
```

### 2. Create and Activate Virtual Environment
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 3. Install Dependencies
```powershell
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Copy `.env.example` to `.env` and fill in your real API keys:
```powershell
Copy-Item .env.example .env
```

Required variables in `.env`:
- `GROQ_API_KEY`: Your Groq API key from [console.groq.com](https://console.groq.com/keys)
- `GROQ_MODEL`: Default `openai/gpt-oss-120b`
- `HINDSIGHT_API_KEY`: Your Hindsight Cloud API key from [ui.hindsight.vectorize.io](https://ui.hindsight.vectorize.io)
- `HINDSIGHT_BASE_URL`: `https://api.hindsight.vectorize.io` (or your self-hosted Hindsight server URL)

> Never commit `.env` or API keys to Git.

---

## Running the Application

```powershell
.\.venv\Scripts\streamlit.exe run app.py
```

Open the URL printed in the terminal (typically `http://localhost:8501`).

---

## Loading Demo Customers & Hackathon Walkthrough

Demo profiles (`Alex Morgan`, `Priya Sharma`, `Daniel Carter`) and the Verified CloudDesk CRM Knowledge Base load automatically on first startup, or manually via **About / System Status → Load Demo Customer Data**.

### Live Cross-Session Demo Flow
1. Select **Alex Morgan [Demo]** in the sidebar and open **Customer Conversations**.
2. Ask about email sync stopping and state a preference for short, direct troubleshooting steps (or click **Demo Scenario Quick Prompts → Fill Session 1 Prompt**).
3. Observe the **Memory Insights** panel: `"No relevant past memory found."` on the very first turn, followed by `"Retention: New interaction was persisted to Hindsight."`
4. Click **Mark Issue Resolved** once resolved (retains confirmed resolution in Hindsight).
5. Click **New Conversation** in the sidebar to start a completely separate session for Alex Morgan.
6. Ask a follow-up question (e.g., *"The email sync issue came back again after my password update. What should I do?"*).
7. Observe **Memory Insights** showing `"Recalled from persistent Hindsight memory"` and **Memory Insights → Learning Progression & Comparison** displaying the side-by-side **"Without remembered context"** vs. **"With Hindsight-recalled context"** view.

---

## Running Tests

```powershell
.\.venv\Scripts\pytest.exe tests -v
```

Note: Unit and Streamlit `AppTest` smoke tests use isolated temporary SQLite databases and mocked API clients where external credentials are absent. Live end-to-end verification against Groq and Hindsight Cloud requires valid `GROQ_API_KEY` and `HINDSIGHT_API_KEY` values in `.env`.

---

## Known Limitations & Hackathon Notes

- **Live API Credentials Required for Cloud Memory & LLM:** Without `GROQ_API_KEY` and `HINDSIGHT_API_KEY` in `.env`, the app runs in setup/diagnostics mode and honestly reports services as unconfigured rather than faking memory or AI replies.
- **Band AI Desktop Requirement:** The HackWithHyderabad 4.0 hackathon problem statement separately requires participants to download and use **Band AI desktop**. Band AI is **not** integrated into this Python/Streamlit application codebase and must be handled separately per hackathon submission rules.
- **Hindsight Cloud Consolidation Timing:** Hindsight observation consolidation after `retain()` may take a short moment server-side before appearing in `reflect` observations.

---

## Future Improvements

- Webhook or async background polling for Hindsight observation consolidation status
- Multi-product Knowledge Base importer (Markdown/PDF ingestion)
- Customer sentiment and CSAT trend tracking tied to confirmed ticket resolutions
- Role-based agent escalation handoff queue

---

## GitHub Repository Preparation Checklist

- [ ] Verify `.env` is NOT tracked (`git status` should never list `.env` or `data/*.db`)
- [ ] Confirm `.env.example` contains only placeholder values
- [ ] Run `pytest tests -v` and confirm all local tests pass
- [ ] Test live flow with real `GROQ_API_KEY` and `HINDSIGHT_API_KEY`
- [ ] Verify `README.md` screenshots/walkthrough and hackathon submission links
