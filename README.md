# ISO 27001 Autonomous Compliance Auditor

An agentic system that conducts ISO 27001:2022 compliance audits through conversation.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env   # defaults work if machine has Bedrock IAM access
```

## Run

```bash
streamlit run src/app.py
```

Opens at `http://localhost:8501`.

With Docker:
```bash
docker compose up --build
```

## Requirements

- Python 3.11+
- AWS IAM credentials with Bedrock access (Claude Sonnet)
- No API keys needed — uses IAM auth chain

---

## LLM Configuration

### Current Setup: AWS Bedrock (No API Keys)

This system uses **AWS Bedrock** with **Claude Sonnet** via IAM authentication. No API keys are stored or needed — the machine's IAM role/profile/SSO credentials handle auth automatically through boto3's credential chain.

```
.env.example:
  AWS_REGION=us-east-1
  BEDROCK_MODEL_ID=us.anthropic.claude-sonnet-4-5-20250929-v1:0
```

If your machine has AWS credentials configured (via `aws configure`, instance profile, or SSO), it works out of the box.

### How to Switch to a Different Model

The entire LLM configuration is abstracted into **ONE file**: `src/utils/llm.py`

Every agent calls `get_llm()` — none of them know which provider is behind it. To switch models, you only change this file and `.env`.

---

### Example: Switch to OpenAI GPT-4o

**1. Install dependency:**
```bash
pip install langchain-openai
```

**2. Update `.env`:**
```
OPENAI_API_KEY=sk-your-key-here
MODEL_NAME=gpt-4o
```

**3. Replace `src/utils/llm.py`:**
```python
from langchain_openai import ChatOpenAI
import os
from dotenv import load_dotenv

load_dotenv()

def get_llm(temperature=0.3, max_tokens=4096):
    return ChatOpenAI(
        model=os.getenv("MODEL_NAME", "gpt-4o"),
        api_key=os.getenv("OPENAI_API_KEY"),
        temperature=temperature,
        max_tokens=max_tokens,
    )
```

That's it. No other files need to change.

---

### Example: Switch to Anthropic Claude (Direct API)

**1. Install dependency:**
```bash
pip install langchain-anthropic
```

**2. Update `.env`:**
```
ANTHROPIC_API_KEY=sk-ant-your-key-here
MODEL_NAME=claude-sonnet-4-20250514
```

**3. Replace `src/utils/llm.py`:**
```python
from langchain_anthropic import ChatAnthropic
import os
from dotenv import load_dotenv

load_dotenv()

def get_llm(temperature=0.3, max_tokens=4096):
    return ChatAnthropic(
        model=os.getenv("MODEL_NAME", "claude-sonnet-4-20250514"),
        api_key=os.getenv("ANTHROPIC_API_KEY"),
        temperature=temperature,
        max_tokens=max_tokens,
    )
```

---

### Example: Switch to a Different Bedrock Model

Just change `.env` — no code changes needed:
```
BEDROCK_MODEL_ID=anthropic.claude-3-haiku-20240307-v1:0
```

Or for Amazon Titan:
```
BEDROCK_MODEL_ID=amazon.titan-text-premier-v1:0
```

---

### Why This Design

The `get_llm()` factory pattern means:
- **Zero coupling** — agents import `get_llm()`, not `ChatOpenAI` or `ChatBedrock`
- **One-file swap** — change provider by editing only `src/utils/llm.py`
- **No API keys in code** — everything from `.env` or IAM
- **Same interface** — all LangChain chat models share the same `.invoke()` API

---

## How It Works

### Initial Setup

The app starts with a **company background upload screen**:

- **Default:** Uses `data/company_background.pdf` (Meridian Pay Sdn. Bhd. — a fictional fintech)
- **Custom:** Upload any company profile PDF and the system will audit THAT company instead
- The planner reads the company context and selects relevant controls based on the company's risk profile

Click **Start Audit** to begin.

---

## Workflow Stages

```
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 1: PLANNING                                                │
│ Agent reads company PDF → selects 15-18 controls → groups by     │
│ theme → sequences by risk priority                               │
│ Output: audit_plan with 4-5 themed control groups                │
└──────────────────────────────┬──────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 2: GREETING                                                │
│ Agent introduces itself → states scope → asks first question     │
│ Output: opening message + first control question                 │
└──────────────────────────────┬──────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 3: INTERVIEWING (repeats per user message)                 │
│                                                                   │
│ 3a. Orchestrator classifies intent (continue/status/close)       │
│ 3b. Interviewer asks/probes/pushes back (uses tools if needed)   │
│ 3c. Evidence extracted and accumulated per control               │
│ 3d. Self-assessment: enough info? → YES: trigger assessment      │
│                                    → NO: wait for next answer    │
│                                                                   │
│ When control is complete:                                        │
│ 3e. Assessor classifies finding (conformity/observation/NC)      │
│ 3f. Advance to next control, reset evidence                      │
└──────────────────────────────┬──────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 4: CLOSING                                                 │
│ Triggered when: user says "wrap up" OR all controls covered      │
│ Agent summarizes findings → states conformities/observations/NCs │
└──────────────────────────────┬──────────────────────────────────┘
                               │
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│ STAGE 5: REPORT GENERATION                                       │
│ Generates full Markdown audit report + PDF                       │
│ Download buttons appear for both formats                         │
└─────────────────────────────────────────────────────────────────┘
```

