import os
import io
import uuid
import json
import base64
import hashlib
from datetime import datetime
from flask import Flask, request, jsonify, render_template, redirect, url_for, session
import mysql.connector
from mysql.connector import Error
from gemini_client import call_gemini_image_understanding
from PIL import Image
import numpy as np
import cv2

from dotenv import load_dotenv
load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.normpath(os.path.join(BASE_DIR, "..", "frontend", "templates"))
STATIC_DIR = os.path.normpath(os.path.join(BASE_DIR, "..", "frontend", "static"))

app = Flask(
    __name__,
    template_folder=TEMPLATES_DIR,
    static_folder=STATIC_DIR,
    static_url_path="/static"
)

app.secret_key = os.environ.get("FLASK_SECRET", "dev_secret_key")

DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "user": os.environ.get("DB_USER", "root"),
    "password": os.environ.get("DB_PASS", ""),
    "database": os.environ.get("DB_NAME", "vehicle_speed_app"),
    "auth_plugin": "mysql_native_password"
}

UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
FRONT_UPLOAD_DIR = os.path.join(STATIC_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(FRONT_UPLOAD_DIR, exist_ok=True)

def get_db():
    return mysql.connector.connect(**DB_CONFIG)

def hash_pw(pw: str):
    return hashlib.sha256(pw.encode()).hexdigest()

@app.route("/")
def index():
    return redirect(url_for("login_page"))

@app.route("/login")
def login_page():
    return render_template("login.html")

@app.route("/signup")
def signup_page():
    return render_template("signup.html")

@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect(url_for("login_page"))
    return render_template("dashboard.html", username=session.get("username"))

@app.route("/api/signup", methods=["POST"])
def api_signup():
    data = request.json or {}
    username = data.get("username")
    password = data.get("password")
    if not username or not password:
        return jsonify({"error": "username and password required"}), 400
    try:
        conn = get_db()
        cur = conn.cursor()
        cur.execute("INSERT INTO users (username, password_hash) VALUES (%s, %s)",
                    (username, hash_pw(password)))
        conn.commit()
        cur.close(); conn.close()
        return jsonify({"ok": True})
    except Error as e:
        return jsonify({"error": str(e)}), 500

@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.json or {}
    username = data.get("username"); password = data.get("password")
    if not username or not password:
        return jsonify({"error": "username and password required"}), 400
    conn = get_db(); cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, password_hash FROM users WHERE username=%s", (username,))
    row = cur.fetchone()
    cur.close(); conn.close()
    if not row or row["password_hash"] != hash_pw(password):
        return jsonify({"error":"invalid credentials"}), 401
    session["user_id"] = row["id"]
    session["username"] = username
    return jsonify({"ok": True})

@app.route("/api/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"ok": True})

user_tracker = {}

@app.route("/api/upload_frame", methods=["POST"])
def api_upload_frame():
    """
    Expects JSON: { "image_b64": "...", "timestamp": <float seconds>, "meters_per_pixel": <float> }
    Returns detection text, bounding boxes, and estimated speed km/h (float) or null.
    Uses Gemini if available; otherwise falls back to a local OpenCV contour detector.
    """
    if "user_id" not in session:
        return jsonify({"error": "not authenticated"}), 401

    payload = request.json or {}
    b64 = payload.get("image_b64")
    ts = payload.get("timestamp") or datetime.utcnow().timestamp()
    meters_per_pixel = float(payload.get("meters_per_pixel", 0.05))

    if not b64:
        return jsonify({"error": "no image"}), 400

    header_removed = b64.split(",")[-1]
    try:
        image_bytes = base64.b64decode(header_removed)
    except Exception as e:
        return jsonify({"error": "invalid image data"}), 400

    filename = f"{uuid.uuid4().hex}.jpg"
    filepath = os.path.join(UPLOAD_DIR, filename)
    with open(filepath, "wb") as f:
        f.write(image_bytes)

    frontend_path = os.path.join(FRONT_UPLOAD_DIR, filename)
    with open(frontend_path, "wb") as f:
        f.write(image_bytes)

   
    try:
        pil_img = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        frame_bgr = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
    except Exception as e:
        app.logger.error("Image decode error: %s", e)
        return jsonify({"error": "failed to decode image"}), 500

    
    gemini_resp = None
    try:
        gemini_resp = call_gemini_image_understanding(image_bytes, prompt="Detect vehicles and return bounding boxes and a short description.")
    except Exception as e:
        app.logger.warning("Gemini call failed or raised exception: %s", e)
        gemini_resp = {"error": str(e)}

    bounding_boxes = []     
    description_text = ""
    detected_vehicle = False

    
    if isinstance(gemini_resp, dict) and "error" not in gemini_resp:
        try:
            
            if "text" in gemini_resp:
                description_text = gemini_resp.get("text", "")
            elif "predictions" in gemini_resp and gemini_resp["predictions"]:
                description_text = str(gemini_resp["predictions"][0])
            elif "results" in gemini_resp and gemini_resp["results"]:
                description_text = str(gemini_resp["results"][0])
            else:
                description_text = json.dumps(gemini_resp)[:900]

            
            objs = gemini_resp.get("objects") or gemini_resp.get("detections") or gemini_resp.get("predictions") or []
            for o in objs:
                
                if isinstance(o, dict):
                    label = o.get("name") or o.get("label") or o.get("class")
                    box = o.get("bounding_box") or o.get("box") or o.get("bbox")
                    
                    if label and any(v in label.lower() for v in ("car","truck","bus","vehicle","motorcycle")):
                        detected_vehicle = True
                        if box:
                            
                            if isinstance(box, dict) and all(k in box for k in ("xmin","ymin","xmax","ymax")):
                                bounding_boxes.append([int(box["xmin"]), int(box["ymin"]), int(box["xmax"]), int(box["ymax"])])
                            elif isinstance(box, (list,tuple)) and len(box) >= 4:
                                bounding_boxes.append([int(box[0]), int(box[1]), int(box[2]), int(box[3])])
                            else:
                                bounding_boxes.append(box)
        except Exception as e:
            app.logger.debug("Error parsing Gemini response: %s", e)

    
    if not bounding_boxes:
        try:
            
            blur = cv2.GaussianBlur(gray, (7,7), 0)
            edges = cv2.Canny(blur, 50, 150)
            kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5,5))
            dilated = cv2.dilate(edges, kernel, iterations=2)
            contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            boxes = []
            for cnt in contours:
                area = cv2.contourArea(cnt)
                
                if area < 2500:
                    continue
                x,y,w,h = cv2.boundingRect(cnt)
                if w < 30 or h < 30:
                    continue
                boxes.append((x,y,w,h))

            if boxes:
                bounding_boxes = []
                for (x,y,w,h) in boxes:
                    bounding_boxes.append([int(x), int(y), int(x+w), int(y+h)])
                detected_vehicle = True
                description_text = f"Local detector: found {len(bounding_boxes)} object(s) (fallback)."
            else:
                description_text = "No vehicle detected (local fallback)."
        except Exception as e:
            app.logger.error("Local detector failed: %s", e)
            description_text = "No vehicle detected (error in local detector)."

    
    estimated_kmph = None
    try:
        centroids = []
        for b in bounding_boxes:
            if isinstance(b, (list, tuple)) and len(b) >= 4:
                xmin,ymin,xmax,ymax = b[:4]
                cx = int((xmin + xmax) / 2); cy = int((ymin + ymax) / 2)
                centroids.append((cx, cy))
            elif isinstance(b, dict):
                if "xmin" in b and "ymin" in b and "xmax" in b and "ymax" in b:
                    cx = int((b["xmin"] + b["xmax"]) / 2); cy = int((b["ymin"] + b["ymax"]) / 2)
                    centroids.append((cx, cy))
                elif "x" in b and "y" in b and "w" in b and "h" in b:
                    cx = int(b["x"] + b["w"]/2); cy = int(b["y"] + b["h"]/2)
                    centroids.append((cx, cy))

        user_id = session["user_id"]
        tracker = user_tracker.get(user_id, {})
        last_time = tracker.get("last_time")
        last_centroids = tracker.get("last_centroids") or []

        if last_centroids and centroids and last_time:
            dt = float(ts) - float(last_time)
            if dt <= 0:
                dt = 0.5
            disp_pixels = 0.0
            matches = min(len(last_centroids), len(centroids))
            for i in range(matches):
                x0,y0 = last_centroids[i]
                x1,y1 = centroids[i]
                dx = x1 - x0; dy = y1 - y0
                disp_pixels += (dx*dx + dy*dy)**0.5
            avg_disp = disp_pixels / matches if matches > 0 else 0.0
            meters = avg_disp * meters_per_pixel
            m_per_s = meters / dt
            estimated_kmph = round(m_per_s * 3.6, 2)
        else:
            estimated_kmph = None

        
        try:
            conn = get_db()
            cur = conn.cursor()
            cur.execute("""INSERT INTO captures (user_id, image_path, result_text, bounding_boxes, speed_estimate_kmph)
                           VALUES (%s,%s,%s,%s,%s)""",
                        (user_id, filename, description_text, json.dumps(bounding_boxes), estimated_kmph))
            conn.commit(); cur.close(); conn.close()
        except Exception as e:
            app.logger.error("DB save error: %s", e)

        
        user_tracker[user_id] = {
            "last_gray": gray,          
            "last_time": ts,
            "last_centroids": centroids
        }
    except Exception as e:
        app.logger.exception("Speed estimation/save error: %s", e)
        estimated_kmph = None

    
    return jsonify({
        "image_url": f"/static/uploads/{filename}",
        "description": description_text,
        "bounding_boxes": bounding_boxes,
        "speed_kmph": estimated_kmph,
        "detected_vehicle": detected_vehicle,
        
        "raw_gemini_response": gemini_resp if (isinstance(gemini_resp, dict) and len(str(gemini_resp)) < 1000) else None
    })



@app.route("/api/my_captures", methods=["GET"])
def api_my_captures():
    if "user_id" not in session:
        return jsonify({"error": "not authenticated"}), 401
    user_id = session["user_id"]
    conn = get_db()
    cur = conn.cursor(dictionary=True)
    cur.execute("SELECT id, image_path, result_text, bounding_boxes, speed_estimate_kmph, created_at FROM captures WHERE user_id=%s ORDER BY created_at DESC LIMIT 50", (user_id,))
    rows = cur.fetchall()
    cur.close(); conn.close()
    
    for r in rows:
        r["image_url"] = f"/static/uploads/{r['image_path']}"
    return jsonify(rows)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
