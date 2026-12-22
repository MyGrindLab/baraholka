import { useState, useEffect, useCallback, useRef } from 'react'
import TelegramPost from './TelegramPost'
import ThemeToggle from './ThemeToggle'
import LanguageToggle from './LanguageToggle'
import { TEXTS } from './i18n'
import { useLanguage } from './useLanguage'
import { useTheme } from './useTheme'
import api from './services/api'

const PAGE_SIZE = 21
const SEARCH_DEBOUNCE_MS = 300

function App() {
  const [items, setItems] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadingMore, setLoadingMore] = useState(false)
  const [error, setError] = useState(null)
  const [page, setPage] = useState(1)
  const [hasMore, setHasMore] = useState(true)
  const [categories, setCategories] = useState({})
  // English display names, keyed by the original name that filters use
  const [categoryNames, setCategoryNames] = useState({})
  const [channels, setChannels] = useState([])
  // What is typed in the search box; filters.search follows it after a pause
  const [searchText, setSearchText] = useState('')
  const [filters, setFilters] = useState({
    search: '',
    category: '',
    subcategory: '',
    dateFrom: '',
    dateTo: '',
    channel: 'all'
  })

  const sentinelRef = useRef(null)
  const requestRef = useRef(null)
  const botConfig = api.getBotConfig()
  const { theme, toggleTheme } = useTheme()
  const { language, toggleLanguage } = useLanguage()
  const t = TEXTS[language]
  const categoryName = (name) => (language === 'en' && categoryNames[name]) || name

  // Load categories and channels on mount
  useEffect(() => {
    const loadInitialData = async () => {
      try {
        const [categoriesData, channelsData] = await Promise.all([
          api.getCategories(),
          api.getChannels()
        ])
        setCategories(categoriesData)
        setChannels(channelsData)
      } catch (err) {
        console.error('Error loading initial data:', err)
      }
    }
    loadInitialData()

    // Separate, so that a failure only leaves the original names on screen
    api.getCategoryNames()
      .then(setCategoryNames)
      .catch((err) => console.error('Error loading category names:', err))
  }, [])

  // Starting a request cancels the previous one, so a slow, outdated response
  // can never overwrite the results of a newer one.
  const fetchPage = useCallback(async (targetPage) => {
    requestRef.current?.abort()
    const controller = new AbortController()
    requestRef.current = controller

    const isFirstPage = targetPage === 1
    setLoading(isFirstPage)
    setLoadingMore(!isFirstPage)
    setError(null)

    try {
      const data = await api.getItems(
        {
          page: targetPage,
          page_size: PAGE_SIZE,
          channel: filters.channel,
          search: filters.search,
          category: filters.category,
          subcategory: filters.subcategory,
          date_from: filters.dateFrom,
          date_to: filters.dateTo
        },
        { signal: controller.signal }
      )
      if (controller.signal.aborted) return

      setItems(prev => (isFirstPage ? data.items : [...prev, ...data.items]))
      setPage(targetPage)
      setHasMore(targetPage < data.total_pages)
    } catch (err) {
      if (controller.signal.aborted) return
      setError(err.message)
      console.error('Error fetching items:', err)
    }

    setLoading(false)
    setLoadingMore(false)
  }, [filters])

  // Load the first page on mount and whenever the filters change
  useEffect(() => {
    setItems([])
    setHasMore(true)
    fetchPage(1)

    return () => requestRef.current?.abort()
  }, [fetchPage])

  // Apply the search text once typing stops
  useEffect(() => {
    const timer = setTimeout(() => {
      setFilters(prev => (prev.search === searchText ? prev : { ...prev, search: searchText }))
    }, SEARCH_DEBOUNCE_MS)

    return () => clearTimeout(timer)
  }, [searchText])

  // Intersection Observer для автоматической подгрузки при скролле
  useEffect(() => {
    if (!sentinelRef.current) return

    const observer = new IntersectionObserver(
      (entries) => {
        const entry = entries[0]
        if (entry.isIntersecting && hasMore && !loadingMore && !loading) {
          fetchPage(page + 1)
        }
      },
      {
        root: null,
        rootMargin: '200px',
        threshold: 0
      }
    )

    observer.observe(sentinelRef.current)

    return () => observer.disconnect()
  }, [hasMore, loadingMore, loading, page, fetchPage])

  const handleFilterChange = (key, value) => {
    setFilters(prev => {
      const newFilters = { ...prev, [key]: value }
      // Reset subcategory when category changes
      if (key === 'category') {
        newFilters.subcategory = ''
      }
      return newFilters
    })
  }

  const availableSubcategories = filters.category
    ? (categories[filters.category] || [])
    : []

  const handleResetFilters = () => {
    setSearchText('')
    setFilters({
      search: '',
      category: '',
      subcategory: '',
      dateFrom: '',
      dateTo: '',
      channel: 'all'
    })
  }

  const currentChannel = channels.find(ch => ch.name === filters.channel)
  const pageTitle = filters.channel === 'all'
    ? t.title
    : (currentChannel?.name || t.title)
  const pageDescription = filters.channel === 'all'
    ? t.description
    : t.channelDescription(currentChannel?.name || '')

  return (
    <>
      <header className="header">
        <div className="container">
          <div className="header-content">
            <div>
              <h1>🛍️ {pageTitle}</h1>
              <p>{pageDescription}</p>
            </div>
            <div className="header-actions">
              <a
                href={`https://t.me/${botConfig.username}`}
                target="_blank"
                rel="noopener noreferrer"
                className="subscribe-btn"
              >
                🔔 {t.subscribe}
              </a>
              <LanguageToggle language={language} onToggle={toggleLanguage} />
              <ThemeToggle theme={theme} onToggle={toggleTheme} language={language} />
            </div>
          </div>
        </div>
      </header>

      <div className="container">
        <div className="filters">
          <div className="filters-header">
            <div className="filters-title">
              🔍 {t.filters}
            </div>
            <button className="filters-reset" onClick={handleResetFilters}>
              ✕ {t.reset}
            </button>
          </div>
          <div className="filter-row">
            <div className="filter-group">
              <label htmlFor="channel">📡 {t.channel}</label>
              <select
                id="channel"
                value={filters.channel}
                onChange={(e) => handleFilterChange('channel', e.target.value)}
              >
                <option value="all">{t.allChannels}</option>
                {channels.map((channel) => (
                  <option key={channel.name} value={channel.name}>
                    {channel.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="search">🔎 {t.search}</label>
              <input
                id="search"
                type="text"
                placeholder={t.searchPlaceholder}
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
              />
            </div>
          </div>

          <div className="filter-row">
            <div className="filter-group">
              <label htmlFor="category">📁 {t.category}</label>
              <select
                id="category"
                value={filters.category}
                onChange={(e) => handleFilterChange('category', e.target.value)}
              >
                <option value="">{t.allCategories}</option>
                {Object.keys(categories).map((category) => (
                  <option key={category} value={category}>
                    {categoryName(category)}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="subcategory">📂 {t.subcategory}</label>
              <select
                id="subcategory"
                value={filters.subcategory}
                onChange={(e) => handleFilterChange('subcategory', e.target.value)}
                disabled={!filters.category}
              >
                <option value="">{t.allSubcategories}</option>
                {availableSubcategories.map((subcategory) => (
                  <option key={subcategory} value={subcategory}>
                    {categoryName(subcategory)}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="dateFrom">📅 {t.dateFrom}</label>
              <input
                id="dateFrom"
                type="date"
                value={filters.dateFrom}
                onChange={(e) => handleFilterChange('dateFrom', e.target.value)}
              />
            </div>

            <div className="filter-group">
              <label htmlFor="dateTo">📅 {t.dateTo}</label>
              <input
                id="dateTo"
                type="date"
                value={filters.dateTo}
                onChange={(e) => handleFilterChange('dateTo', e.target.value)}
              />
            </div>
          </div>
        </div>

        {loading && <div className="loading">{t.loading}</div>}

        {error && (
          <div className="error">
            <strong>{t.error}</strong> {error}
          </div>
        )}

        {!loading && !error && items.length === 0 && (
          <div className="no-results">
            <h3>{t.nothingFound}</h3>
            <p>{t.nothingFoundHint}</p>
          </div>
        )}

        {!loading && items.length > 0 && (
          <>
            <div className="items-grid">
              {items.map((item) => (
                <TelegramPost
                  key={`${item.channel_name}-${item.message_id}`}
                  channel={item.channel_name}
                  messageId={item.message_id}
                  classifications={item.classifications}
                  hasReplies={item.is_has_replies}
                  theme={theme}
                  language={language}
                  textLanguage={item.text_language}
                  categoryName={categoryName}
                />
              ))}
            </div>

            {/* Sentinel для бесконечного скролла */}
            <div ref={sentinelRef} className="scroll-sentinel">
              {loadingMore && (
                <div className="loading">{t.loading}</div>
              )}
              {!hasMore && (
                <div className="all-loaded">
                  ✓ {t.allLoaded}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </>
  )
}

export default App
