function AutocompleteList({
  suggestions,
  onSelect,
  highlightedIndex,
  isLoading = false,
}) {
  if ((!suggestions || suggestions.length === 0) && !isLoading) return null;

  return (
    <ul className="absolute top-full left-0 right-0 mt-1 bg-surface border border-line rounded-lg shadow-lg overflow-hidden z-50 max-h-72 overflow-y-auto">
      {isLoading && (
        <li className="px-3 py-2 text-muted text-base">Searching...</li>
      )}
      {(suggestions || []).map((s, index) => (
        <li
          key={s.name}
          className={`px-3 py-2 text-text text-base cursor-pointer ${
            index === highlightedIndex ? "bg-surface-2" : "hover:bg-surface-2"
          }`}
          onMouseDown={(e) => {
            // mousedown before blur/outside handlers so click always selects
            e.preventDefault();
            onSelect(s.name, s.package_name);
          }}
        >
          {s.package_name}
        </li>
      ))}
    </ul>
  );
}

export default AutocompleteList;
