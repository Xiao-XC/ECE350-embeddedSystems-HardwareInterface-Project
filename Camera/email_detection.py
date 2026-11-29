#this code will send an email with a code to the email after it detects a face
import cv2
import numpy as np
import time
import smtplib
import random
import json
import threading
from email.message import EmailMessage

# --- EMAIL CONFIGURATION ---
EMAIL_USER = "mvidiacode@gmail.com"
EMAIL_PASSWORD = "nryx lxdy mjdh fget"
EMAIL_SEND = "mvidiacode@gmail.com"
STATE_FILE = "alarm_state.json"

# --- DISPLAY SETTINGS ---
WINDOW_NAME = "FACE DETECTION"
DISPLAY_SCALE = 1.25 

TX = 15
TY1 = 45
TY2 = 85
COL1 = (0, 0, 255)      # Red text
COL2 = (255, 255, 0)    # Cyan text
FONT1 = cv2.FONT_HERSHEY_SIMPLEX
FONT2 = cv2.FONT_HERSHEY_PLAIN

# --- HELPER FUNCTIONS ---
def save_alarm_state(active, code):
    """Saves the alarm status and PIN to a file so the website can read it."""
    with open(STATE_FILE, "w") as f:
        json.dump({"alarm_active": active, "code": code}, f)

def is_alarm_active():
    """Checks if the alarm is currently active."""
    try:
        with open(STATE_FILE, "r") as f:
            data = json.load(f)
            return data.get("alarm_active", False)
    except FileNotFoundError:
        return False

def send_alert_email(code):
    """Sends the alert email in the background."""
    subject = "SECURITY ALERT: Person Detected"
    body = (
        f"Someone was  detected by the security system camera.\n\n"
        f"Your 4-digit deactivation code is: {code}\n\n"
        f"Enter this code on the website to disable the alarm."
    )

    msg = EmailMessage()
    msg["From"] = EMAIL_USER
    msg["To"] = EMAIL_SEND
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.starttls()
            server.login(EMAIL_USER, EMAIL_PASSWORD)
            server.send_message(msg)
        print(f"Email sent successfully! Code: {code}")
    except Exception as e:
        print(f"Failed to send email: {e}")

# --- INITIALIZATION ---
save_alarm_state(False, "")

CASCADE_PATH = "haarcascade_frontalface_alt.xml"
face_cascade = cv2.CascadeClassifier(CASCADE_PATH)

if face_cascade.empty():
    raise RuntimeError(f"Failed to load cascade: {CASCADE_PATH}. "
                       f"Make sure the XML file is in the same directory as this script.")

t1 = time.time()
FPS = "0.0 fps"
LogiC270 = cv2.VideoCapture(0)

try:
    while True:
        success, C270img = LogiC270.read()
        if not success:
            break

        ImgH2, ImgW2 = C270img.shape[:2]
        ImgDim = (int(ImgW2 / 2), int(ImgH2 / 2))

        # Keep fast detection on the half-size grayscale image
        HalfImg = cv2.resize(C270img, ImgDim, interpolation=cv2.INTER_AREA)
        GrayImg = cv2.cvtColor(HalfImg, cv2.COLOR_BGR2GRAY)

        faces = face_cascade.detectMultiScale(
            GrayImg,
            scaleFactor=1.1,
            minNeighbors=5,
            minSize=(60, 60)
        )

        # Use the full-resolution image for display
        FaceImg = C270img.copy()
        alarm_active = is_alarm_active()

        # TRIGGER ALARM & EMAIL IF FACE DETECTED AND ALARM IS NOT ALREADY ON
        if len(faces) > 0 and not alarm_active:
            pin_code = str(random.randint(1000, 9999))  # 4-digit code
            save_alarm_state(True, pin_code)
            alarm_active = True
            
            threading.Thread(target=send_alert_email, args=(pin_code,), daemon=True).start()

        # Draw squares around detected faces (multiply coordinates by 2 for full-res image)
        for (x, y, w, h) in faces:
            x2, y2, w2, h2 = x * 2, y * 2, w * 2, h * 2
            cv2.rectangle(FaceImg, (x2, y2), (x2 + w2, y2 + h2), (0, 255, 255), 3)
            cv2.putText(FaceImg, "Face", (x2, y2 - 10), FONT1, 0.8, (0, 255, 255), 2)

        # Show Alarm Status on screen
        if alarm_active:
            cv2.putText(FaceImg, "ALARM ACTIVE!", (TX, TY1), FONT1, 1.0, COL1, 3)

        # Calculate and print FPS
        t2 = time.time()
        FPS = f"{(1 / (t2 - t1)):4.1f} fps"
        t1 = t2
        cv2.putText(FaceImg, FPS, (TX, TY2), FONT2, 1.5, COL2, 2)

        # Resize the final image pixels to match DISPLAY_SCALE
        if DISPLAY_SCALE != 1.0:
            new_w = int(ImgW2 * DISPLAY_SCALE)
            new_h = int(ImgH2 * DISPLAY_SCALE)
            FaceImg = cv2.resize(FaceImg, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

        cv2.imshow(WINDOW_NAME, FaceImg)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

except KeyboardInterrupt:
    print("\n\nFace detection program is done!!!")

LogiC270.release()
cv2.destroyAllWindows()
