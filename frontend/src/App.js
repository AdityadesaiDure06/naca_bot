import React, { useState, useEffect } from "react";
import ConversationHistory from "./components/ConversationHistory";
import InputBox from "./components/InputBox";
import LoadingSpinner from "./components/LoadingSpinner";
import SuggestionsDropdown from "./components/SuggestionsDropdown";
import AttachmentOptions from "./components/AttachmentOptions";
import { apiSuggestions } from './services/api';
import "./styles/style.css";
import { v4 as uuidv4 } from 'uuid';
import { useRef } from "react";
const sessionId = uuidv4();
const user_id = uuidv4();
console.log(sessionId)
console.log('Generated Session ID:', sessionId);	


const App = () => {
  const [conversation, setConversation] = useState([]);
  const [isLoading, setIsLoading] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [userInput, setUserInput] = useState("");
  const [botnarrative, setbotnarrative] = useState(null);
  const [latest_input,setlatest_inputset] =useState(null);
  const [showAttachmentOptions, setShowAttachmentOptions] = useState(false);
  const [isRequestInProgress, setIsRequestInProgress] = useState(false); // Track the request status
  const [abortController, setAbortController] = useState(null); // Track the AbortController
  const [dropdownActive, setDropdownActive] = useState(false);  // Control dropdown visibility
  const [webSearchFlag, setWebSearchFlag] = useState('N'); // 'N' by default

  // Add the welcome message when the app starts
  useEffect(() => {
    const welcomeMessage = {
      user: "Bot",
      message:
        "Hello and welcome! I’m Luna, your friendly AI assistant, here to help you with all things related to Tuberculosis (TB) and other health topics. Whether you're seeking advice, need answers to your questions, or just want to learn more, I'm here to guide you every step of the way.",
    };
    setConversation([welcomeMessage]); // Display the welcome message when the app loads
  }, []);
	let  botresponse = ""
  // Log the showAttachmentOptions whenever it changes
  useEffect(() => {
    console.log("Updated showAttachmentOptions:", showAttachmentOptions);
  }, [showAttachmentOptions]);

  // Toggle attachment options
  const toggleAttachmentOptions = () => {
    console.log("Attachment button clicked");
    setShowAttachmentOptions((prev) => !prev);
  };
  const handleWebSearchToggle = (flag) => {
    setWebSearchFlag(flag);
  };
  // Handle user input
  const handleUserInput = (input) => {
    setUserInput(input);
  };
  const conversationEndRef = useRef(null);

  // Send user message
const handleSendMessage = async (input = userInput|| "") => {
  if (typeof input !== "string") {
    console.error("Invalid input type:", input);
    return;
  }
  if (!input.trim()) return; // Prevent empty or whitespace input
  
  // Hide the dropdown before sending
  setDropdownActive(false);  // Hide dropdown when submitting

  setIsLoading(true);
  
  const controller = new AbortController();
  setAbortController(controller); // Set the abort controller
  
  try {
    const userMessage = { user: "User", message: input };
    setConversation((prev) => [...prev, userMessage]);

    setUserInput(""); // Clear the input field if needed
    setTimeout(() => {

      conversationEndRef.current?.scrollIntoView({ behavior: "smooth" });

    }, 100);    
    // Start API request and status polling
    await handleApiCall(input, controller); // Pass the user input (or suggestion) and controller for cancellation
  } catch (error) {
    console.error("Error sending message:", error);
  } finally {
    setIsLoading(false);
  }
};

  const handleApiCall = async (userInput, controller) => {

  if (isRequestInProgress) {
    console.log("Waiting for suggestions to complete...");
    // Wait until suggestions request is not in progress
    await new Promise(resolve => {
      const interval = setInterval(() => {
        if (!isRequestInProgress) {
          clearInterval(interval);
          resolve();
        }
      }, 100); // Check every 100ms if the request has completed
    });
  }

  const fetchingMessage = {
    id: user_id, // Unique ID for the message
    user: "Bot",
    message: "Searching...",
    blinking: true,
  };
  setConversation((prev) => [...prev, fetchingMessage]);
  setIsLoading(true); // Show the loading spinner
	
    // First, start the main request
    try {
      await fetch('http://localhost:5056/webBotService/botService-generate-narrative', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          source: "stop_tb_bot: Web",
          session_id: sessionId, // Make sure sessionId is set properly
          user_id: user_id, // Make sure user_id is available
          query: userInput, // User input as the narrative prompt
          web_search_flag: webSearchFlag,
        }),
        signal: controller.signal, // Use the abort controller to manage cancellation
      });
      setlatest_inputset(userInput)
      let hasFetchedResults = false;
      // Polling the status every second
      const interval = setInterval(async () => {
        try {
          const response = await fetch(`http://localhost:5056/webBotService/current_status?session_id=${sessionId}`, {
            method: 'GET',
            headers: {
              'Content-Type': 'application/json',  // Content-Type is optional for GET
            },
            signal: controller.signal,  // For handling request cancellation
          });
          const data = await response.json();
          console.log('Process status:', data.status);
          
          // Update the blinking message with the current status
			setConversation((prev) =>
			  prev.map((msg) =>
				msg.id === fetchingMessage.id
				  ? { ...msg, message: `Process status: ${data.status}` }
				  : msg
			  )
			);

          // If process is complete, stop polling and fetch the final result
          if (data.status === 'Processing finished, Displaying results' && !hasFetchedResults) {
            hasFetchedResults = true;  // Ensure it runs only once per question
            clearInterval(interval);  // Stop polling
            await fetchFinalResults(); // Call function to fetch the final narrative
			// Remove the blinking message
			  setConversation((prev) =>
				prev.filter((msg) => msg.id !== fetchingMessage.id)
			  );
          }
        } catch (error) {
          if (error.name !== 'AbortError') {
            console.error('Error fetching status:', error);
          }
        }
      }, 1000);  // Poll every second
    } catch (error) {
      if (error.name !== 'AbortError') {
        console.error('Error:', error);
        // Handle errors when starting the process
        const errorMessage = {
          user: "Bot",
          message: 'An error occurred while starting the process.',
        };
        setConversation((prev) => [...prev, errorMessage]);
      }
		// Remove the blinking message
		setConversation((prev) =>
		  prev.filter((msg) => msg.id !== fetchingMessage.id)
		);
	}
	  finally {
		setIsLoading(false); // Hide the loading spinner
	}
  };

  // Fetch the final narrative after process completion
  const fetchFinalResults = async () => {
    try {
      const response = await fetch(`http://localhost:5056/webBotService/get_narrative?session_id=${sessionId}`, {
        method: 'GET',  // No body for GET requests
        headers: {
          'Content-Type': 'application/json',
        },
      });

      if (response.ok) {
        const { narrative,message_id, charts } = await response.json();
        
        console.log('Narrative and charts:', narrative, charts);

        const narrativeMessage = {
          user: "Bot",
          message: narrative,
          message_id: message_id
        };
        console.log(narrative)
        setbotnarrative(narrative)
        console.log(narrative)
        setConversation((prev) => [...prev, narrativeMessage]);

        // Optionally display charts or any other results
        if (charts && charts.length > 0) {
		  charts.forEach((chart) => {
			console.log('Adding chart:', chart); // Log each chart data
			addChartToHistory(chart);
		});
	// Define `addChartToHistory`
        }
      } else {
        const errorMessage = {
          user: "Bot",
          message: 'Failed to retrieve the narrative.',
        };
        setConversation((prev) => [...prev, errorMessage]);
      }
    } catch (error) {
      console.error('Error during API call:', error);
      const errorMessage = {
        user: "Bot",
        message: 'An error occurred while fetching data.',
      };
      setConversation((prev) => [...prev, errorMessage]);
    }
  };

	const handleThumbsUp = (messageId) => {
    console.log(messageId)
		setConversation((prev) =>
		  prev.map((msg) =>
			msg.message_id === messageId ? { ...msg, thumbsUp: true, feedbackSubmitted: true } : msg
      
		  )
		);
    console.log(conversation)
    const message = conversation.find((msg) => msg.message_id == messageId);
    console.log(message)
    if (message) {
      // Send feedback after thumbs-up with additional data
      sendFeedbackToBackend(message.message_id,sessionId, 1, user_id);
    }
  };

  const sendFeedbackToBackend = async (message_id,sessionId, feedbackType, userId) => {
    const userInput = "Feedback"; // Fixed user input for feedback
  
    // Add the fetching message to the conversation first (this shows "Searching..." while we fetch the narrative)
    const fetchingMessage = {
      id: userId,  // Unique ID for the message
      user: "Bot",
      message: "Thank you for your feedback.",
      blinking: true,
    };
    setConversation((prev) => [...prev, fetchingMessage]);
    setIsLoading(true); // Show loading spinner
  
    try {
      // Send the feedback to the backend
      const feedbackData = {
        message_id: message_id,  // The message ID
        feedback: feedbackType, // Thumbs-up or other feedback types
        userId: userId, // User ID
        source: "stop_tb_bot: Web", // Feedback source
      };
  
      const feedbackResponse = await fetch('http://localhost:5056/webBotService/save_feedback', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(feedbackData),
      });
  
      if (!feedbackResponse.ok) {
        console.log('Failed to save feedback');
        const errorMessage = {
          user: "Bot",
          message: 'Error saving feedback.',
        };
        setConversation((prev) => [...prev, errorMessage]);
        return;
      }
  
      console.log('Feedback saved successfully');
      if (feedbackType === 1) {
        // setConversation((prev) => [...prev, thankYouMessage]);
        return; // Exit the function early
      }
      // Request the narrative from the backend
      await fetch('http://localhost:5056/webBotService/botService-generate-narrative', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          source: "stop_tb_bot: Web",
          session_id: sessionId,
          user_id: userId,
          query: userInput, // This is fixed as "Feedback"
        }),
      });
  
      let hasFetchedResults = false;
      // Poll the status of narrative generation every second
      const interval = setInterval(async () => {
        try {
          const response = await fetch(`http://localhost:5056/webBotService/current_status?session_id=${sessionId}`, {
            method: 'GET',
            headers: {
              'Content-Type': 'application/json',
            },
          });
  
          const data = await response.json();
          console.log('Process status:', data.status);
  
          // Update the blinking message with the current status
          setConversation((prev) =>
            prev.map((msg) =>
              msg.id === fetchingMessage.id
                ? { ...msg, message: `Process status: ${data.status}` }
                : msg
            )
          );
  
          // If process is complete, stop polling and fetch the final narrative
          if (data.status === 'Processing finished, Displaying results' && !hasFetchedResults) {
            hasFetchedResults = true;  // Ensure it runs only once
            clearInterval(interval);  // Stop polling
            
            // Fetch the final narrative after the process is complete
            const resultResponse = await fetch(`http://localhost:5056/webBotService/get_narrative?session_id=${sessionId}`, {
              method: 'GET',
              headers: {
                'Content-Type': 'application/json',
              },
            });
  
            if (resultResponse.ok) {
              const { narrative, message_id, charts } = await resultResponse.json();
              
              console.log('Narrative and charts:', narrative, charts);
  
              // Add the narrative to the conversation history
              const narrativeMessage = {
                user: "Bot",
                message: narrative,
                message_id: message_id
              };
  
              setbotnarrative(narrative); // Save narrative globally
              console.log(narrative);
              setConversation((prev) => [...prev, narrativeMessage]);
  
              // Optionally, add charts to the conversation history if provided
              if (charts && charts.length > 0) {
                charts.forEach((chart) => {
                  console.log('Adding chart:', chart);
                  addChartToHistory(chart); // Function to add chart data
                });
              }
            } else {
              const errorMessage = {
                user: "Bot",
                message: 'Failed to retrieve the narrative.',
              };
              setConversation((prev) => [...prev, errorMessage]);
            }
  
            // Remove the blinking message after processing is complete
            setConversation((prev) =>
              prev.filter((msg) => msg.id !== fetchingMessage.id)
            );
          }
        } catch (error) {
          if (error.name !== 'AbortError') {
            console.error('Error fetching status:', error);
          }
        }
      }, 1000);  // Poll every second
  
    } catch (error) {
      console.error('Error during feedback or narrative process:', error);
      // Handle errors while sending feedback or requesting narrative
      const errorMessage = {
        user: "Bot",
        message: 'An error occurred while processing your feedback.',
      };
      setConversation((prev) => [...prev, errorMessage]);
  
      // Remove the fetching message on error
      setConversation((prev) =>
        prev.filter((msg) => msg.id !== fetchingMessage.id)
      );
    } finally {
      setIsLoading(false); // Hide the loading spinner
    }
  };
  

  const handleThumbsDown = (messageId) => {
		setConversation((prev) =>
		  prev.map((msg) =>
			msg.message_id === messageId ? { ...msg, thumbsDown: true, feedbackSubmitted: true } : msg
      
		  )
		);
    console.log(conversation)
    const message = conversation.find((msg) => msg.message_id == messageId);
    console.log(message)
    if (message) {
      // Send feedback after thumbs-up with additional data
      sendFeedbackToBackend(message.message_id,sessionId, 0, user_id);
    }
  };


	const handleCopyMessage = (message) => {
		navigator.clipboard.writeText(message).then(() => {
		  alert("Message copied to clipboard");
		});
	  };

  // Function to add charts to the conversation
  const addChartToHistory = (chart) => {

    const chartMessage = {
      user: "Bot",
      message: "",//`Here's a chart: ${chart.title}`, // Display chart title or description
      chartUrl: chart, // Store the full chart object (assuming it's an image URL or chart data)
    };
	console.log("chartMessage",chartMessage)
    setConversation((prev) => [...prev, chartMessage]); // Add the chart to conversation history
  };

  // Cancel the ongoing request
  const handleCancel = () => {
    if (abortController) {
      abortController.abort();
      setIsLoading(false); // Hide loading spinner
      console.log('Request canceled.');
    } else {
      console.log('No active request to cancel.');
    }
  };

  // Reset the conversation
  const handleReset = () => {
    setConversation([]); // Clear conversation history
    setUserInput(""); // Reset the input field
    setIsLoading(false); // Hide loading spinner
    setSuggestions([]); // Optionally clear suggestions

    // Add the welcome message after reset
    const welcomeMessage = {
      user: "Bot",
      message:
        "Hello and welcome! I’m Luna, your friendly AI assistant, here to help you with all things related to Tuberculosis (TB)🦠 and other health topics. Whether you're seeking advice, need answers to your questions, or just want to learn more, I'm here to guide you every step of the way.",
    };
    setConversation([welcomeMessage]); // Display the welcome message
    console.log("Screen reset.");
  };
  
  // API call for suggestions
  const fetchSuggestions = async (query) => {
    console.log("Fetching suggestions for:", query); // Log query
  
    // Prevent making a new request if another one is in progress
    // if (isRequestInProgress) return; // This is the change
  
    // setIsRequestInProgress(true); // Mark the request as in progress
    try {
      const response = await apiSuggestions(query, 'http://localhost:5056/webBotService/autocomplete');
      
      // Handle the response if suggestions are returned
      if (response && Array.isArray(response.suggestions)) {
        setSuggestions(response.suggestions);
        setDropdownActive(true);
        console.log("response.suggestions", response.suggestions);
      } else {
        setSuggestions([]);
        setDropdownActive(false);
      }
    } catch (error) {
      console.error('Error fetching suggestions:', error);
      setSuggestions([]); // Reset suggestions on error
      setDropdownActive(false);
    } finally {
      setIsRequestInProgress(false); // Mark the request as complete
    }
  };
  

  // Simulate suggestions when user types
  useEffect(() => {
    if (userInput && (userInput.length === 5 || userInput.length === 10)) {
      fetchSuggestions(userInput); // Fetch suggestions only if input length is 5 or 10
      setDropdownActive(true); // Show the dropdown
    } else {
      // setSuggestions([]); // Clear suggestions if input length is neither 5 nor 10
      // setDropdownActive(false); // Hide the dropdown
    }
  }, [userInput]);
  
  // Voice input functionality
  const handleVoiceInput = () => {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;

    if (!SpeechRecognition) {
      alert("Speech Recognition API is not supported in your browser.");
      return;
    }

    const recognition = new SpeechRecognition();
    recognition.start();

    recognition.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      setUserInput(transcript);
    };

    recognition.onerror = (event) => {
      console.error("Speech Recognition Error: ", event.error);
    };
  };

  return (
    <div className="narrative-container">
      {isLoading && <LoadingSpinner />}
      <ConversationHistory 
		conversation={conversation}
		onThumbsUp={handleThumbsUp}
   
        onThumbsDown={handleThumbsDown}
        onCopy={handleCopyMessage}
		/>
      <SuggestionsDropdown
        suggestions={suggestions}
        onSelect={(suggestion) => {
          setUserInput(suggestion); // Set the selected suggestion as user input
          setSuggestions([]); // Clear suggestions after selection
		  setDropdownActive(false); // Hide dropdown
		  handleSendMessage(suggestion);
        }}
		isActive={dropdownActive}  // Pass active status
      />
      <AttachmentOptions isVisible={showAttachmentOptions} user={user_id} />
      <InputBox
        userInput={userInput}
        onInputChange={handleUserInput}
        onSend={handleSendMessage}
        onToggleAttachments={toggleAttachmentOptions}
        onReset={handleReset}
        onVoiceInput={handleVoiceInput}
        onCancel={handleCancel} // Pass the cancel handler here
        onWebSearchToggle={handleWebSearchToggle} // 👈 Added

      />
    </div>
  );
};

export default App;
