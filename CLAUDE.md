# Baraholka

A web feed of ads collected from Dubai's Telegram flea-market channels and classified with OpenAI, plus a Telegram bot that notifies subscribers. Product overview, local setup and operations: `README.md`.

> Keep this file SMALL — it loads on every message. Only facts true for the **whole** repo; per-package detail goes in that package's own `CLAUDE.md`, workflows in `.claude/skills/`, role knowledge in `.claude/agents/`.

## Repo layout — fixed
| path | what lives there | owner agent |
|------|------------------|-------------|
| `frontend/` | React 19 + Vite, plain JavaScript | `frontend-react` |
| `backend/` | Python 3.13, FastAPI + MongoDB: API, channel monitor, Telegram bot | `backend-python` |
| `infrastructure/` | docker-compose + Dockerfiles; each component runs separately | `devops` |
| `Makefile` | the one entry point for everything (root) | `devops` |
| `CHANGELOG.md` | one line per feature/fix, added before the PR | whoever runs the skill |

Each component's stack, structure and commands are in its own `CLAUDE.md` (`backend/CLAUDE.md`, `frontend/CLAUDE.md`), never here. `<...>` marks a value nobody has filled in yet: ask, don't guess.

## Conventions — Docker only
- **Nothing runs on the host.** Every build, test, lint, and migration goes through the root `Makefile`, which shells into containers. No local node/go/python toolchain is used — if a command isn't a make target, ask `devops` to add one.
- `make help` lists the interface · `make up` runs the stack · `make check` is the pre-PR gate (lint + test).
- `infrastructure/` and the `Makefile` are `devops`-owned — other agents request changes there, they don't edit them.
- Every feature/fix adds a `CHANGELOG.md` line and posts an agent trace to the PR — see `.claude/docs/run-report.md`.
- Never commit directly to `master` — always a PR.

## Agents (mixture of experts, in `.claude/agents/`)
- `architect` — designs and distributes work across the agents
- `backend-python` — backend logic (`backend-go` is unused here)
- `frontend-react` — frontend logic
- `qa-tester` — writes tests; reproduces & diagnoses bugs, then hands a report to an implementer (Playwright MCP for E2E)
- `devops` — `Makefile` + `infrastructure/`, CI/CD, k8s, Argo GitOps

## Workflows (`.claude/skills/`)
`/feature` and `/fix` accept a **Jira key** (reads the task via Jira MCP, writes status back) **or a free-text description**, and both end at: 100% green → PR + changelog line + agent trace. **They run unattended**: questions and judgment calls become Jira comments and the run continues under a stated assumption, rather than halting for input. Approval/merge is human-only.
- `/feature <task-number | description>` — **architect-led**: design → split → build → test. New behavior.
- `/fix <task-number | description>` — **qa-led**: reproduce → diagnose → hand the bug report to the implementer who patches it. Broken behavior.
- `/jira-task <description> [bug|story|task]` — one well-formed issue, after a duplicate check. Format: `.claude/docs/jira-task-format.md`.
- `/analyze-project [area | focus]` — read-only audit → verified findings → approved ones filed as issues.
- `/docs-update [page | topic]` — sync the managed Confluence page tree from the repo. Never overwrites human-owned pages.
- `/prod-check [journey | focus]` — read-only exploratory check of live prod via Playwright → confirmed bugs filed.

Jira and Confluence are **shared across repos** — this repo's project key, label, Confluence root page, and prod URL live in `.claude/docs/project.md`. Every issue gets the project label; every search is scoped by it.

## MCP servers (`.mcp.json`)
- **atlassian** — Jira/Confluence. Run `/mcp` once to authenticate (OAuth, no secrets in repo).
- **playwright** — browser automation for E2E checks.
