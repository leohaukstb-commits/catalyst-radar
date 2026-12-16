# Catalyst Radar

**A local learning tool that finds upcoming stock catalysts (FDA decisions and court rulings), has a team of AI agents assess them, and compares their view with what the stock market has already priced in.**

> [!WARNING]
> **Not investment advice.** Everything the tool outputs (probabilities, "long"/"short" signals, leverage tables) is an estimate by a program, made for learning and for a **paper portfolio**. It can be wrong. Do not trade real money on it, and certainly not with leverage. Depending on your country, passing such signals on to others may require a financial license.

> [!NOTE]
> **Vibe-coded.** This project was entirely "vibe-coded": it was built in conversation with an AI coding assistant ([Claude Code](https://claude.com/claude-code)). A human supplied the ideas, wishes and feedback; the AI wrote the code. Expect a working hobby project, not an audited financial product.

---

## What it does

Every morning (or whenever you start it) this pipeline runs:

```
① find events ──► ② market data ──► ③ research data ──► ④ AI team ──► ⑤ dashboard + self-check
```

1. **Find events**
   - **FDA decisions:** full-text search of filings with the US Securities and Exchange Commission (SEC EDGAR) for "PDUFA" → date, company, text passage.
   - **Court dates:** search for phrases like "trial is scheduled", "Markman hearing" or "final written decision". A small model turns the passages into structured events: type, court, opponent, what it is about, and what outcome would be favorable for the company.
2. **Market data** (via `yfinance`): price, price history, market cap, option chains → *implied move* (straddle ÷ price), calls/puts, short interest, analyst price targets. Plus headlines from Google News.
3. **Research data** (free, official APIs): clinical trials (ClinicalTrials.gov), the company's previous FDA approvals and published rejection letters (openFDA), scientific articles (PubMed), the company's financial position.
4. **AI team** (through an LLM provider of your choice: a Claude subscription, an Anthropic API key or any OpenAI-compatible provider, see [Choose your LLM access](#2-choose-your-llm-access)):
   - FDA events: **medical**, **regulatory** and **financial** agents.
   - Court events: **legal** and **financial** agents.
   - Each agent only gets "its" data and may run up to 3 web searches if the provider supports it. A **lead agent** combines the reports into one estimate: probability, price reaction for yes and for no, reasoning and risks.
   - The **program** (not the AI) then calculates transparently: market-implied probability, edge, expected value, signal, risk, and the leverage at which a total loss would occur. A signal requires an edge of at least 10 points versus the market, an expected value of at least 2 %, and at least medium confidence.
   - **Polymarket** is read as an additional reference only. No betting.
5. **Dashboard and self-check**
   - A local dashboard shows everything.
   - Every AI estimate is stored and never overwritten. After the decision, the tool records the outcome and the price reaction.
   - It compares the AI with a simple base rate (Brier score) and runs a paper portfolio ($1,000 per signal, no leverage).

### The dashboard

- An overview with ticker tape, search, key figures and a radar table, filterable by *Upcoming / Signals / Decided / All* and by *FDA / Court*.
- One full-page detail view per event, showing:
  - the AI's verdict with a probability bar (AI vs. market)
  - a price chart with the yes/no scenario at the event date
  - the agents' reports
  - market positioning
  - a leverage table with the risk of a total loss
  - trials or case data, and sources
- Design: a small design system called "Forecast Terminal" (`web/ds/`), switchable between a dark **Terminal** and a light **Paper** theme.

## Code structure

| File | Purpose |
|---|---|
| `radar/__main__.py` | Commands (`collect`, `ai`, `polymarket`, `results`, `daily`, `report`, `dashboard`) and the pipeline |
| `radar/sec.py` | SEC EDGAR: PDUFA full-text search, a company's latest filings |
| `radar/court.py` | Court dates from SEC filings (search + small-model extraction) |
| `radar/market.py` | Quotes, price history, options, market positioning (yfinance) |
| `radar/news.py` | Headlines (Google News RSS) |
| `radar/research.py` | ClinicalTrials.gov, openFDA (approvals, rejection letters), PubMed, financials |
| `radar/llm.py` | LLM provider layer: Claude CLI, Anthropic API or OpenAI-compatible, always with a fixed JSON schema |
| `radar/estimate.py` | Prompt and schema of the estimate; calculation (market probability, signal, risk, leverage) |
| `radar/team.py` | Specialist agents and lead agent (FDA and court events) |
| `radar/polymarket.py` | Polymarket search (read only) |
| `radar/results.py` | Self-check: real outcomes, Brier score, paper portfolio |
| `radar/server.py` | Small local web server (only `127.0.0.1`) + `/api/data` |
| `radar/db.py` | SQLite schema (`data/radar.db`) |
| `web/` | Dashboard (HTML/CSS/JS, no framework); `web/ds/` = design system |
| `daily.sh`, `setup/install-daily.sh` | Daily run via macOS launchd |

## Setup guide

### Requirements

- **macOS** (Linux works too; only the daily job and the double-click launcher are macOS-specific)
- **Python 3.10+** (3.12 recommended), ideally with [`uv`](https://docs.astral.sh/uv/)
- **Access to an LLM**, any one of:
  - a Claude subscription or Claude Code,
  - an Anthropic API key,
  - any OpenAI-compatible provider (OpenAI, OpenRouter, Gemini, Groq …),
  - free and local with [Ollama](https://ollama.com).

  The repo contains no keys. You put your own key only into your local `.env`.

### 1. Download and install

```bash
git clone https://github.com/leohaukstb-commits/catalyst-radar.git
cd catalyst-radar
uv venv --python 3.12 .venv           # or: python3 -m venv .venv
uv pip install --python .venv/bin/python -r requirements.txt   # or: .venv/bin/pip install -r requirements.txt
```

### 2. Choose your LLM access

```bash
cp .env.example .env      # then open .env and fill in one option
```

| Option | What you need | Agents' web search | Cost |
|---|---|---|---|
| **A: Claude subscription / Claude Code** | the `claude` command line installed and logged in ([guide](https://docs.claude.com/en/docs/claude-code)); nothing needed in `.env` | yes | uses your subscription quota |
| **B: Anthropic API** | `ANTHROPIC_API_KEY` from the [Anthropic Console](https://console.anthropic.com) | yes (server-side web search) | pay per use |
| **C: OpenAI-compatible** | `RADAR_BASE_URL`, `OPENAI_API_KEY`, `RADAR_MODEL`, `RADAR_MODEL_SMALL`, e.g. for OpenAI, OpenRouter, Gemini, Groq | no | pay per use |
| **C local: Ollama** | Ollama installed, `RADAR_BASE_URL=http://localhost:11434/v1`, model names set | no | free (your computer does the work) |

- If `RADAR_PROVIDER` is empty, the tool detects your access itself: Anthropic key → OpenAI-compatible → `claude` command line.
- **Without web search** (option C), the agents rely only on the collected data. For example, they will not notice on their own that a date was postponed at short notice.
- Quality depends heavily on the model. Small local models estimate noticeably worse.
- For option A the tool calls `claude -p` with `--setting-sources local`, `--strict-mcp-config` and `--no-session-persistence`, so your own hooks, MCP servers and sessions stay out of it.

Quick test:

```bash
.venv/bin/python -c "from radar import llm; print(llm.provider(), llm.model(), llm.model(small=True))"
```

### 3. Set a contact for the SEC (recommended)

The SEC asks for a contact in the User-Agent of automated requests. Add it to `.env`:

```bash
RADAR_SEC_CONTACT=you@example.com
```

### 4. First run

```bash
.venv/bin/python -m radar collect     # collect data (5–10 minutes)
.venv/bin/python -m radar ai          # AI team estimates the events of the next 45 days
.venv/bin/python -m radar dashboard   # open the dashboard: http://127.0.0.1:8777
```

On a Mac you can also double-click `Start Dashboard.command`.

More commands:

```bash
.venv/bin/python -m radar daily            # everything in a row: collect, ai, polymarket, results
.venv/bin/python -m radar ai --kind=court  # only court events
.venv/bin/python -m radar ai --single      # one model instead of the team (cheaper)
.venv/bin/python -m radar report           # table in the terminal
```

### 5. Daily run (optional, macOS)

```bash
./setup/install-daily.sh              # every morning at 7:30 am, log in data/run.log
launchctl bootout gui/$(id -u)/local.catalyst-radar.daily   # turn it off again
```

On Linux, use a cron entry that runs `daily.sh`.

### Cost and usage

- All data sources are free.
- The AI runs on **your** access. The team uses about 4–5 times as much as a single model. With 10–20 events per day this can hit a Claude subscription's 5-hour limit, or cost real money with an API key. Then use `--single`, a smaller model, or local Ollama.

## Limitations and honest notes

- **Data coverage:** only events that companies mention in their own SEC filings are found. Large or foreign companies are often missing. Court dates are sometimes only known to the month.
- **"Market probability"** is calculated from the price reactions the AI itself estimates, so it is not a pure market number.
- **Implied move:** if the first option expiry is long after the event, it contains more than just the event.
- **AI estimates vary** from run to run. Whether the AI is really better than a simple base rate only shows after about 20 evaluated decisions.
- **Terms of use:** Yahoo (yfinance) and Google News data are meant for personal use. SEC, openFDA, ClinicalTrials.gov and PubMed have their own rules, such as rate limits. Every user fetches the data themselves; the repo contains no data.
- **Court dockets** (CourtListener) are not connected yet; that would need a free account with a key. The legal agent searches the web instead.

## Privacy

The repo contains only code. Your own data (`data/radar.db`, logs), the Python environment and your keys (`.env`) are excluded by `.gitignore`. Only the template `.env.example` with no real values is included. The web server listens only on `127.0.0.1`, so it is reachable only from your own computer.

## License

[MIT](LICENSE). Use at your own risk.
