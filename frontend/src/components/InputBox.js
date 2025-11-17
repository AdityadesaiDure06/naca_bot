import React, { useState } from "react";

const InputBox = ({
  userInput,
  onInputChange,
  onSend,
  onToggleAttachments,
  onReset,
  onVoiceInput,
  onCancel,
  onWebSearchToggle,
}) => {
  // Handle Enter key press
  const handleKeyDown = (event) => {
    if (event.key === "Enter" && userInput.trim()) {
      event.preventDefault();
      onSend();
      
// Delay to ensure DOM updates before scrolling
    }
  };
  const [isHighlighted, setIsHighlighted] = useState(false);
  const [webSearchActive, setWebSearchActive] = useState(false);
  const toggleWebSearch = () => {
    setWebSearchActive(prev => !prev);
  };
  const handleWebSearchClick = () => {
    const newFlag = !webSearchActive;
    setWebSearchActive(newFlag);
    onWebSearchToggle(newFlag ? 'Y' : 'N');
  };
  // Handle voice input and auto-send
  const handleVoiceInput = async () => {
    await onVoiceInput(); // Capture voice input
    if (userInput.trim()) {
      onSend();
    }
  };

  // Trigger send only if input is non-empty
  const handleSend = () => {
    if (userInput.trim()) {
      onSend();
      setTimeout(() => {

        const chatContainer = document.querySelector(".conversation-container");

        if (chatContainer) {

          chatContainer.scrollTop = chatContainer.scrollHeight;

        }

      }, 100); 
    }
  };

  return (
    <div className="input-container">
       
      { <button
        id="attachment-button"
        onClick={onToggleAttachments}
        title="Add Attachment"
      >
        <span className="material-icons">attach_file</span>
      </button> }

      {/* Input Box */}
      <input
        type="text"
        className="input-box"
        placeholder="Ask your question here..."
        value={userInput}
        onChange={(e) => onInputChange(e.target.value)}
        onKeyDown={handleKeyDown} // Handle Enter key press
      />

      {/* Microphone Button */}
      <button
        className="microphone-button"
        title="Start Voice Input"
        onClick={handleVoiceInput}
      >
        <span className="material-icons">mic</span>
      </button>

      {/* Send Button */}
      <button
        id="submit-button"
        className="microphone-button"
        onClick={handleSend} // Ensure non-empty input before sending
        title="Send Message"
      >
        <span className="material-icons">send</span>
      </button>

      {/* Cancel Button */}
      <button
        id="cancel-button"
        className="microphone-button"
        onClick={onCancel}
        title="Cancel Request"
      >
        <span className="material-icons">cancel</span>
      </button>
  {/* 🌐 Web Search Button */}
  <button
        id="web-search-button"
        className={`web-search-button ${webSearchActive ? 'web-search-active' : ''}`}
        onClick={handleWebSearchClick}
        title="Web Search"
      >
        <span className="material-icons">public</span>
      </button>
      {/* Reset Button */}
      <button
        id="reset-button"
        className="microphone-button"
        onClick={onReset}
        title="Reset Screen"
      >
        <span className="material-icons">restart_alt</span>
      </button>
    </div>
  );
};

export default InputBox;
