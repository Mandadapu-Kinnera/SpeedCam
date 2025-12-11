# backend/gemini_client.py
import base64
import os
import requests
import json

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "AIzaSyAbUKgJFbQHKM1O_4x7jm_kWy-b_a3wrNw")
# Replace with the appropriate endpoint from the Gemini docs or Vertex quickstart.
GEMINI_URL = "https://api.ai.google/v1/models/gemini-1.5-pro/vision:analyze"  # example endpoint; adapt if needed

def call_gemini_image_understanding(image_bytes, prompt=None):
    """
    Sends image to Gemini Vision and requests labels, object detection, and text description.
    Returns parsed JSON from Gemini.
    """
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    payload = {
        "instances": [
            {
                "image": {"content": b64},
                "parameters": {
                    "features": ["OBJECT_DETECTION", "IMAGE_DESCRIPTION", "LABEL_DETECTION"],
                    "prompt": prompt or "Describe the image and list detected vehicles with bounding boxes."
                }
            }
        ]
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {GEMINI_API_KEY}"
    }
    # Note: endpoint path/format may differ depending on the Gemini API version (Vertex/SDK).
    resp = requests.post(GEMINI_URL, json=payload, headers=headers, timeout=30)
    resp.raise_for_status()
    return resp.json()
