import requests
import os
import threading
import re
import base64
from flask import Flask, request, jsonify
from googletrans import Translator
import asyncio
import configparser
import psycopg2
from datetime import datetime, timedelta
from deep_translator import GoogleTranslator, MyMemoryTranslator
import langid
import time
from routes.file_processing import process_file
from config_connection import fetch_data_from_remote_mongo
mongod_data = fetch_data_from_remote_mongo()
print(mongod_data)
DB_HOST = mongod_data['database']['host']
DB_NAME = mongod_data['database']['dbname']
DB_USER =mongod_data['database']['user']
DB_PASSWORD =mongod_data['database']['password']

# Extract values from the config file
NARRATIVE_API_URL =mongod_data['webhook']['narrativeApiUrl']
WHATSAPP_API_URL =mongod_data['webhook']['whatsappApiUrl']
ACCESS_TOKEN = mongod_data['webhook']['accessToken']
BASE_URL = mongod_data['webhook']['baseUrl']
WEBHOOK_URL = mongod_data['webhook']['webhookUrl']

translator = Translator()

# Track processed session IDs to prevent duplicate handling
processed_sessions = set()

# Track known users and their last activity timestamps
user_activity = {}
INACTIVITY_THRESHOLD = timedelta(minutes=3)
FOLLOW_UP_INTERVAL = timedelta(minutes=3)
MAX_FOLLOW_UPS = 1

# Track whether an inactivity follow-up message has been sent
follow_up_count = {}
inactive_follow_up_sent = {}
last_follow_up_sent = {}

# Set up a dedicated asyncio event loop in a background thread
import requests

import requests

def send_feedback_prompt(phone_number):
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "d360-api-key": ACCESS_TOKEN    }


    feedback_payload = {
        "messaging_product": "whatsapp",  # âœ… Required for both
        "to": phone_number,
        "type": "interactive",
        "interactive": {
            "type": "button",
            "body": {
                "text":"Are you satisfied with the response"
            },
            "action": {
                "buttons": [
                    {
                        "type": "reply",
                        "reply": {
                            "id": "Yes",
                            "title": "Yes"
                        }
                    },
                    {
                        "type": "reply",
                        "reply": {
                            "id": "No",
                            "title": "No"
                        }
                    }
                ]
            }
        }
    }

    # 360dialog's API endpoint
    url = "https://waba-v2.360dialog.io/messages"

    response = requests.post(url, headers=headers, json=feedback_payload)

    if response.status_code == 200:
        print(f"âœ… Feedback prompt sent to {phone_number}")
    else:
        print(f"âŒ Failed to send feedback prompt: {response.status_code} - {response.text}")

def get_user_name(phone_number):
    """Fetch the user's name from the mart_user_access_data table based on their phone number."""
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD
        )
        cursor = conn.cursor()
        
        query = "SELECT user_name FROM mart_user_access_data WHERE  enable_whatsapp is True and active_flag = 'Y' and phone_number = %s"
        cursor.execute(query, (phone_number,))
        result = cursor.fetchone()
        print('phonenumber',result)
        cursor.close()
        conn.close()
        
        if result:
            print(result,'result recived')
            return result[0]  # Return the user's name
        else:
            return None
    except Exception as e:
        print(f"Database error: {e}")
        return None

def detect_language(text):
    """Detect the language of the input text using langdetect."""
    return  langid.classify(text)[0]


def translate_text(text, target_language):
    """Translate text to the target language."""
    # Using GoogleTranslator for translation
    translated = GoogleTranslator(source='auto', target=target_language).translate(text)
    return translated

def get_webhook():
    headers = {
        "d360-api-key": ACCESS_TOKEN
    }
    response = requests.get(f"{BASE_URL}/v1/configs/webhook", headers=headers)
    if response.status_code == 200:
        print("Webhook details:", response.json())
        return response.json()
    else:
        print("Failed to fetch webhook details:", response.text)
        return None

