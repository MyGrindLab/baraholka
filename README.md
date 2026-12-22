# Baraholka

One feed for Dubai's Telegram flea markets: [baraholka.site](https://baraholka.site).

Baraholka watches several Telegram channels, sorts every ad into categories with an OpenAI model, and shows the result in a searchable web feed. A Telegram bot notifies people about new ads that match the categories or keywords they follow.

```
Telegram channels ──> monitor (Telethon) ──> OpenAI classification ──> MongoDB
                                                      │                   │
                              Telegram bot <── notifications       FastAPI /api ──> React feed
```

## Run it locally

You need Docker and `make`, nothing else.

1. `cp infrastructure/backend/.env.example infrastructure/backend/.env` and fill it in. The variables are explained in [backend/CLAUDE.md](backend/CLAUDE.md).
2. `make up` starts MongoDB, the backend and the frontend.
3. Register the channels to watch, once per database: `make sh-backend`, then `uv run python -m src.scripts.add_channel`.

| what | where |
|------|-------|
| Web feed | http://localhost:3000 |
| API | http://localhost:8000/api (docs at http://localhost:8000/docs) |
| mongo-express | http://localhost:8081 |

`make down` stops the app and keeps the data. `make clean` also **deletes the local database**.

## Develop

Every build, test and lint runs in a container through the `Makefile`; `make help` lists all targets.

```
make check          # lint + tests: must be green before a PR
make test-backend   # one component (extra arguments: A="-k keyword")
make fmt            # format the backend
```

The tests need no secrets, network or database. Work on a branch, add a line to `CHANGELOG.md`, and open a PR against `master`.

## Operate

**Telegram session.** The monitor reads channels as a Telegram user. To log in and generate `SESSION_STRING`, set `API_ID` and `API_HASH`, run `make sh-backend`, then `uv run python -m src.scripts.init_session`, and put the printed value in `.env`. It gives full access to that account, so treat it as a password.

**Channels.** The watched channels live in the `channels` collection. To add one, append it to `CHANNELS_LIST` in `backend/src/scripts/add_channel.py` and run the script as in step 3 above. Running it again is safe.

**Bot webhook.** Telegram delivers bot updates to `POST /api/telegram-webhook`. The app doesn't register the webhook itself, so do it once per bot, and again if the domain changes:

```
curl "https://api.telegram.org/bot<TELEGRAM_BOT_TOKEN>/setWebhook?url=https://<domain>/api/telegram-webhook"
```

**Deploy.** A push to `master` that touches a component builds its image, pushes it to GHCR (`ghcr.io/mygrindlab/baraholka-backend`, `ghcr.io/mygrindlab/baraholka-frontend`) and writes the new tag to `apps/baraholka/kustomization.yaml` in `MyGrindLab/argo-cd`, which Argo CD deploys. To roll back, revert that commit in `argo-cd`.

## Repo layout

| path | contents |
|------|----------|
| `frontend/` | React feed ([details](frontend/CLAUDE.md)) |
| `backend/` | API, channel monitor and Telegram bot ([details](backend/CLAUDE.md)) |
| `infrastructure/` | Dockerfiles and docker-compose files |
| `.github/workflows/` | CI, image builds and deploys, Claude PR review |
| `.claude/` | Claude Code agents and skills, such as `/feature` and `/fix` |
