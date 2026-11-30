/**
 * Theme Context
 *
 * Provides dark/light mode theming with localStorage persistence.
 */

import { createContext, useContext, useState, useEffect } from 'react';

const ThemeContext = createContext(null);

// Storage can throw (private browsing, blocked site data), so the theme
// preference is best-effort: the page must render either way.
function readSavedTheme() {
  try {
    return window.localStorage.getItem('theme');
  } catch {
    return null;
  }
}

function saveTheme(theme) {
  try {
    window.localStorage.setItem('theme', theme);
  } catch {
    // Not persisted; the toggle still works for this visit
  }
}

export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => {
    const saved = readSavedTheme();
    if (saved === 'light' || saved === 'dark') return saved;
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });

  useEffect(() => {
    saveTheme(theme);
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const toggleTheme = () => {
    setTheme(prev => prev === 'light' ? 'dark' : 'light');
  };

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components -- the hook belongs with its provider
export function useTheme() {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
}
