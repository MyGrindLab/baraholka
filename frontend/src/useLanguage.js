import { useCallback, useEffect, useState } from 'react'
import { TEXTS } from './i18n'

export const LANGUAGE_STORAGE_KEY = 'baraholka-language'

// Browser languages whose speakers most likely read Russian.
const RUSSIAN_SPEAKING = ['ru', 'uk', 'be', 'kk', 'ky', 'uz', 'tg', 'hy', 'az']

function readStoredLanguage() {
  try {
    const value = window.localStorage.getItem(LANGUAGE_STORAGE_KEY)
    return Object.hasOwn(TEXTS, value) ? value : null
  } catch {
    return null
  }
}

// Any Russian-speaking language in the browser's list counts, not only the first:
// many Russian speakers in Dubai keep their devices in English.
function getBrowserLanguage() {
  const languages = navigator.languages ?? []
  return languages.some((code) => RUSSIAN_SPEAKING.includes(code.toLowerCase().split('-')[0]))
    ? 'ru'
    : 'en'
}

/**
 * Interface language ('ru' | 'en') and a toggle.
 * Follows the browser until the visitor chooses; the choice is kept in localStorage.
 */
export function useLanguage() {
  const [language, setLanguage] = useState(() => readStoredLanguage() ?? getBrowserLanguage())

  useEffect(() => {
    document.documentElement.lang = language
  }, [language])

  const toggleLanguage = useCallback(() => {
    const next = language === 'ru' ? 'en' : 'ru'
    try {
      window.localStorage.setItem(LANGUAGE_STORAGE_KEY, next)
    } catch {
      // Storage blocked (private mode, quota): the choice just won't persist.
    }
    setLanguage(next)
  }, [language])

  return { language, toggleLanguage }
}
