// Runs before the first paint, so the page never flashes in the wrong theme.
try {
  const saved = localStorage.getItem("runproof-theme");
  if (saved === "light" || saved === "dark") document.documentElement.dataset.theme = saved;
} catch { /* storage can be blocked: the system theme is used */ }
