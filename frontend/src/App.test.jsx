import { describe, it, expect, vi, beforeEach } from 'vitest'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import api from './services/api'
import { THEME_STORAGE_KEY } from './useTheme'

vi.mock('./services/api', () => ({
  default: {
    getItems: vi.fn(),
    getCategories: vi.fn(),
    getCategoryNames: vi.fn(),
    getChannels: vi.fn(),
    getReplies: vi.fn(),
    getBotConfig: vi.fn(() => ({ username: 'testbot' }))
  }
}))

vi.mock('./TelegramPost', () => ({
  default: ({ channel, messageId, theme }) => (
    <div data-testid="post" data-theme={theme}>{`${channel}/${messageId}`}</div>
  )
}))

const items = [
  { channel_name: 'chan_a', message_id: 1, classifications: {}, is_has_replies: false },
  { channel_name: 'chan_a', message_id: 2, classifications: {}, is_has_replies: false },
  { channel_name: 'chan_b', message_id: 3, classifications: {}, is_has_replies: true }
]

const REQUEST_OPTIONS = { signal: expect.any(AbortSignal) }

const post = (id) => ({ channel_name: 'chan_a', message_id: id, classifications: {}, is_has_replies: false })
const postTexts = () => screen.queryAllByTestId('post').map((p) => p.textContent)

const deferred = () => {
  let resolve
  const promise = new Promise((r) => { resolve = r })
  return { promise, resolve }
}

