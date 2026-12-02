import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ThemeToggle from './ThemeToggle'

describe('ThemeToggle', () => {
  it('in light mode: not pressed, shows the moon', () => {
    render(<ThemeToggle theme="light" onToggle={() => {}} />)
    const btn = screen.getByRole('button', { name: 'Переключить тему' })
    expect(btn).toHaveAttribute('aria-pressed', 'false')
    expect(btn).toHaveTextContent('🌙')
  })

  it('in dark mode: pressed, shows the sun', () => {
    render(<ThemeToggle theme="dark" onToggle={() => {}} />)
    const btn = screen.getByRole('button', { name: 'Переключить тему' })
    expect(btn).toHaveAttribute('aria-pressed', 'true')
    expect(btn).toHaveTextContent('☀️')
  })

  it('calls onToggle on click', async () => {
    const onToggle = vi.fn()
    render(<ThemeToggle theme="light" onToggle={onToggle} />)
    await userEvent.setup().click(screen.getByRole('button', { name: 'Переключить тему' }))
    expect(onToggle).toHaveBeenCalledTimes(1)
  })
})
