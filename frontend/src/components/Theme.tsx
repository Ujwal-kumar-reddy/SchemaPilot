import { Moon, Sun } from 'lucide-react'
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'

type Theme = 'light' | 'dark'
const storageKey = 'schemapilot.theme'
const colorPreference = '(prefers-color-scheme: dark)'
const ThemeContext = createContext<{ theme: Theme; toggle: () => void } | null>(null)

function readTheme(): Theme | null {
  try {
    const value = localStorage.getItem(storageKey)
    return value === 'light' || value === 'dark' ? value : null
  } catch {
    return null
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreference] = useState<Theme | null>(readTheme)
  const [systemTheme, setSystemTheme] = useState<Theme>(
    () => window.matchMedia(colorPreference).matches ? 'dark' : 'light',
  )
  const theme = preference ?? systemTheme

  useEffect(() => {
    const media = window.matchMedia(colorPreference)
    const update = (event: MediaQueryListEvent) => setSystemTheme(event.matches ? 'dark' : 'light')
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', theme === 'dark' ? '#141c16' : '#f6f8f3')
  }, [theme])

  function toggle() {
    const next = theme === 'light' ? 'dark' : 'light'
    setPreference(next)
    try {
      localStorage.setItem(storageKey, next)
    } catch {
      // The preference still applies for the current visit.
    }
  }

  return <ThemeContext.Provider value={{ theme, toggle }}>{children}</ThemeContext.Provider>
}

export function ThemeButton({ inSettings = false }: { inSettings?: boolean }) {
  const context = useContext(ThemeContext)
  if (!context) throw new Error('ThemeButton requires a ThemeProvider')
  const { theme, toggle } = context
  const target = theme === 'light' ? 'dark' : 'light'
  const label = inSettings ? `Use ${target} appearance` : `Switch to ${target} theme`

  return (
    <button className="icon-button" type="button" aria-label={label} title={label} onClick={toggle}>
      {theme === 'light' ? <Moon size={18} aria-hidden="true" /> : <Sun size={18} aria-hidden="true" />}
    </button>
  )
}