def set_webhook(webhook_url):
    headers = {
        "Content-Type": "application/json",
        "d360-api-key": ACCESS_TOKEN,
        "Authorization": f"Bearer {ACCESS_TOKEN}"
    }
    payload = {
        "url": webhook_url,
        "headers": {}  # Optional: Add any headers for validation if required
    }
    print("Payload being sent:", payload)
    print("Headers being used:", headers)
    response = requests.post(f"{BASE_URL}/v1/configs/webhook", json=payload, headers=headers)
    if response.status_code == 200:
        print("Webhook configured successfully:", response.json())
        return response.json()
    else:
        print(f"Failed to configure webhook: {response.status_code}, {response.text}")
        return None
def handle_user_welcome_msg(phone_number,user_name):
    welcome_message = f"ðŸ‘‹ Hi {user_name} "
    send_whatsapp_message(phone_number, welcome_message)
    return
def handle_user_message(phone_number, whatsapp_session_id, user_message=None, media_id=None, filename=None, mime_type=None):
    current_time = datetime.now()
    whatsapp_session_id = phone_number
    # Fetch user details from database
    user_name = get_user_name(phone_number)
    if user_name:
        welcome_message = f"ðŸ‘‹ Hi {user_name}! Welcome to our WhatsApp service.  Iâ€™m Kemi, your friendly AI assistant, here to help you with all things related to HIV  and other health topics"
    else:
        welcome_message = "âŒ Access Denied: It looks like you are not registered for this chatbot service. Please contact your administrator to enable access."
        send_whatsapp_message(phone_number, welcome_message)
        return  # Stop execution if the user is not found
    
    if phone_number not in user_activity:
        detected_language = detect_language(user_message)
        # translated_message = translate_text(welcome_message, detected_language)
        # send_whatsapp_message(phone_number, translated_message)

        inactive_follow_up_sent[phone_number] = False
        follow_up_count[phone_number] = 0
    else:
        inactive_follow_up_sent[phone_number] = False
        follow_up_count[phone_number] = 0
    try:
        user_activity[phone_number] = current_time
        if media_id:
            # Handle document
            print(filename)
            file_path = download_document_from_whatsapp(media_id, filename)
            print(file_path)
            send_whatsapp_message(phone_number, f"ðŸ“„ Document '{filename}' received. Processing...")
            try :
                success =    process_file(file_path, phone_number, filename, mime_type)
            except:
                success = False
            print(success)
            send_whatsapp_message(phone_number, "Your file is processed.")
            return None
            # If caption (text) exists with document, process it *after* document
            # if user_message:
            #     generate_narrative_and_send_response(phone_number, whatsapp_session_id, user_message)
            
        elif user_message:
            # Handle text
            generate_narrative_and_send_response(phone_number, whatsapp_session_id, user_message)
        else:
            send_whatsapp_message(phone_number, "âš ï¸ No message content found.")
    except Exception as e:
        print(f"Error occurred: {e}")
        send_whatsapp_message(phone_number, "âŒ An error occurred. Please try again.")    

