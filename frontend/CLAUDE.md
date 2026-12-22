# Frontend

The public feed: a single page that lists ads with filters and infinite scroll. The interface is in Russian and English.

**Stack:** React 19 and Vite, in plain JavaScript (`.jsx`, no TypeScript). No router, state library or CSS framework. Tests use Vitest and Testing Library.

## Where things are
| path | what |
|------|------|
| `src/App.jsx` | the page: filters, loading, infinite scroll |
| `src/TelegramPost.jsx` | one ad: the embedded Telegram widget, categories, replies |
| `src/useTheme.js`, `src/ThemeToggle.jsx` | light/dark theme, remembered in localStorage |
| `src/i18n.js`, `src/useLanguage.js`, `src/LanguageToggle.jsx` | every interface text in both languages; the choice is remembered in localStorage |
| `src/services/api.js` | every backend call |
| `src/index.css` | all styles; colours are CSS variables per theme |

## Commands (from the repo root)
`make up-frontend` (dev server with hot reload on http://localhost:3000) · `make test-frontend` · `make lint-frontend` · `make lock-frontend P="-D pkg@version"` (add a package)

## Good to know
- Category names are ids: filter and compare by the Russian name, and show it through `categoryName`.
- An ad is Telegram's iframe, so its text can't be translated in place: the card's Translate button requests a translation and opens it above.
- The dev server proxies `/api` to the backend container. In production the ingress routes `/api`, and nginx serves the static build.
- `VITE_API_URL` (default `/api`) and `VITE_BOT_USERNAME` are read at **build** time.
- Re-injecting the Telegram widget reloads its iframe, so keep posts mounted: give list items stable keys.
- jsdom has no `matchMedia` or `IntersectionObserver`; both are stubbed in `src/test/setup.js`.
