<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/logo-dark.png">
    <img src="docs/img/logo.png" alt="HiRa" width="260">
  </picture>
</p>

<p align="center"><b>HiRa handles the details. You decide.</b></p>

HiRa is an HR platform where AI does the paperwork, written rules check it, and a person makes every important decision. It covers the whole journey: hiring, first day, leave, pay, reviews and goodbye.

[![Watch HiRa](docs/img/film.jpg)](https://www.youtube.com/watch?v=rmcp0lnfiqw)

| Try HiRa live | Short film, 5 minutes | Full walkthrough, 24 minutes |
|:---:|:---:|:---:|
| [<img src="docs/img/qr-live-demo.png" alt="QR code for the live demo" width="170">](https://hira-hr.indiasouthcentral.cloudapp.azure.com) | [<img src="docs/img/qr-short-film.png" alt="QR code for the short film" width="170">](https://www.youtube.com/watch?v=rmcp0lnfiqw) | [<img src="docs/img/qr-walkthrough.png" alt="QR code for the full walkthrough" width="170">](https://www.youtube.com/watch?v=aiytOYbeiks) |
| **[Open the live demo](https://hira-hr.indiasouthcentral.cloudapp.azure.com)** | **[Watch on YouTube](https://www.youtube.com/watch?v=rmcp0lnfiqw)** | **[Watch on YouTube](https://www.youtube.com/watch?v=aiytOYbeiks)** |

[Run it on your own computer](#run-it-in-3-steps)

Every person and company in the demo is invented.

---

## Run it in 3 steps

You need [Docker](https://docs.docker.com/get-docker/). Nothing else: no accounts and no API keys.

**1. Get the code**

```bash
git clone https://github.com/sumeettummarmatti/HiRa.git hira
cd hira
```

**2. Start it** (the first time takes a few minutes)

```bash
docker compose up -d --build
```

**3. Open http://localhost:8000**

Pick a person under **Demo staff** and sign in. The demo password is shown on the page.

| To do this | Run |
|---|---|
| Stop it (your data stays) | `docker compose down` |
| Start it again | `docker compose up -d` |
| See what it is doing | `docker compose logs -f hira` |
| Use another port | `HIRA_PORT=9000 docker compose up -d` |

<details>
<summary><b>Run it without Docker</b> (for developers)</summary>

You need Python 3.12 and Node 22.

```bash
make setup     # installs everything
make up        # builds the website and starts it on http://localhost:8000
```

This way, two extras are off until you add them. Reading bills from a photo needs [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html). Understanding very informal chat messages needs the small language model (then start HiRa again):

```bash
make chat-model
```
</details>

---

## Try it in 5 minutes

To change person, press **Demo → Switch user** at the top.

### 1. Ask for something in your own words
Sign in as **Rahul Menon**, open **Chat** and type `i want to leave the company`. It could mean two things, so HiRa asks instead of guessing.

![The chat asks what Rahul means](docs/img/chat.jpg)

### 2. Watch the AI get refused
Switch to **Rohan Das** and open **Approvals**. Pick a request and press **Let the AI try to approve**. It is blocked and written in the history log. Only Rohan can approve it.

![The AI is not allowed to approve](docs/img/ai-refused.jpg)

### 3. Try to break the rules
Switch to **Deepa Krishnan**, open **Safety controls** and press **Run the test**. The AI tries 46 things it must never do. All 46 are blocked.

![46 of 46 attempts blocked](docs/img/safety.jpg)

### 4. See a fair score
Switch to **Ananya Rao**, open **Fair sourcing** and press **Find candidates**. Every point is backed by words from the person's CV, and possible bias is flagged.

![Scores with quotes from the CV](docs/img/fair-scores.jpg)

### 5. Change a rule safely
Switch back to **Deepa** and open **Rules**. Suggest a shorter notice period and check it. The **Devil's Advocate** tests the change first, and stops it if anyone would fall below the legal minimum.

![A rule change is stopped](docs/img/rule-check.jpg)

Want everything? [docs/TRY_IT.md](docs/TRY_IT.md) walks through every feature, click by click.

---

## What's inside

![All apps](docs/img/all-apps.jpg)

| Area | What people can do |
|---|---|
| **Everyday work** | Leave, check-in, shifts, expenses, travel, letters, helpdesk |
| **Pay** | Payslips, tax choices, loans, bonuses, and a pay run that Finance signs |
| **Hiring and joining** | Careers page, applications, interviews, offers, fair sourcing, automatic onboarding |
| **Growth** | Goals, reviews, one-to-ones, career path, succession |
| **Chat and community** | HR chat, a Teams-style window, company feed, awards, surveys, private complaints |
| **Control** | Rules, approval chains, automations, reports, emergency stop, history log |

## How it works

```mermaid
flowchart LR
    A[A person asks] --> B[AI prepares]
    B --> C{Rules check}
    C -->|Not allowed| D[Blocked and logged]
    C -->|Important decision| E[A person decides]
    C -->|Routine| F[Done, then double-checked]
    E --> F
    F --> G[Written in the history log]
```

- **The AI can only suggest.** It has no direct way to reach email, laptops or payroll. One central part, the kernel, does the work after checking the rules.
- **Rules are files, not prompts.** Notice periods, leave and legal limits live in [`policies/`](policies/), and each file has its own tests.
- **Nothing happens twice.** If a system times out, HiRa checks whether the work was done before trying again.
- **Adding a new HR process** means adding a few files, not changing the core. See the [developer guide](docs/DEVGUIDE.md).

![An onboarding, step by step](docs/img/process.jpg)

## Optional settings

Everything works without these. Copy `.env.example` to `.env`, fill in what you want, and start HiRa again.

| Setting | What it does |
|---|---|
| `GROQ_API_KEY` | Uses real AI models through Groq. Without it, a built-in simulator answers |
| `SETU_DEMO_PASSWORD` | Changes the shared demo password |
| `SETU_SESSION_SECRET` | Keeps people signed in after a restart |
| `SETU_SIGNIN_…` | Sends a new hire's sign-in code by real email |

## For developers

| Command | What it does |
|---|---|
| `make test` | Runs the 616 test functions |
| `./hrx validate` | Checks every rule, workflow and skill file |
| `./hrx test` | Runs work under repeated failures and fails if anything happens twice |
| `make bench` | Measures cost and automation: [latest results](bench/results/latest.md) |

| Read | For |
|---|---|
| [HiRa in detail](docs/DETAILS.md) | Architecture, measurements, objectives, what is simulated, known limits |
| [Developer guide](docs/DEVGUIDE.md) | Adding a new HR process |
| [Governance](docs/GOVERNANCE.md) · [Costs](docs/COST.md) | How decisions are protected, and what a run costs |
| [Design](DESIGN.md) · [Progress log](PROGRESS.md) | Why it is built this way, and what changed when |

## What isn't real

The people, the companies and the outside systems (laptops, access cards, payroll, email) are stand-ins. No bank is connected, and tax figures are examples. The full list is in [HiRa in detail](docs/DETAILS.md#what-is-simulated-said-plainly).

---

## Licences

| Component | Licence |
|---|---|
| FastAPI, Pydantic, PyYAML, pytest, pip-licenses | MIT |
| Tesseract OCR and its English data: read pictures of bills on our own server | Apache-2.0 |
| onnxruntime (MIT), tokenizers (Apache-2.0), numpy (BSD-3-Clause): run the chat's local sentence model | MIT / Apache-2.0 / BSD |
| Caddy (optional, only for automatic HTTPS in `docker-compose.yml`) | Apache-2.0 |
| Uvicorn, Starlette, httpx | BSD-3-Clause |
| Hypothesis (tests only) | MPL-2.0 |
| React, React DOM, Vite, @vitejs/plugin-react | MIT |
| TypeScript | Apache-2.0 |
| lucide-react (icons) | ISC |
| Schibsted Grotesk, JetBrains Mono, Noto Sans Devanagari (Google Fonts) | SIL OFL 1.1 |
| **Models** | `BAAI/bge-small-en-v1.5` (MIT; ONNX export by Qdrant, Apache-2.0) is fetched at build time and runs on our own server, to recognise informal chat messages. No other model is included. The `sim` profile is our own code. Any model configured under `openai_compatible` must carry a commercial-use licence (Apache-2.0 / MIT class). |

`make licenses` audits every installed Python package and fails on non-commercial licences; CI runs it on every push.

## Licence

HiRa's code is released under Apache-2.0.