---

## Frontend Metrics & What They Mean

### Top Status Banner (above chat)

| Metric | What It Shows |
|--------|--------------|
| 🎯 **Now** | The control currently being discussed (e.g., `A.5.12`) |
| 📊 **Done** | Controls assessed / total planned (e.g., `3/18`) |
| 💬 **Activity** | Last action taken by the agent system |

### Sidebar Dashboard

| Metric | Meaning |
|--------|---------|
| **Progress bar** | Visual: how many controls assessed out of total |
| **📌 Remaining** | Number of controls still to be covered |
| **✅ (count)** | Conformities — controls operating effectively |
| **⚠️ (count)** | Observations — controls that partially exist but have gaps |
| **❌ (count)** | Non-Conformities — controls that are absent or fundamentally broken |
| **Now: `A.5.12`** | Current control being probed |
| **Depth: 🟢🟢⚪** | How many exchanges on current control (visual dots) |

### Sidebar: Activity Feed

Shows the last 4 actions, e.g.:
```
🎯 A.5.12 (depth 2/3 | evidence: partial)
🚩 flag_evasion → EVASIVE
⚠️ A.5.12 → OBSERVATION
➡️ Next: A.5.34
```

### Sidebar: Findings

Each assessed control shows:
- **Icon** (✅/⚠️/❌) — finding type
- **Control ID** — e.g., A.5.12
- **Severity** — :green[Low] / :orange[Medium] / :red[High]
- **Summary** — first 100 chars of the finding explanation

### Sidebar: Gaps

Only appears when non-conformities exist. Shows controls requiring corrective action.

### Per-Message: Agent State (collapsible)

| Field | Meaning |
|-------|---------|
| **Flow** | Which agents ran this turn (e.g., "Interviewer \| A.5.12 \| Depth 2/3") |
| **Control** | What control is being discussed |
| **Depth** | Exchange count on this control |
| **Covered** | Total controls assessed so far |
| **🔧 Tools Used** | Which tools the agent called and their results |

### Per-Message: Live Execution Panel

While the agent is processing, shows real-time steps:
```
🤖 Agent working...
🧠 Orchestrator → `continue` — Normal audit answer
🎯 Interviewer analyzing response for A.5.12...
🚩 Tool executing: flag_evasion
   → EVASIVE — Push back for specifics
📊 Evidence: partial — Claims given but no evidence offered yet
✅ Done
```

---

## Finding Classification

| Type | Severity | Meaning | Example |
|------|----------|---------|---------|
| ✅ Conformity | Low | Control works, evidence proves it | "MFA for all staff, quarterly reviews, report available" |
| ⚠️ Observation | Medium | Partially exists, has gaps | "Draft policy exists but not deployed" |
| ❌ Non-Conformity | High | Completely absent or broken | "No classification scheme at all" |

---

## Architecture

```
╔══════════════════════════════════════════════════════════════════════════╗
║                    ORCHESTRATOR (LLM + Structured Output)                ║
║                                                                         ║
║  Input:  user message + audit state                                     ║
║  Output: {action: "continue" | "status" | "close", reasoning: "..."}    ║
║  Method: llm.with_structured_output(RoutingDecision)                    ║
╚═══════════╤═══════════════════════╤═══════════════════╤══════════════════╝
            │                       │                   │
       "continue"              "status"             "close"
            │                       │                   │
            ▼                       ▼                   ▼
┌───────────────────────┐  ┌──────────────┐  ┌───────────────────────────┐
│  INTERVIEWER          │  │ STATUS NODE  │  │  CLOSING → REPORTER       │
│  (ReAct Agent)        │  │ (progress)   │  │  (summary → MD + PDF)    │
│                       │  └──────────────┘  └───────────────────────────┘
│  Tools:               │
│  📖 lookup_control    │
│  📊 assess_evidence   │
│  🚩 flag_evasion      │
│  📍 check_progress    │
│                       │
│  After response:      │
│  ┌─────────────────┐  │
│  │ Extract evidence│  │
│  │ (claims,       │  │
│  │  specifics,    │  │
│  │  evidence,     │  │
│  │  gaps)         │  │
│  └────────┬────────┘  │
│           │           │
│           ▼           │
│  ┌─────────────────┐  │
│  │ Self-assess:   │  │
│  │ Complete?      │  │
│  │ YES → ASSESSOR │  │
│  │ NO  → WAIT     │  │
│  └────────┬────────┘  │
└───────────┼───────────┘
            │
            ▼ (when complete)
┌───────────────────────┐
│  ASSESSOR             │
│  Reads: structured    │
│  evidence + auditor   │
│  stated finding       │
│                       │
│  Outputs:             │
│  ✅ conformity         │
│  ⚠️ observation        │
│  ❌ non-conformity     │
└───────────────────────┘
```

**6 agents** · **4 tools** · **LangGraph state machine** · **Evidence accumulation** · **Self-assessment**

---

## What I'd Build Next (Given Another Week)

1. **State persistence** (SQLite) — survive page refresh, resume sessions
2. **Streaming responses** — real-time typing instead of waiting
3. **Merge evidence extraction** into main LLM call — reduce 2s latency
4. **Minimum 2 exchanges** before self-assessment can trigger
5. **Output validation + retry** — catch character breaks
6. **Evidence file upload** — auditee attaches actual documents

## Walkthrough

[Recording link]
