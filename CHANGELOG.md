# Changelog

All notable changes to this project. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow [SemVer](https://semver.org/).

Every `/feature` and `/fix` run adds **one line** under `[Unreleased]` before the PR is opened — short, user-facing, and written for someone reading the release notes, not the diff. Implementation detail belongs in the PR's agent trace.

## [Unreleased]

### Added
- CI runs backend (ruff, pytest via uv) and frontend (ESLint, Vitest, build) checks on every push to a pull request, Dependabot's included
- Faster feed: MongoDB indexes are created at startup or with `make migrate`, each page takes a fixed number of queries, and replies are listed oldest first (KAN-63)
<!-- - New capability, one line, with the PR and Jira key: `Health endpoint at /healthz ([#12](...), PROJ-123)` -->
- Baraholka backend (FastAPI + Telethon + MongoDB) and frontend (React + Vite) moved into the monorepo, with Docker files under `infrastructure/backend/`
- `make up` now serves the UI on http://localhost:3000 with hot reload, and `make lint-frontend` / `make test-frontend` run ESLint and Vitest in Docker (KAN-59)
- Backend tests cover channels, message grouping, bot buttons and notification links, with no secrets or network needed (KAN-58)
- Dark theme: a header toggle switches the UI (and embedded Telegram posts) to dark; follows the OS setting until you choose, and remembers your choice (KAN-69)
- The bot stops sending notifications to users who blocked it, and resumes automatically if they message it again (KAN-70)
- README and CLAUDE.md files describe Baraholka instead of the template it was forked from (KAN-65)
- English version of the site and the bot: switch with the EN/RU button in the header or /language in the bot; new visitors start in their browser's or Telegram's language, existing bot users stay on Russian
- Russian ads are translated into English and English ads into Russian: a Translate button on a post shows the translation, bot notifications include it, and search and keywords find it; older ads are translated when somebody asks, up to 500 a day

### Changed
- Lint, type checks and tests must pass before a new version is built and deployed (KAN-60)
- Ad placeholders removed; posts now show in an even grid of equal-width cards (4 per row on wide screens, then 3, 2, 1), with cards in a row the same height
- Search waits until you stop typing instead of sending a request per keystroke, and outdated results never replace newer ones (KAN-66)
- Ads are classified with OpenAI's `gpt-6-luna`, because the previous model shuts down on 14 January 2027

### Security
- Dependencies with known vulnerabilities are updated in the backend and frontend, and deploy workflows run with read-only permissions by default

### Fixed
- The channel monitor closes its Telegram connection after every run instead of leaking one per run (KAN-61)
<!-- - The bug as the user experienced it, not the patch: `Login no longer crashes on an empty email ([#13](...), PROJ-124)` -->
- Bot: long Cyrillic keywords no longer break /keywords, and keyword alerts respect the selected channels, link to the right channel, match whole words and never repeat a category alert for the same ad (KAN-64)
- API only accepts known channels (404 otherwise), matches search text literally, and restricts CORS to `ALLOW_ORIGINS` in production (KAN-54)
- Ads no longer appear under a fake "categories" category, are no longer classified and notified twice, and ads that OpenAI fails to classify are retried for 24 hours instead of blocking or losing the batch (KAN-57)
- `make check` passes again: backend type errors fixed; bot commands no longer crash on edited messages or inaccessible notification messages
- The "По дату" filter includes the selected day, and both date filters use Dubai time (KAN-62)
- Bot: "Select all" in a category no longer switches off the subcategories that were already selected
- Links in the bot and the README point to the new address, baraholka.site
