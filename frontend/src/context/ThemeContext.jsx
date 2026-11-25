import { createContext, useContext, useEffect, useState } from "react";

const ThemeContext = createContext(null);
const KEY = "intellidoc.theme";

function systemTheme() {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function ThemeProvider({ children }) {
  // "light" | "dark" | "system"
  const [preference, setPreference] = useState(() => localStorage.getItem(KEY) || "system");
  const [resolved, setResolved] = useState(() => (preference === "system" ? systemTheme() : preference));

  useEffect(() => {
    localStorage.setItem(KEY, preference);
    const apply = () => {
      const t = preference === "system" ? systemTheme() : preference;
      setResolved(t);
      document.documentElement.dataset.theme = t;
    };
    apply();
    if (preference !== "system") return undefined;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    mq.addEventListener("change", apply);
    return () => mq.removeEventListener("change", apply);
  }, [preference]);

  return <ThemeContext.Provider value={{ preference, setPreference, resolved }}>{children}</ThemeContext.Provider>;
}

export function useTheme() {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used inside <ThemeProvider>");
  return ctx;
}
