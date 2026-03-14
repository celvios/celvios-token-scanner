# Celvios Token Intelligence Scanner

A standalone Python tool that scans the DeFi landscape to identify protocols with **committed teams** but **underperforming tokens** — the gap that signals a motivated client ready to invest in growth infrastructure.

Built for [Celvios](https://celvios.com), a DeFi protocol studio that builds autonomous yield agents.

---

## How It Works

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   DeFiLlama     │     │   DexScreener    │     │   GitHub API    │
│   (TVL data)    │     │  (Price/Volume)  │     │  (Dev activity) │
└────────┬────────┘     └────────┬─────────┘     └────────┬────────┘
         │                       │                        │
         └───────────┬───────────┴────────────────────────┘
                     ▼
          ┌─────────────────────┐
          │   Scoring Engine    │
          │  Commitment + Pain  │
          │  = Opportunity      │
          └──────────┬──────────┘
                     ▼
          ┌─────────────────────┐
          │  Team Resolution    │
          │  ENS · Farcaster    │
          │  GitHub · Twitter   │
          └──────────┬──────────┘
                     ▼
          ┌─────────────────────┐
          │  Claude Outreach    │
          │  Personalized DMs   │
          └─────────────────────┘
```

### Scoring Criteria

**🟢 Commitment Signals (team is invested):**
- Team/founder wallets NOT selling their allocation
- GitHub commits in the last 30 days
- Smart contracts being deployed/upgraded
- Protocol treasury holds >$50K
- DAO governance active (Snapshot votes)

**🔴 Pain Signals (token underperforming):**
- Token price down >40% from 90-day high
- TVL flat or declining over 60 days
- Trading volume dropped >50% from 90-day average
- Holder count stagnant

### Grading

| Grade | Score | Meaning |
|-------|-------|---------|
| 🔥 HOT | 75+ | High commitment + high pain — ideal client |
| 🟡 WARM | 55-74 | Promising, worth pursuing |
| 🔵 QUALIFIED | 35-54 | Potential but needs more signals |
| ⚪ COLD | <35 | Not a fit right now |

---

## Quick Start

### 1. Clone & Install

```bash
cd celvios-token-scanner
pip install -r requirements.txt
```

### 2. Configure Environment

```bash
cp .env.example .env
# Edit .env with your API keys
```

### 3. Run

```bash
python app.py
```

Open **http://localhost:5001** in your browser.

### 4. Run Your First Scan

Click **⚡ Run Full Scan** on the dashboard. The scanner will:
1. Fetch ~3000+ protocols from DeFiLlama (filtered to ~500-800)
2. Gather token price + volume from DexScreener
3. Check GitHub development activity
4. Analyze Snapshot governance
5. Score all protocols
6. Resolve team identities for top leads
7. Generate outreach messages via Claude

---

## API Keys

### Free APIs (no key required)

| API | Used For | Rate Limit |
|-----|----------|------------|
| DeFiLlama | TVL, protocol data, price history | Unlimited (be respectful) |
| DexScreener | Token price, volume, liquidity | 300 req/min |
| Snapshot | DAO governance activity | Unlimited |

### Keys Required

| API | Used For | Free Tier | Get Key |
|-----|----------|-----------|---------|
| GitHub | Dev activity | 60 req/hr (5000 with token) | [github.com/settings/tokens](https://github.com/settings/tokens) |
| Alchemy | ENS + wallet analysis | Yes | [alchemy.com](https://www.alchemy.com/) |
| Neynar | Farcaster identity | Yes | [neynar.com](https://neynar.com/) |
| Anthropic | Outreach generation | Pay-per-use | [console.anthropic.com](https://console.anthropic.com/) |
| Etherscan | Token holder analysis | 5 req/s | [etherscan.io/apis](https://etherscan.io/apis) |

### Estimated Monthly Cost (500 protocols/scan)

| Service | Usage | Cost |
|---------|-------|------|
| DeFiLlama | ~2000 req/scan | **$0** (free) |
| DexScreener | ~500 req/scan | **$0** (free) |
| Snapshot | ~500 req/scan | **$0** (free) |
| GitHub | ~1500 req/scan | **$0** (free with token) |
| Alchemy | ~200 req/scan | **$0** (free tier) |
| Neynar | ~100 req/scan | **$0** (free tier) |
| Anthropic (Claude) | ~50 messages/scan | **~$0.50** |
| **Total** | | **~$0.50/scan** |

---

## Dashboard

### 4 Tabs

1. **Overview** — Stats, score distribution, category breakdown, recent discoveries
2. **Opportunities** — Filterable grid of all scored protocols with commitment/pain signals
3. **Outreach** — Generated messages with copy, status tracking, and notes
4. **Settings** — Scan filter configuration, scheduling, and scan logs

---

## Project Structure

```
celvios-token-scanner/
├── app.py                     # Flask app + all routes
├── config.py                  # Config, env vars, constants
├── database.py                # SQLite schema + init
├── models.py                  # SQLAlchemy ORM models
├── scan_engine.py             # Full scan orchestrator
├── scanners/
│   ├── defillama_scanner.py   # TVL + protocol data
│   ├── dexscreener_scanner.py # Token price + volume
│   ├── github_scanner.py      # Development activity
│   ├── snapshot_scanner.py    # DAO governance activity
│   └── wallet_scanner.py      # Team wallet sell pressure
├── resolvers/
│   ├── team_resolver.py       # Identity resolution orchestrator
│   ├── ens_resolver.py        # Wallet → ENS
│   ├── farcaster_resolver.py  # Wallet → Farcaster
│   └── github_resolver.py     # Protocol → GitHub team
├── scoring/
│   ├── commitment_scorer.py   # Team commitment (0-100)
│   ├── pain_scorer.py         # Token pain level (0-100)
│   └── opportunity_scorer.py  # Combined opportunity score
├── outreach/
│   ├── pitch_generator.py     # Claude-powered outreach
│   └── templates.py           # Base outreach templates
├── templates/
│   └── dashboard.html         # Dark theme dashboard
├── logs/
├── requirements.txt
├── .env.example
└── README.md
```

---

## Tech Stack

- **Python 3.11+** with async/await
- **Flask** + Jinja2 for the dashboard
- **SQLite** + SQLAlchemy ORM
- **httpx** for async HTTP calls
- **APScheduler** for automated scans
- **Anthropic Claude** (claude-sonnet-4-20250514) for outreach generation
