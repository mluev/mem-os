export type Theme = "light" | "dark";

const KEY = "memkit.theme";

export function savedTheme(): Theme {
  return localStorage.getItem(KEY) === "light" ? "light" : "dark";
}

export function rememberTheme(theme: Theme): void {
  localStorage.setItem(KEY, theme);
}
