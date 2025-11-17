import React from 'react';

export const FileUploader = ({ userId }) => {
  const handleFileUpload = async (event, type) => {
    const file = event.target.files[0];
    if (file) {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('user_id', userId);

      try {
        const response = await fetch(`https://python3.1dataconnect.com/${type}`, {
          method: 'POST',
          body: formData,
        });
        const data = await response.json();
        if (data.success) {
          alert(`${type} uploaded successfully`);
        } else {
          alert(`Error uploading ${type}`);
        }
      } catch (error) {
        alert(`Error uploading file: ${error.message}`);
      }
    }
  };

  return (
    <div>
      <input type="file" onChange={(e) => handleFileUpload(e, 'upload-video')} />
      <input type="file" onChange={(e) => handleFileUpload(e, 'process-file')} />
    </div>
  );
};
