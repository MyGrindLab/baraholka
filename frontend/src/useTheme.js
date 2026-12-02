import { useCallback, useEffect, useState } from 'react'

// Keep in sync with the inline bootstrap script in index.html.
export const THEME_STORAGE_KEY = 'baraholka-theme'

const DARK_QUERY = '(prefers-color-scheme: dark)'

const isTheme = (value) => value === 'light' || value === 'dark'

function readStoredTheme() {
  try {
    const value = window.localStorage.getItem(THEME_STORAGE_KEY)
    return isTheme(value) ? value : null
  } catch {
    return null
  }
}

function writeStoredTheme(theme) {
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme)
  } catch {
    // Storage blocked (private mode, quota): the choice just won't persist.
  }
}

function getDarkQuery() {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return null
  return window.matchMedia(DARK_QUERY)
}

function getSystemTheme() {
  return getDarkQuery()?.matches ? 'dark' : 'light'
}

function getInitialTheme() {
  const fromDom = document.documentElement.dataset.theme
  if (isTheme(fromDom)) return fromDom
  return readStoredTheme() ?? getSystemTheme()
}

/**
 * Current colour theme ('light' | 'dark') and a toggle.
 * An explicit choice is persisted to localStorage; until one is made the
 * theme follows the OS `prefers-color-scheme` setting live.
 */
export function useTheme() {
  const [theme, setTheme] = useState(getInitialTheme)
  const [hasStoredChoice, setHasStoredChoice] = useState(() => readStoredTheme() !== null)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  useEffect(() => {
    if (hasStoredChoice) return
    const query = getDarkQuery()
    if (!query) return

    const handleChange = (event) => setTheme(event.matches ? 'dark' : 'light')

    if (typeof query.addEventListener === 'function') {
      query.addEventListener('change', handleChange)
      return () => query.removeEventListener('change', handleChange)
    }
    // Safari < 14
    query.addListener?.(handleChange)
    return () => query.removeListener?.(handleChange)
  }, [hasStoredChoice])

  const toggleTheme = useCallback(() => {
    const next = theme === 'dark' ? 'light' : 'dark'
    document.documentElement.dataset.theme = next
    writeStoredTheme(next)
    setTheme(next)
    setHasStoredChoice(true)
  }, [theme])

  return { theme, toggleTheme }
}