describe('App', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getBotConfig.mockReturnValue({ username: 'testbot' })
    api.getCategories.mockResolvedValue({ Электроника: ['Телефоны'], Мебель: ['Диваны'] })
    api.getCategoryNames.mockResolvedValue({})
    api.getChannels.mockResolvedValue([{ name: 'chan_a' }, { name: 'chan_b' }])
    api.getItems.mockResolvedValue({ items, total_pages: 1 })
  })

  it('renders one post per item and the bot link', async () => {
    render(<App />)
    const posts = await screen.findAllByTestId('post')
    expect(posts.map((p) => p.textContent)).toEqual(['chan_a/1', 'chan_a/2', 'chan_b/3'])
    expect(screen.getByRole('link', { name: /Подписаться на уведомления/ })).toHaveAttribute(
      'href',
      'https://t.me/testbot'
    )
    expect(api.getItems).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, page_size: 21, channel: 'all' }), REQUEST_OPTIONS
    )
  })

  it('shows the error state when fetching fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.getItems.mockRejectedValue(new Error('HTTP error! status: 500'))
    render(<App />)
    expect(await screen.findByText(/HTTP error! status: 500/)).toBeInTheDocument()
    expect(screen.getByText('Ошибка:')).toBeInTheDocument()
    expect(screen.queryByText('Ничего не найдено')).not.toBeInTheDocument()
    expect(screen.queryAllByTestId('post')).toHaveLength(0)
  })

  it('shows the empty state when there are no items', async () => {
    api.getItems.mockResolvedValue({ items: [], total_pages: 0 })
    render(<App />)
    expect(await screen.findByText('Ничего не найдено')).toBeInTheDocument()
    expect(screen.getByText('Попробуйте изменить параметры поиска')).toBeInTheDocument()
  })

  it('category change resets subcategory and refetches with new params', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findAllByTestId('post')
    const category = screen.getByLabelText(/Категория/)
    const subcategory = screen.getByLabelText(/Подкатегория/)
    expect(subcategory).toBeDisabled()

    await screen.findByRole('option', { name: 'Электроника' })
    await user.selectOptions(category, 'Электроника')
    await screen.findByRole('option', { name: 'Телефоны' })
    await user.selectOptions(subcategory, 'Телефоны')
    await waitFor(() =>
      expect(api.getItems).toHaveBeenLastCalledWith(
        expect.objectContaining({ category: 'Электроника', subcategory: 'Телефоны' }), REQUEST_OPTIONS
      )
    )

    await user.selectOptions(category, 'Мебель')
    await waitFor(() =>
      expect(api.getItems).toHaveBeenLastCalledWith(
        expect.objectContaining({ category: 'Мебель', subcategory: '', page: 1 }), REQUEST_OPTIONS
      )
    )
    expect(subcategory).toHaveValue('')
  })

  it('reset button restores default filters and refetches', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findAllByTestId('post')
    await screen.findByRole('option', { name: 'Мебель' })
    await user.selectOptions(screen.getByLabelText(/Категория/), 'Мебель')
    await waitFor(() =>
      expect(api.getItems).toHaveBeenLastCalledWith(expect.objectContaining({ category: 'Мебель' }), REQUEST_OPTIONS)
    )
    await user.click(screen.getByRole('button', { name: /Сбросить/ }))
    await waitFor(() =>
      expect(api.getItems).toHaveBeenLastCalledWith(
        expect.objectContaining({ category: '', channel: 'all', search: '' }), REQUEST_OPTIONS
      )
    )
  })

  it('renders the theme toggle in the header', async () => {
    render(<App />)
    await screen.findAllByTestId('post')
    const btn = screen.getByRole('button', { name: 'Переключить тему' })
    expect(btn).toHaveAttribute('aria-pressed', 'false')
    expect(btn.closest('header')).not.toBeNull()
  })

  it('clicking the toggle flips data-theme, persists it and passes theme to posts', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findAllByTestId('post')
    expect(document.documentElement.dataset.theme).toBe('light')

    const btn = screen.getByRole('button', { name: 'Переключить тему' })
    await user.click(btn)
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('dark')
    expect(btn).toHaveAttribute('aria-pressed', 'true')
    screen.getAllByTestId('post').forEach((p) => expect(p).toHaveAttribute('data-theme', 'dark'))

    await user.click(btn)
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe('light')
  })

  it('starts dark when dark is stored', async () => {
    window.localStorage.setItem(THEME_STORAGE_KEY, 'dark')
    render(<App />)
    await screen.findAllByTestId('post')
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(screen.getByRole('button', { name: 'Переключить тему' })).toHaveAttribute('aria-pressed', 'true')
  })

  it('typing a word sends one request, after typing stops', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findAllByTestId('post')
    api.getItems.mockClear()

    await user.type(screen.getByLabelText(/Поиск/), 'iphone')
    expect(api.getItems).not.toHaveBeenCalled()

    await waitFor(() => expect(api.getItems).toHaveBeenCalled())
    await new Promise((r) => setTimeout(r, 400))
    expect(api.getItems).toHaveBeenCalledTimes(1)
    expect(api.getItems).toHaveBeenCalledWith(
      expect.objectContaining({ search: 'iphone', page: 1 }), REQUEST_OPTIONS
    )
  })

  it('reset clears the search box and drops a search that was not sent yet', async () => {
    const user = userEvent.setup()
    render(<App />)
    await screen.findAllByTestId('post')
    const search = screen.getByLabelText(/Поиск/)

    await user.type(search, 'abc')
    await user.click(screen.getByRole('button', { name: /Сбросить/ }))
    await new Promise((r) => setTimeout(r, 400))

    expect(search).toHaveValue('')
    expect(api.getItems.mock.calls.map(([params]) => params.search)).not.toContain('abc')
  })

  it('aborts an outdated request and ignores its late response', async () => {
    const user = userEvent.setup()
    const slow = deferred()
    api.getItems.mockReturnValueOnce(slow.promise)
    api.getItems.mockResolvedValue({ items: [post(2)], total_pages: 1 })
    render(<App />)
    await screen.findByRole('option', { name: 'chan_b' })

    await user.selectOptions(screen.getByLabelText(/Канал/), 'chan_b')
    await screen.findByText('chan_a/2')
    expect(api.getItems.mock.calls[0][1].signal.aborted).toBe(true)

    await act(async () => slow.resolve({ items: [post(1)], total_pages: 1 }))
    expect(postTexts()).toEqual(['chan_a/2'])
  })

  it('scrolling appends the next page without remounting rendered posts', async () => {
    const consoleError = vi.spyOn(console, 'error').mockImplementation(() => {})
    let scrollToEnd
    vi.stubGlobal('IntersectionObserver', class {
      constructor(callback) {
        scrollToEnd = () => callback([{ isIntersecting: true }])
      }
      observe() {}
      disconnect() {}
    })
    api.getItems.mockImplementation(async ({ page }) => ({ items: [post(page)], total_pages: 2 }))

    render(<App />)
    const firstPost = await screen.findByText('chan_a/1')
    // The observer is attached in an effect, which can run after the post appears
    await waitFor(() => expect(scrollToEnd).toBeDefined())
    await act(async () => scrollToEnd())

    expect(postTexts()).toEqual(['chan_a/1', 'chan_a/2'])
    expect(screen.getByText('chan_a/1')).toBe(firstPost)
    expect(api.getItems.mock.calls.map(([params]) => params.page)).toEqual([1, 2])

    await act(async () => scrollToEnd())
    expect(api.getItems).toHaveBeenCalledTimes(2)
    // React reports missing keys through console.error
    expect(consoleError).not.toHaveBeenCalled()
    consoleError.mockRestore()
    vi.unstubAllGlobals()
  })
})
