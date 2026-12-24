/** Light or dark appearance. index.html applies the saved choice before the first paint. */
export type Theme = 'light' | 'dark';

export const THEME_STORAGE_KEY = 'riscv-sim.theme';

export function currentTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export function applyTheme(theme: Theme): void {
  document.documentElement.dataset.theme = theme;
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // The choice still applies to this visit when storage is blocked.
  }
}
