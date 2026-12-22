import { TEXTS } from './i18n'

function ThemeToggle({ theme, onToggle, language = 'ru' }) {
  const t = TEXTS[language]
  const isDark = theme === 'dark'

  return (
    <button
      className="theme-toggle"
      type="button"
      aria-label={t.toggleTheme}
      aria-pressed={isDark}
      title={isDark ? t.lightTheme : t.darkTheme}
      onClick={onToggle}
    >
      <span aria-hidden="true">{isDark ? '☀️' : '🌙'}</span>
    </button>
  )
}

export default ThemeToggle
