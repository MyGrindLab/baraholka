function LanguageToggle({ language, onToggle }) {
  // Named in the language it switches to, for visitors who can't read the current one
  const label = language === 'ru' ? 'Switch to English' : 'Переключить на русский'

  return (
    <button
      className="theme-toggle language-toggle"
      type="button"
      lang={language === 'ru' ? 'en' : 'ru'}
      aria-label={label}
      title={label}
      onClick={onToggle}
    >
      <span aria-hidden="true">{language === 'ru' ? 'EN' : 'RU'}</span>
    </button>
  )
}

export default LanguageToggle
