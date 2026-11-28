try {
  const preference = localStorage.getItem("attic-theme");
  if (preference === "light" || preference === "dark") document.documentElement.dataset.theme = preference;
} catch {
  // The browser's color preference remains available without storage.
}
