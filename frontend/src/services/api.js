import pako from "pako"; // Ensure pako is imported for compression

// Function to call the API for chat
export async function apiChatCall(userInput, fields, apiUrl) {
  // Compress fields using GZIP
  const compressedData = pako.gzip(JSON.stringify(fields));

  // Create FormData to send the user input and compressed data
  const formData = new FormData();
  formData.append("query", userInput); // Add the user input
  formData.append("contextZip", new Blob([compressedData]), "contextFields.json.gz"); // Add the compressed fields as a GZIP Blob

  try {
    // Send the request with FormData
    const response = await fetch(apiUrl, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      // Handle error if response status is not OK
      throw new Error(`HTTP error: ${response.status}`);
    }

    // Get the raw response text for logging
    const responseText = await response.text();
    console.log("API Response Text:", responseText);

    // Try parsing the response text into JSON
    let data;
    try {
      data = JSON.parse(responseText);
    } catch (error) {
      console.error("Error parsing JSON response:", error);
      throw new Error("Failed to parse API response.");
    }

    // Ensure the response structure is valid
    if (!data || !data.narrative || !Array.isArray(data.charts)) {
      console.error("Unexpected response format:", data);
      throw new Error("Unexpected response format");
    }

    // Return narrative and charts
    return {
      narrative: data.narrative,
      charts: data.charts, // Assuming charts are base64 encoded or image URLs
    };
  } catch (error) {
    console.error("Error during chat API call:", error);
    throw error; // Rethrow error to be caught by the calling function
  }
}

// Function to fetch suggestions
export async function apiSuggestions(userInput, apiUrl) {
  // Create FormData to send the user input query
  const formData = new FormData();
  formData.append("query", userInput);

  try {
    // Send the request with FormData
    const response = await fetch(apiUrl, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      // Handle error if response status is not OK
      throw new Error(`HTTP error: ${response.status}`);
    }

    // Get the raw response text for logging
    const responseText = await response.text();
    console.log("Suggestions API Response:", responseText);

    // Try parsing the response text into JSON
    let data;
    try {
      data = JSON.parse(responseText);
    } catch (error) {
      console.error("Error parsing JSON response:", error);
      throw new Error("Failed to parse API response.");
    }

    // Ensure the response contains the correct data format
    if (!data || !Array.isArray(data.suggestions) || !data.title) {
      console.error("Unexpected response format:", data);
      throw new Error("Unexpected response format");
    }

    // Clean suggestions and return the cleaned list
    const cleanedSuggestions = data.suggestions.map((s) => s.replace(/\\?"/g, ""));
	return {
      suggestions: cleanedSuggestions,
      title: data.title,
    };
  } catch (error) {
    console.error("Error during suggestions API call:", error);
    throw error; // Rethrow error to be caught by the calling function
  }
}
