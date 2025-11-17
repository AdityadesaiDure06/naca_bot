
import { FaThumbsUp, FaThumbsDown, FaCopy,FaDownload } from "react-icons/fa";
import { imageUrl } from "../Images/imageUrl";
import { useEffect, useRef, useState } from "react";

const ConversationHistory = ({ conversation, onThumbsUp, onThumbsDown, onCopy  }) => {
  
  // ------------------------ updated by NK ----------------------------------------
  // Track feedback state: message_id → true/false (true means feedback given)
  const [feedbackGiven, setFeedbackGiven] = useState({});
 
  // Function to handle thumbs-up feedback
  const handleThumbsUp = (messageId) => {
    onThumbsUp(messageId);
    setFeedbackGiven((prev) => ({ ...prev, [messageId]: true })); // Disable feedback buttons
  };
  
  // Function to handle thumbs-down feedback
  const handleThumbsDown = (messageId) => {
    onThumbsDown(messageId);
    setFeedbackGiven((prev) => ({ ...prev, [messageId]: true })); // Disable feedback buttons
  };
 // ------------------------------------------------------------------------
	
  // State to track which message is expanded (if any)
  
  const chatEndRef = useRef(null);

useEffect(() => {

  chatEndRef.current?.scrollIntoView({ behavior: "smooth" });

}, [conversation]);
  const [expandedMessageIndex, setExpandedMessageIndex] = useState(null);  
  // State to track which message is being read by TTS
  const [readingMessageIndex, setReadingMessageIndex] = useState(null);

  const [statusMessage, setStatusMessage] = useState("Searching...");  // Track current status
  const [isProcessing, setIsProcessing] = useState(false);  // Track if processing is happening

	// Modal state for image preview
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [selectedImage, setSelectedImage] = useState("");

  // Function to handle Text-to-Speech
  const handleTTS = (text, index) => {
    if (!('speechSynthesis' in window)) {
      console.error("Speech synthesis not supported in this browser.");
      return;
    }
  
    // Stop speech if already speaking
    if (window.speechSynthesis.speaking || window.speechSynthesis.paused) {
      window.speechSynthesis.cancel();
      setReadingMessageIndex(null);
      return; // ✅ Exit without restarting
    }
  
    const utterance = new SpeechSynthesisUtterance(text);
  
    const setVoice = () => {
      const voices = window.speechSynthesis.getVoices();
      
      if (voices.length === 0) {
        console.warn("No voices available.");
        return;
      }
  
      // Prefer a female voice; fallback to the first available
      const preferredFemaleVoices = [

        "Google UK English Female",  // Chrome

        "Google US English",         // Chrome

        "Microsoft Zira",            // Edge (Default Female Voice)

        "Microsoft Zira Desktop"     // Older Edge versions

      ];

  

      // Find a preferred female voice

      const femaleVoice = voices.find(voice =>

        preferredFemaleVoices.some(name => voice.name.includes(name))

      );

  

      // Fallback to first available English voice if no match

      const englishVoice = voices.find(voice => voice.lang.startsWith("en"));

  

      utterance.voice = femaleVoice || englishVoice || voices[0]; // Ensure a voice is always selected

  

      // **Force the correct language to fix Edge accent issues**

      utterance.lang = "en-US"; // Standard American English

      if (femaleVoice) {

        utterance.lang = femaleVoice.lang; // Use the correct lang from the voice

      }
  
      window.speechSynthesis.speak(utterance);
      setReadingMessageIndex(index);
    };
  
    // Handle errors
    utterance.onerror = (e) => {
      setReadingMessageIndex(null);
      console.error('Speech synthesis error:', e);
    };
  
    utterance.onend = () => {
      setReadingMessageIndex(null); // Reset after speech ends
    };
  
    // Ensure voices are available
    if (window.speechSynthesis.getVoices().length > 0) {
      setVoice();
    } else {
      window.speechSynthesis.onvoiceschanged = () => {
        setVoice();
        window.speechSynthesis.onvoiceschanged = null; // Prevent multiple assignments
      };
    }
  };
  
  // Function to open image preview modal
  const openImagePreview = (imageSrc) => {
    setSelectedImage(imageSrc);
    setIsModalOpen(true);
  };

  // Function to close modal
  const closeModal = () => {
    setIsModalOpen(false);
    setSelectedImage("");
  };

  // Function to download image
  const downloadImage = () => {
    const link = document.createElement("a");
    link.href = selectedImage;
    link.download = "chart.png";
    link.click();
  };

  return (
    <div className="conversation-history" id="conversation-history">
    {conversation.map((item, index) => {
  const formattedMessage =
    item.user === "Bot" ? formatDynamicHighlights(item.message) : item.message;

  const MAX_MESSAGE_LENGTH = 150;
  const isExpanded = expandedMessageIndex === index;
  const messageText =
    formattedMessage.length > MAX_MESSAGE_LENGTH
      ? isExpanded
        ? formattedMessage
        : formattedMessage.slice(0, MAX_MESSAGE_LENGTH) + "..."
      : formattedMessage;

  const isSearchingMessage = formattedMessage === "Searching...";
  // ------------------ updated by NK ------------------------------------------------------
  const isFeedbackGiven = feedbackGiven[item.message_id] || false; // Check if feedback was given
  // ------------------------------------------------------------------------
  return (
    <div
      key={index} // Using message ID for unique identification of the whole message
      className={`message ${item.user === "User" ? "user-message" : "bot-message"}`}
      style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', marginBottom: '20px' }}
    >
      {/* Render mascot image for user or bot */}

      <img
  src={item.user === "User" ? imageUrl.userMoscot : imageUrl.botMoscot}
  alt={item.user === "User" ? "User Mascot" : "Bot Mascot"}
  className="mascot-image"
  style={item.user === "User" 
    ? { width: "40px", height: "40px", marginRight: "10px" } 
    : { width: "60px", height: "60px", marginRight: "15px" }
      } 
/>


      {/* Render the message content */}
      <div
        className={isSearchingMessage ? "blinking" : ""}
        dangerouslySetInnerHTML={{ __html: messageText }}
      />

      {/* Render the chart, if available */}
      {item.chartUrl && (
        <div className="chart-container" style={{ marginTop: '10px' }}>
          <img
            src={`data:image/png;base64,${item.chartUrl}`}
            alt="Generated Chart"
            className="chart"
            style={{ width: "100%", maxWidth: "300px", height: "auto" }}
            onClick={() => openImagePreview(`data:image/png;base64,${item.chartUrl}`)}
          />
        </div>
      )}

      {/* Render the thumbs-up/down icons and other actions */}
      {item.user === "Bot" && !item.chartUrl && (
        <div className="message-actions" style={{ marginTop: '10px', display: 'flex', alignItems: 'center' }}>
          <FaThumbsUp
            className= {`feedback-icon thumbs-up ${isFeedbackGiven ? "disabled" : ""}`} //"feedback-icon thumbs-up"
            onClick={() => !isFeedbackGiven && handleThumbsUp(item.message_id)} //onThumbsUp(item.message_id)}
            title="Good Response"
            style= {{ cursor: isFeedbackGiven ? "not-allowed" : "pointer", opacity: isFeedbackGiven ? 0.5 : 1 }}  //{{ marginRight: '10px', cursor: 'pointer' }}
          />
          <FaThumbsDown
            className= {`feedback-icon thumbs-down ${isFeedbackGiven ? "disabled" : ""}`}  // "feedback-icon thumbs-down"
            onClick={() => !isFeedbackGiven && handleThumbsDown(item.message_id)} //onThumbsDown(item.message_id)}
            title="Bad Response"
            style= {{ cursor: isFeedbackGiven ? "not-allowed" : "pointer", opacity: isFeedbackGiven ? 0.5 : 1 }} //{{ marginRight: '10px', cursor: 'pointer' }}
          />
          <FaCopy
            className="feedback-icon copy"
            onClick={() => onCopy(item.message)}
            title="Copy"
            style={{ marginRight: '10px', cursor: 'pointer' }}
          />
          <button
            onClick={() => handleTTS(item.message, index)}
            className="tts-button"
            style={{ cursor: 'pointer' }}
          >
            {readingMessageIndex === index ? "⏹️" : "🔊"}
          </button>
        </div>
      )}

      {/* Toggle link for "Read more" / "Show less" */}
      {formattedMessage.length > MAX_MESSAGE_LENGTH && (
        <span
          className="read-more-link"
          style={{ cursor: "pointer", color: "blue" }}
          onClick={() => setExpandedMessageIndex(isExpanded ? null : index)}
        >
          {isExpanded ? " Show less" : " Read more..."}
        </span>
      )}
    </div>
  );
})}
	  {/* Modal for Image Preview */}
      {isModalOpen && (
        <div className="modal-overlay" onClick={closeModal}>
          <div className="modal-content" onClick={(e) => e.stopPropagation()}>
            <img src={selectedImage} alt="Preview" className="preview-img" />
            <button className="close-btn" onClick={closeModal}>
              &times;
            </button>
            <button className="download-btn" onClick={downloadImage}>
              <FaDownload /> 
            </button>
          </div>
        </div>
      )}
	    <div ref={chatEndRef} />
    </div>
  );
};

// Helper function for dynamic message formatting (same as in your plain JS)
const formatDynamicHighlights = (message) => {
  let formattedMessage = message.replace(
    /(\$\d+(\.\d+)?|€\d+(\.\d+)?|\d+(\.\d+)?%?)/g,
    '<strong style="color: blue;">$1</strong>'
  );

  formattedMessage = formattedMessage.replace(
    /\b(\d{1,2}\/\d{1,2}\/\d{4}|\d{4}-\d{1,2}-\d{1,2})\b/g,
    '<strong style="color: blue;">$1</strong>'
  );
  formattedMessage = formattedMessage.replace(
    /(^|\n)(\d+\.)\s+/g,
    "$1<ol><li>"
  ).replace(/<\/li>\s*$/gm, "</li></ol>");
  formattedMessage = formattedMessage.replace(
    /(^|\n)([-*])\s+/g,
    "$1<ul><li>"
  ).replace(/<\/li>\s*$/gm, "</li></ul>");

  let paragraphs = formattedMessage.split(/\n{2,}/).map((paragraph) => paragraph.trim());

  return paragraphs
    .filter((paragraph) => paragraph.length > 0)
    .map((paragraph) => `<p>${paragraph}</p>`)
    .join("");
};

export default ConversationHistory;
