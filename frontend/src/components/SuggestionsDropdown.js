import React from 'react';

const SuggestionsDropdown = ({ suggestions, onSelect, isActive }) => {
  if (!suggestions || suggestions.length === 0) return null; // Hide if no suggestions

  return (
    <ul
      className={`suggestions-dropdown ${isActive ? 'active' : ''}`} // Add the 'active' class based on isActive prop
    >
      {suggestions.map((suggestion, index) => (
        <li
          key={index}
          onClick={() => onSelect(suggestion)}
          className="suggestion-item"
        >
          {suggestion}
        </li>
      ))}
    </ul>
  );
};

export default SuggestionsDropdown;
