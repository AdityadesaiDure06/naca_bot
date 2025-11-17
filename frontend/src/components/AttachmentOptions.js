import React, { useEffect, useRef } from "react";

const AttachmentOptions = ({ isVisible,user }) => {
  const optionsRef = useRef(null); // Ref to the attachment options container

  useEffect(() => {
    console.log("AttachmentOptions re-rendered with isVisible:", isVisible);
    console.log("AttachmentOptions re-rendered with isVisible:", user);

    // Function to detect click outside
    const handleClickOutside = (event) => {
      if (optionsRef.current && !optionsRef.current.contains(event.target)) {
        // Close attachment options when clicking outside
        if (isVisible) {
          console.log("Click outside detected, closing options");
          document.getElementById("attachment-button").click(); // Trigger the button click to toggle
        }
      }
    };

    // Add event listener for clicks
    document.addEventListener("mousedown", handleClickOutside);

    // Cleanup the event listener on unmount
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [isVisible]); // Only trigger when isVisible changes

  if (!isVisible) return null;

  const handleFileSelect = async (event,fileType) => {
    const file = event.target.files[0];
    if (!file) return;

    console.log(`File selected: ${file.name}`);
	console.log(`fileType selected: ${fileType}`);
  let endpoint = "http://localhost:5056/webBotService/upload";
  if (fileType === "document") {
    endpoint = "http://localhost:5056/webBotService/process-file";
  } else if (fileType === "video") { // Check that this matches "video"
    endpoint = "http://localhost:5056/webBotService/upload-video";
  }
    // Create a FormData object to send the file to the server
    const formData = new FormData();
    formData.append("file", file);
	formData.append("fileType", fileType);
	formData.append("user_id", user); // Add user_id
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      throw new Error("Upload failed");
    }
      const result = await response.json();
      console.log("File uploaded successfully:", result);
      alert("File uploaded successfully!");
    } catch (error) {
      console.error("Error uploading file:", error);
      alert("Error uploading file: " + error.message);
    }
  };

  return (
    <div id="attachment-options" className="attachment-options" ref={optionsRef}>
      {/* Document Option */}
      <div id="upload-document" className="option" data-type="document">
        <label htmlFor="document-upload">
          <span className="material-icons">description</span> Document
        </label>
        <input
          type="file"
          id="document-upload"
          accept="application/pdf, .doc, .docx, .txt"
          style={{ display: "none" }}
          onChange={(e) => handleFileSelect(e, "document")}
        />
      </div>
	  
      {/* <div className="option" data-type="videos" id="upload-video"> */}
        {/* <label htmlFor="video-upload">
          <span className="material-icons">videocam</span> Videos
        </label>
        <input type="file" id="video-upload" accept="video/*" style={{ display: "none" }} 
		onChange={(e) => handleFileSelect(e, "video")}
		/> */}
      {/* </div> */}
	  
      {/* Medical Records Option */}
      {/* <div className="option" data-type="medical-records"> */}
        {/* <label htmlFor="medical-records-upload"> */}
          {/* <span className="material-icons">medical_services</span> Medical Records */}
        {/* </label> */}
        {/* <input
          type="file"
          id="medical-records-upload"
          accept="application/pdf, .doc, .docx"
          style={{ display: "none" }}
          onChange={(e) => handleFileSelect(e, "medical")}
        /> */}
      {/* </div> */}
    </div>
  );
};

export default AttachmentOptions;
