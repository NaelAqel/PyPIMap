export function authorOrFallback(value) {
  const placeholders = ["Your Name", "UNKNOWN", "Example Author"];
  return value && !placeholders.includes(value) ? value : "Not Available";
}

export function sourceUrlOrFallback(value) {
  return value ? value : "Source not available";
}