def generate_narrative_and_send_response(phone_number, whatsapp_session_id, user_message):
    try:
        # Detect the language of the input message (async call)
        detected_language = detect_language(user_message)
        print(f"Detected language: {detected_language}")
        whatsapp_session_id =phone_number
        # Translate the user message to English (async call)
        translated_message = translate_text(user_message, "en")
        print(f"Translated message: {translated_message}")

        # Proceed with the existing process using the translated message
        narrative_payload = {
            "session_id": phone_number,
            "query": translated_message,
            "source": "Chatbot-WhatsApp",
            "user_id": phone_number
        }

        narrative_headers = {"Content-Type":"application/json"}

        # Call the narrative API
        narrative_response = requests.post(
            NARRATIVE_API_URL,
            headers=narrative_headers,
            json=narrative_payload
        )

        print("narrative_responsenarrative_responsenarrative_responsenarrative_responsenarrative_responsenarrative_response", narrative_response.text)

        if narrative_response.status_code != 200:
            # Error message to be sent if the narrative generation fails
            error_message = """
            Hello! My name is Kemi, and I am your advisor, here to help you with questions and guidance on HIV and related health topics.
            I am currently undergoing an upgrade and will soon be available to assist you. Please try again later.
            """
            translated_error = translate_text(error_message, detected_language)
            send_whatsapp_message(phone_number, translated_error)
            return

        narrative_data = narrative_response.json()
        final_narrative = narrative_data.get("narrative", "Narrative generation completed.")
        highlighted_narrative = make_numbers_bold(final_narrative)

        # Enhance the narrative with emojis
        enhanced_narrative = highlighted_narrative #enhance_narrative_with_emojis(highlighted_narrative)

        translated_narrative = translate_text(enhanced_narrative, detected_language)
        print(f"Translated narrative: {translated_narrative}")

        # Check for charts in the narrative and send them
        if 'charts' in narrative_data and narrative_data['charts']:
            base64_chart = narrative_data['charts'][0]
            media_id = upload_image_to_whatsapp(base64_chart)
            print("media_id", media_id)

            if media_id:
                send_whatsapp_message_with_image(phone_number, translated_narrative, media_id)
                # if final_narrative != 'Your feedback is important to us. Please leave your remarks below' and final_narrative != 'Thank You for your feedback ,our team will look into that shortly' and final_narrative != "We are Glad ,Please feel free to explore more.":
                #     send_feedback_prompt(phone_number)
            else:
                send_whatsapp_message(phone_number, f"{translated_narrative}\n\n(Note: Unable to send the chart image.)")
                # if final_narrative != 'Your feedback is important to us. Please leave your remarks below' and final_narrative != 'Thank You for your feedback ,our team will look into that shortly' and final_narrative != "We are Glad ,Please feel free to explore more.":
                #     send_feedback_prompt(phone_number)
        else:
            send_whatsapp_message(phone_number, translated_narrative)
            # if final_narrative != 'Your feedback is important to us. Please leave your remarks below' and final_narrative != 'Thank You for your feedback ,our team will look into that shortly' and final_narrative != "We are Glad ,Please feel free to explore more.":
            #     send_feedback_prompt(phone_number)
    except Exception as e:
        print(f"Error: {e}")
        send_whatsapp_message(phone_number, "âŒ An unexpected error occurred. Please try again later.")

# Periodically check for inactive users and send follow-up messages
def check_for_inactive_users():
    while True:
        current_time = datetime.now()
        for phone_number, last_activity in list(user_activity.items()):
            print(f"Current time: {current_time}, User last activity: {last_activity}")
            print(f"Time difference: {current_time - last_activity}")
            
            if current_time - last_activity > INACTIVITY_THRESHOLD:
                followup_count = follow_up_count.get(phone_number, 0)
                
                # Check if follow-ups are within the allowed limit
                if followup_count <= MAX_FOLLOW_UPS:
                    print(f"Follow-up count ({follow_up_count}) is within the allowed limit.")
 
                    # Check if enough time has passed since the last follow-up
                    last_sent_time = last_follow_up_sent.get(phone_number)
                    
                    if last_sent_time is None or current_time - last_sent_time >= FOLLOW_UP_INTERVAL:
                        print(f"Enough time has passed. Sending follow-up message.")                    
                    
                        follow_up_message = (
                            "ðŸ‘‹ Welcome back! It's been a while since we last chatted. "
                            "Do you wish to continue? I'd also like to hear your feedback!"
                        )
                        # Detect language and translate (default to English if unavailable)
                        detected_language = "en"  # Replace with actual logic if available
                    
                        try:
                            translated_follow_up_message = translate_text(follow_up_message, detected_language)
                            print("Translation successful:", translated_follow_up_message)
                        except Exception as e:
                            print(f"Error in translation: {e}")
                            translated_follow_up_message = follow_up_message  # Fallback to the original message
                    
                        print("translated_follow_up_message",translated_follow_up_message)
                        send_whatsapp_message(phone_number, translated_follow_up_message)
                        
                        follow_up_count[phone_number] = followup_count + 1
                        last_follow_up_sent[phone_number] = current_time  # Record the time of the last follow-up
                        print(f"Follow-up message sent to {phone_number}. Follow-up count: {follow_up_count[phone_number]}")
                    else:
                        print(f"Follow-up message not sent. Last follow-up was sent at {last_sent_time}.")

                    # Update follow-up tracking
                    #inactive_follow_up_sent[phone_number] = True
                    #follow_up_count[phone_number] = follow_up_count.get(phone_number, 0) + 1
                    #print(f"Follow-up message sent to {phone_number}. Follow-up count: {follow_up_count[phone_number]}")
                else:
                    # Ghost user after max follow-ups
                    print(f"User {phone_number} has been ghosted after max follow-ups.")
                    # Clean up user data to stop tracking this user
                    user_activity.pop(phone_number, None)
                    inactive_follow_up_sent.pop(phone_number, None)
                    follow_up_count.pop(phone_number, None)
                    last_follow_up_sent.pop(phone_number, None)
            else:
                print(f"User {phone_number} is still active. Last activity was at {last_activity}.")
        # Wait for 1 minute before checking again
        time.sleep(60)

