import { useState, useEffect, useCallback, useRef } from 'react'
import TelegramPost from './TelegramPost'
import ThemeToggle from './ThemeToggle'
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
    ? 'Барахолка Дубая'
    : (currentChannel?.name || 'Барахолка')
  const pageDescription = filters.channel === 'all'
    ? 'объявления из всех Telegram каналов Дубая'
    : `Объявления из канала ${currentChannel?.name || ''}`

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
                🔔 Подписаться на уведомления
              </a>
              <ThemeToggle theme={theme} onToggle={toggleTheme} />
            </div>
          </div>
        </div>
      </header>

      <div className="container">
        <div className="filters">
          <div className="filters-header">
            <div className="filters-title">
              🔍 Фильтры поиска
            </div>
            <button className="filters-reset" onClick={handleResetFilters}>
              ✕ Сбросить
            </button>
          </div>
          <div className="filter-row">
            <div className="filter-group">
              <label htmlFor="channel">📡 Канал</label>
              <select
                id="channel"
                value={filters.channel}
                onChange={(e) => handleFilterChange('channel', e.target.value)}
              >
                <option value="all">Все каналы</option>
                {channels.map((channel) => (
                  <option key={channel.name} value={channel.name}>
                    {channel.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="search">🔎 Поиск</label>
              <input
                id="search"
                type="text"
                placeholder="Поиск по тексту..."
                value={searchText}
                onChange={(e) => setSearchText(e.target.value)}
              />
            </div>
          </div>

          <div className="filter-row">
            <div className="filter-group">
              <label htmlFor="category">📁 Категория</label>
              <select
                id="category"
                value={filters.category}
                onChange={(e) => handleFilterChange('category', e.target.value)}
              >
                <option value="">Все категории</option>
                {Object.keys(categories).map((category) => (
                  <option key={category} value={category}>
                    {category}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="subcategory">📂 Подкатегория</label>
              <select
                id="subcategory"
                value={filters.subcategory}
                onChange={(e) => handleFilterChange('subcategory', e.target.value)}
                disabled={!filters.category}
              >
                <option value="">Все подкатегории</option>
                {availableSubcategories.map((subcategory) => (
                  <option key={subcategory} value={subcategory}>
                    {subcategory}
                  </option>
                ))}
              </select>
            </div>

            <div className="filter-group">
              <label htmlFor="dateFrom">📅 С даты</label>
              <input
                id="dateFrom"
                type="date"
                value={filters.dateFrom}
                onChange={(e) => handleFilterChange('dateFrom', e.target.value)}
              />
            </div>

            <div className="filter-group">
              <label htmlFor="dateTo">📅 По дату</label>
              <input
                id="dateTo"
                type="date"
                value={filters.dateTo}
                onChange={(e) => handleFilterChange('dateTo', e.target.value)}
              />
            </div>
          </div>
        </div>

        {loading && <div className="loading">Загрузка...</div>}

        {error && (
          <div className="error">
            <strong>Ошибка:</strong> {error}
          </div>
        )}

        {!loading && !error && items.length === 0 && (
          <div className="no-results">
            <h3>Ничего не найдено</h3>
            <p>Попробуйте изменить параметры поиска</p>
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
                />
              ))}
            </div>

            {/* Sentinel для бесконечного скролла */}
            <div ref={sentinelRef} className="scroll-sentinel">
              {loadingMore && (
                <div className="loading">Загрузка...</div>
              )}
              {!hasMore && (
                <div className="all-loaded">
                  ✓ Все посты загружены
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
