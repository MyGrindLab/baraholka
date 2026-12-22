import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from './App'
import TelegramPost from './TelegramPost'
import api from './services/api'
import { TEXTS } from './i18n'
import { LANGUAGE_STORAGE_KEY } from './useLanguage'

vi.mock('./services/api', () => ({
  default: {
    getItems: vi.fn(),
    getCategories: vi.fn(),
    getCategoryNames: vi.fn(),
    getChannels: vi.fn(),
    getReplies: vi.fn(),
    translate: vi.fn(),
    getBotConfig: vi.fn(() => ({ username: 'testbot' }))
  }
}))

const item = {
  channel_name: 'chan_a',
  message_id: 1,
  text: 'Продам диван',
  text_language: 'ru',
  classifications: { Мебель: ['Диваны'] },
  is_has_replies: false
}

const setBrowserLanguages = (languages) =>
  vi.spyOn(window.navigator, 'languages', 'get').mockReturnValue(languages)

describe('localisation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getBotConfig.mockReturnValue({ username: 'testbot' })
    api.getCategories.mockResolvedValue({ Мебель: ['Диваны'] })
    api.getCategoryNames.mockResolvedValue({ Мебель: 'Furniture', Диваны: 'Sofas' })
    api.getChannels.mockResolvedValue([])
    api.translate.mockResolvedValue('Selling a sofa')
    api.getItems.mockResolvedValue({ items: [item], total_pages: 1 })
  })

  it('has the same texts in both languages', () => {
    expect(Object.keys(TEXTS.en).sort()).toEqual(Object.keys(TEXTS.ru).sort())
  })

  it.each([
    [['en-US'], 'Search filters'],
    [['en-US', 'ru'], 'Фильтры поиска'],
    [['uk-UA'], 'Фильтры поиска']
  ])('follows the browser languages %j', async (languages, text) => {
    setBrowserLanguages(languages)
    render(<App />)
    expect(await screen.findByText(new RegExp(text))).toBeInTheDocument()
  })

  it('switches to English, remembers it, and shows the translation on request without reloading', async () => {
    const user = userEvent.setup()
    const { container } = render(<App />)
    await screen.findByText('Мебель:')
    expect(screen.queryByText('Selling a sofa')).not.toBeInTheDocument()
    const widget = container.querySelector('.telegram-post-container script')
    const requests = api.getItems.mock.calls.length

    await user.click(screen.getByRole('button', { name: 'Switch to English' }))

    expect(screen.getByRole('heading', { name: /Baraholka Dubai/ })).toBeInTheDocument()
    expect(screen.getByText('Furniture:')).toBeInTheDocument()
    expect(api.translate).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: /Translate/ }))
    expect(await screen.findByText('Selling a sofa')).toBeInTheDocument()
    expect(api.translate).toHaveBeenCalledWith('chan_a', 1)
    expect(document.documentElement.lang).toBe('en')
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe('en')
    expect(container.querySelector('.telegram-post-container script')).toBe(widget)
    expect(api.getItems).toHaveBeenCalledTimes(requests)
  })

  it('hides the translation and shows it again without another request', async () => {
    const user = userEvent.setup()
    render(<TelegramPost channel="c" messageId={1} language="en" textLanguage="ru" />)
    await user.click(screen.getByRole('button', { name: /Translate/ }))
    await user.click(await screen.findByRole('button', { name: /Hide translation/ }))
    expect(screen.queryByText('Selling a sofa')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Translate/ }))
    expect(screen.getByText('Selling a sofa')).toBeInTheDocument()
    expect(api.translate).toHaveBeenCalledTimes(1)
  })

  it('says when translating failed and lets the visitor retry', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const user = userEvent.setup()
    api.translate.mockRejectedValueOnce(new Error('502'))
    render(<TelegramPost channel="c" messageId={1} language="en" textLanguage="ru" />)
    await user.click(screen.getByRole('button', { name: /Translate/ }))
    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't translate")
    await user.click(screen.getByRole('button', { name: /Translate/ }))
    expect(await screen.findByText('Selling a sofa')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('filters by the original category name in English', async () => {
    const user = userEvent.setup()
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'en')
    render(<App />)
    await screen.findByRole('option', { name: 'Furniture' })
    await user.selectOptions(screen.getByLabelText(/Category/), 'Furniture')
    expect(api.getItems).toHaveBeenLastCalledWith(
      expect.objectContaining({ category: 'Мебель' }),
      expect.anything()
    )
  })

  it('falls back to the original names when the English ones fail to load', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, 'en')
    api.getCategoryNames.mockRejectedValue(new Error('404'))
    render(<App />)
    expect(await screen.findByRole('option', { name: 'Мебель' })).toBeInTheDocument()
  })

  it('offers a Russian translation of an English ad', async () => {
    const user = userEvent.setup()
    api.translate.mockResolvedValue('Продам диван')
    render(<TelegramPost channel="c" messageId={1} language="ru" textLanguage="en" />)
    await user.click(screen.getByRole('button', { name: /Перевести/ }))
    expect(await screen.findByText('Продам диван')).toBeInTheDocument()
  })

  it('offers no translation for an ad that is already in English', () => {
    const { container } = render(<TelegramPost channel="c" messageId={1} language="en" textLanguage="en" />)
    expect(container.querySelector('.translation-toggle')).toBeNull()
    expect(screen.getByRole('link', { name: /Open in Telegram/ })).toBeInTheDocument()
  })
})