def upload_image_to_whatsapp(base64_image):
    try:
        # Decode base64 image to binary data
        image_binary = base64.b64decode(base64_image)

        # Set headers for the request
        headers = {
            "Authorization": f"Bearer {ACCESS_TOKEN}",
            "d360-api-key": ACCESS_TOKEN 
        }

        # Prepare the file payload
        files = {
            "file": ("chart.jpg", image_binary, "image/jpeg")
        }

        # Prepare the data to be sent
        data = {
            "messaging_product": "whatsapp"  # Add messaging_product parameter
        }

        # Send the POST request to upload the image
        response = requests.post(
            f"{BASE_URL}/media",  # Ensure you're calling the correct endpoint
            headers=headers,
            files=files,
            data=data  # Include the data with messaging_product
        )
        print("image media response",response.json())
        # Check if the upload was successful
        if response.status_code == 200:
            print(f"Image uploaded successfully: {response.json()}")
            print("return response:",response.json().get("id"))
            return response.json().get("id")  # Extract media_id
        else:
            print(f"Failed to upload image: {response.status_code}, {response.text}")
            return None

    except Exception as e:
        print(f"Error in uploading image: {e}")
        return None

def send_whatsapp_message_with_image(phone_number, message, media_id):
    headers = {
        #"Authorization": f"Bearer {ACCESS_TOKEN}",
        "Content-Type": "application/json; charset=UTF-8",
        "d360-api-key": ACCESS_TOKEN
    }

    payload_text = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "text",
        "text": {"body": message}
    }

    requests.post(WHATSAPP_API_URL, json=payload_text, headers=headers)

    image_payload = {
        "messaging_product": "whatsapp",
        "to": phone_number,
        "type": "image",
        "image": {
            "id": media_id
        }
    }

    response = requests.post(WHATSAPP_API_URL, json=image_payload, headers=headers)
    if response.status_code == 200:
        print(f"Message with image sent to {phone_number}")
    else:
        print(f"Failed to send message with image: {response.text}")

def send_whatsapp_message(phone_number, message):
    headers = {
        "Content-Type": "application/json; charset=UTF-8",
        "d360-api-key": ACCESS_TOKEN
    }
    
    # WhatsApp API character limit
    MAX_CHAR_LIMIT = 4096
    
    # Split message into chunks if it exceeds the limit
    chunks = [message[i:i + MAX_CHAR_LIMIT] for i in range(0, len(message), MAX_CHAR_LIMIT)]

    for chunk in chunks:
        payload = {
            "messaging_product": "whatsapp",
            "to": phone_number,
            "type": "text",
            "text": {"body": chunk}
        }

        print(f"Sending message to {phone_number}: {chunk}")

        response = requests.post(WHATSAPP_API_URL, json=payload, headers=headers)

        if response.status_code == 200:
            print(f"Message sent to {phone_number}: {chunk}")
        else:
            print(f"Failed to send message: {response.text}")
            break

def make_numbers_bold(text):
    pattern = r'(\d+(\.\d+)?)'
    return re.sub(pattern, r'*\1*', text)

def enhance_narrative_with_emojis(narrative):
    # Define patterns for detecting keywords
    patterns = {
        r"\b(increased|going up|rising|upward)\b": "ðŸ”¼",  # Up arrow for positive trends
        r"\b(decreased|going down|falling|downward)\b": "ðŸ”½",  # Down arrow for negative trends
        r"\b(growth rate|percentage increase)\b": "ðŸ“Š",  # Bar chart for growth
        r"\b(success|improved|positive|better)\b": "ðŸŒŸ",  # Star for success
        r"\b(failure|negative|worse|decline)\b": "âš ï¸",  # Warning for negative
        r"\b(stable|consistent|no change|steady)\b": "âž–",  # Neutral trend
        r"\b(high|highest|peak)\b": "ðŸ“ˆ",  # Positive high
        r"\b(low|lowest|bottom)\b": "ðŸ“‰",  # Negative low
        r"\b(record-breaking|highest-ever|milestone)\b": "ðŸ†",  # Trophy for records
        r"\b(goal|target|achieved)\b": "ðŸŽ¯",  # Target for goals
        r"\b(better than|worse than|similar to)\b": "ðŸ”",  # Magnifying glass for comparison
        r"\b(critical|urgent|emergency)\b": "ðŸš¨",  # Warning for urgency
        r"\b(North America|Europe|Asia|Africa)\b": "ðŸŒ",  # Globe for regions
        r"\b(important|Urgent)\b": "â—",  # Globe for regions
        r"\b(safe)\b": "ðŸ›¡",  # Globe for regions
    }
 
    # Apply patterns to add emojis
    for pattern, emoji in patterns.items():
        narrative = re.sub(
            pattern,
            lambda m: f"{m.group(0)} {emoji}" if not narrative[m.end():m.end() + 1].isalpha() else m.group(0),
            narrative,
            flags=re.IGNORECASE
        )
    return narrative


from urllib.parse import urlparse

def download_document_from_whatsapp(media_id, filename):
    headers = {
        "D360-API-KEY": ACCESS_TOKEN
    }

    # Step 1: Get media metadata (including original Meta-hosted URL)
    response = requests.get(f"https://waba-v2.360dialog.io/{media_id}", headers=headers)
    if response.status_code != 200:
        raise Exception(f"Failed to get media URL: {response.text}")

    media_data = response.json()
    meta_url = media_data.get("url")
    if not meta_url:
        raise Exception("Media URL not found in response.")
    print('meta_urlmeta_urlmeta_urlmeta_urlmeta_urlmeta_urlmeta_urlmeta_url',meta_url)

    # Step 2: Transform Meta URL to 360dialog URL
    parsed = urlparse(meta_url)
    path_with_query = parsed.path + "?" + parsed.query
    final_download_url = f"https://waba-v2.360dialog.io{path_with_query}"

    # Step 3: Download media using D360-API-KEY again
    download_response = requests.get(final_download_url, headers=headers, stream=True)
    if download_response.status_code != 200:
        raise Exception(f"Failed to download file: {download_response.text}")

    # Step 4: Save the file locally
    save_dir = "whatsapp_documents"
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, filename)

    with open(save_path, "wb") as f:
        for chunk in download_response.iter_content(chunk_size=8192):
            f.write(chunk)

    return save_path


def log_document_to_db(phone_number, filename, mime_type, path):

    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD
        )
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO whatsapp_documents (phone_number, filename, mime_type, file_path) VALUES (%s, %s, %s, %s)",
            (phone_number, filename, mime_type, path)
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Error logging document to DB: {e}")


        
def log_document_to_db(phone_number, filename, mime_type, path):
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD
        )
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO whatsapp_documents (phone_number, filename, mime_type, file_path) VALUES (%s, %s, %s, %s)",
            (phone_number, filename, mime_type, path)
        )
        conn.commit()
        cursor.close()
        conn.close()
    except Exception as e:
        print(f"Error logging document to DB: {e}")
