"""ECE 350 MVIDIA ASS: camera detection, HTTP communication and GPIO FSM.
AI-assisted integration of the team's GPIO and instructor OpenCV examples.
GPIO numbers are BCM, not physical header numbers.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import time
from threading import RLock, Timer, Event, Thread
from urllib.request import Request, urlopen

# Read runtime configuration from the environment so secrets stay outside the source code.
BASE = os.environ.get('ASS_URL', 'http://127.0.0.1:8000').rstrip('/')
TOKEN = os.environ.get('PI_API_TOKEN', '')
POLL = 0.5
REARM_SECONDS = 2.0


# Send an authenticated HTTP request to the backend; a body makes this a POST request.
def api(path, body=None):
    headers = {'Authorization': 'Bearer ' + TOKEN}
    payload = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        payload = json.dumps(body).encode()
    # Allow extra time for trigger requests because the backend sends an email.
    with urlopen(Request(BASE + path, data=payload, headers=headers), timeout=20 if path == '/api/trigger' else 3) as response:
        return json.load(response)


# Manage all physical outputs and the timed servo lock in one class.
class Outputs:
    def __init__(self):
        from gpiozero import LED, PWMOutputDevice, Buzzer, AngularServo
        # Reject a servo pin that is already assigned to an LED or buzzer.
        servo_pin = int(os.environ.get('SERVO_GPIO', '12'))
        used = [int(os.environ.get(k, d)) for k, d in (('GREEN_GPIO', '17'), ('YELLOW_GPIO', '27'), ('RED_GPIO', '22'), ('BUZZER_GPIO', '18'))]
        if servo_pin in used:
            raise ValueError('Servo GPIO conflicts with an existing output.')
        # Read and validate the mechanical lock positions and unlock duration.
        self.lock_angle = float(os.environ.get('LOCK_ANGLE', '0'))
        self.unlock_angle = float(os.environ.get('UNLOCK_ANGLE', '90'))
        self.unlock_seconds = float(os.environ.get('UNLOCK_SECONDS', '5'))
        if not (0 <= self.lock_angle <= 180 and 0 <= self.unlock_angle <= 180 and self.lock_angle != self.unlock_angle and 0 < self.unlock_seconds <= 60):
            raise ValueError('Invalid servo angles or unlock duration.')
        # Initialize the three state LEDs and select the appropriate buzzer driver.
        self.green = LED(int(os.environ.get('GREEN_GPIO', '17')))
        self.yellow = LED(int(os.environ.get('YELLOW_GPIO', '27')))
        self.red = LED(int(os.environ.get('RED_GPIO', '22')))
        pin = int(os.environ.get('BUZZER_GPIO', '18'))
        self.passive = os.environ.get('BUZZER_TYPE', 'passive') == 'passive'
        self.buzzer = PWMOutputDevice(pin, frequency=1000) if self.passive else Buzzer(pin)
        # The event lets the alarm thread stop promptly when the state changes.
        self._alarm_stop = Event()
        self._alarm_thread = None
        # Servo settings adapted from ECE 350 Lab 3.
        self.servo = AngularServo(servo_pin, min_angle=0, max_angle=180,
                                  min_pulse_width=0.0005, max_pulse_width=0.0025,
                                  initial_angle=self.lock_angle)
        # Use a reentrant lock because timer callbacks and the main loop can both control the servo.
        self._lock = RLock()
        self._timer = None
        self._generation = 0
        self.locked = True
        self.state = None

    # Cancel any previous unlock timer and command the servo to the locked position.
    def lock_door(self):
        with self._lock:
            # Invalidate older timer callbacks so they cannot interfere with a later unlock.
            self._generation += 1
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            self.servo.angle = self.lock_angle
            self.locked = True

    # Grant temporary access and schedule an automatic relock without blocking the main loop.
    def unlock_door(self):
        with self._lock:
            self.lock_door()
            self.servo.angle = self.unlock_angle
            self.locked = False
            generation = self._generation
            # Capture the generation number to ignore a callback from a superseded timer.
            def relock():
                with self._lock:
                    if generation == self._generation:
                        self.lock_door()
                        print('Door: LOCKED', flush=True)
            self._timer = Timer(self.unlock_seconds, relock)
            self._timer.daemon = True
            self._timer.start()
            print('Door: UNLOCKED (temporary)', flush=True)

    # Play the passive buzzer melody repeatedly on a background thread.
    def _play_alarm(self):
        # Happy Birthday, transposed to a higher register for a piezo buzzer.
        # Each pair is frequency (Hz), duration in beats.
        melody = (
            (784, .75), (784, .25), (880, 1), (784, 1), (1047, 1), (988, 2),
            (784, .75), (784, .25), (880, 1), (784, 1), (1175, 1), (1047, 2),
            (784, .75), (784, .25), (1568, 1), (1319, 1), (1047, 1), (988, 1), (880, 2),
            (1397, .75), (1397, .25), (1319, 1), (1047, 1), (1175, 1), (1047, 2),
        )
        # A beat sets the tempo; the frequency multiplier selects the higher pitch.
        beat = 0.36
        try:
            while not self._alarm_stop.is_set():
                for frequency, beats in melody:
                    if self._alarm_stop.is_set():
                        return
                    # Generate the current note with a 50 percent duty cycle.
                    self.buzzer.frequency = frequency*3
                    self.buzzer.value = 0.5
                    # Use interruptible waits so an alarm can stop before the melody finishes.
                    if self._alarm_stop.wait(beat * beats * 0.9):
                        return
                    self.buzzer.off()
                    if self._alarm_stop.wait(beat * beats * 0.1):
                        return
                if self._alarm_stop.wait(0.5):
                    return
        # Silence the buzzer even if playback exits early.
        finally:
            self.buzzer.off()

    # Signal the playback thread, wait for it to finish, then silence the output.
    def _stop_alarm(self):
        self._alarm_stop.set()
        if self._alarm_thread is not None:
            self._alarm_thread.join()
            self._alarm_thread = None
        self.buzzer.off()

    # Apply the finite state machine output mapping and avoid restarting unchanged states.
    def set(self, state):
        # Any non-safe state must command the door to lock.
        if state != 'SAFE' and (self.state != state or not self.locked):
            self.lock_door()
        if self.state == state:
            return
        self.green.off()
        self.yellow.off()  # Stops the background blink.
        self.red.off()
        self._stop_alarm()
        # SAFE is green, WARNING flashes yellow, and ALARM is red with sound.
        if state == 'SAFE':
            self.green.on()
        elif state == 'WARNING':
            self.yellow.blink(on_time=0.5, off_time=0.5, background=True)
        elif state == 'ALARM':
            self.red.on()
            if self.passive:
                self._alarm_stop.clear()
                self._alarm_thread = Thread(target=self._play_alarm, daemon=True)
                self._alarm_thread.start()
            else:
                self.buzzer.on()
        self.state = state
        print('Hardware state:', state, flush=True)

    # Stop background activity and release GPIO resources when the program exits.
    def close(self):
        self._stop_alarm()
        self.lock_door()
        time.sleep(0.5)
        self.servo.close()
        for device in (self.green, self.yellow, self.red, self.buzzer):
            device.off()
            device.close()


# Exercise hardware independently of the camera and network.
def hardware_test():
    outputs = Outputs()
    try:
        for state in ('SAFE', 'WARNING', 'ALARM', 'SAFE'):
            outputs.set(state)
            time.sleep(12 if state == 'ALARM' else 3)
        outputs.unlock_door()
        time.sleep(outputs.unlock_seconds + 0.5)
    finally:
        outputs.close()


# Main controller: detect people, poll the backend, and drive the physical state machine.
def run(headless=False):
    import cv2
    from mp_palmdet import MPPalmDet
    if not TOKEN:
        raise RuntimeError('Set PI_API_TOKEN to the same value as the server.')
    # Load the Haar cascade used for face detection.
    cascade_path = os.environ.get('CASCADE_PATH', 'haarcascade_frontalface_alt.xml')
    cascade = cv2.CascadeClassifier(cascade_path)
    if cascade.empty():
        raise RuntimeError('Cannot load Haar cascade: ' + cascade_path)
    # Load the ONNX palm model relative to the controller file.
    model_path = Path(__file__).resolve().parent / 'models' / 'palm_detection.onnx'
    palm_detector = MPPalmDet(str(model_path))
    # One background inference at a time; no queued camera frames.
    hand_interval = max(0.1, float(os.environ.get('HAND_INTERVAL', '0.5')))
    # Open the configured camera and fail early if it is unavailable.
    camera = cv2.VideoCapture(int(os.environ.get('CAMERA_INDEX', '0')))
    if not camera.isOpened():
        camera.release()
        raise RuntimeError('Cannot open camera.')
    # Track whether a new detection may trigger another verification event.
    outputs = None
    armed = True
    clear_since = None
    next_poll = 0.0
    server_state = 'UNKNOWN'
    # Use one worker thread to avoid blocking the main loop during palm inference.
    worker = ThreadPoolExecutor(max_workers=1)
    pending = None
    next_hand = 0.0
    hand_boxes = []
    hand_sample_time = None
    submitted_at = 0.0
    try:
        outputs = Outputs()
        # Capture frames continuously while checking for security events.
        while True:
            ok, frame = camera.read()
            if not ok:
                # A camera failure activates the local alarm until the program is stopped.
                outputs.set('ALARM')
                print('Camera read failed; alarm remains active until stopped.')
                while True:
                    time.sleep(1)
            # Based on the instructor's half-resolution grayscale detection.
            half = cv2.resize(frame, None, fx=0.5, fy=0.5)
            gray = cv2.cvtColor(half, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            now = time.monotonic()

            # AI-assisted integration: OpenCV Zoo MPPalmDet helper.
            # https://github.com/opencv/opencv_zoo/tree/main/models/palm_detection_mediapipe
            # Use the same half-size image as face detection; copy before drawing.
            # Collect the completed inference result without blocking on an unfinished task.
            if pending is not None and pending.done():
                try:
                    hand_boxes = pending.result()
                except Exception as exc:
                    outputs.set('ALARM')
                    print('Palm detection failed:', exc, flush=True)
                    print('Stop the controller and use the face-only backup.')
                    while True:
                        time.sleep(1)
                hand_sample_time = submitted_at
                pending = None
                next_hand = now + hand_interval
            # Submit only when the previous inference is finished and the interval has elapsed.
            if pending is None and now >= next_hand:
                submitted_at = now
                pending = worker.submit(palm_detector.infer, half.copy())

            # Do not rearm on an untested or stale hand-detection result.
            hand_fresh = hand_sample_time is not None and now - hand_sample_time <= 3.0
            # Either a face or a recent palm detection can indicate someone is present.
            detected = len(faces) > 0 or (hand_fresh and len(hand_boxes) > 0)
            # Require a clear camera view before rearming; stale results cannot establish absence.
            if detected or not hand_fresh:
                clear_since = None
            elif clear_since is None:
                clear_since = now
            # Poll the server periodically rather than on every captured frame.
            if now >= next_poll:
                next_poll = now + POLL
                try:
                    status = api('/api/status')
                    server_state = status['status']
                    # A verified PIN is acknowledged before temporarily unlocking the door.
                    if server_state == 'VERIFIED':
                        outputs.set('SAFE')
                        armed = False
                        clear_since = None
                        api('/api/ack', {'id': status['id']})
                        server_state = 'IDLE'
                        outputs.unlock_door()  # Only a verified PIN grants access.
                    # When idle, rearm only after the required clear interval has elapsed.
                    elif server_state == 'IDLE':
                        outputs.set('SAFE')
                        if not armed and clear_since is not None and now - clear_since >= REARM_SECONDS:
                            armed = True
                    # Keep the system disarmed while a verification request is pending.
                    elif server_state == 'PENDING':
                        outputs.set('WARNING')
                        armed = False
                        clear_since = None
                    else:
                        outputs.set('ALARM')
                        armed = False
                        clear_since = None
                # Fail safely if the backend cannot be reached or an acknowledgement fails.
                except Exception as exc:
                    outputs.set('ALARM')
                    server_state = 'UNKNOWN'
                    armed = False
                    clear_since = None
                    print('Status/ack failed:', exc, flush=True)
            # Send only one trigger per armed detection and never trigger while the door is unlocked.
            if server_state == 'IDLE' and armed and detected and outputs.locked:
                armed = False
                outputs.set('WARNING')
                try:
                    # The backend creates the PIN and sends the email; the controller handles the resulting state.
                    api('/api/trigger', {})
                    server_state = 'PENDING'
                except Exception as exc:
                    outputs.set('ALARM')
                    server_state = 'UNKNOWN'
                    print('Trigger failed:', exc, flush=True)
                next_poll = 0.0
            # Draw detection boxes and status information only when a preview is requested.
            if not headless:
                for x, y, w, h in faces:
                    cv2.rectangle(half, (x, y), (x+w, y+h), (0, 255, 255), 2)
                # Display palm boxes only while their inference result is recent.
                if hand_fresh:
                    for hand in hand_boxes:
                        x1, y1, x2, y2 = map(int, hand[:4])
                        cv2.rectangle(half, (x1, y1), (x2, y2), (0, 255, 0), 2)
                        cv2.putText(half, 'HAND', (x1, max(15, y1-5)),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)
                cv2.putText(half, f'Faces: {len(faces)} | Hands: {len(hand_boxes) if hand_fresh else "?"}',
                            (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                cv2.putText(half, outputs.state or 'STARTING', (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
                cv2.putText(half, 'LOCKED' if outputs.locked else 'UNLOCKED',
                            (10, 70), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                cv2.imshow('MVIDIA ASS - Face and Hand Detection', half)
                # Allow the operator to exit the preview with Q.
                if cv2.waitKey(1) & 0xff == ord('q'):
                    break
    except KeyboardInterrupt:
        pass
    # Clean up the camera, worker and GPIO outputs on exit.
    finally:
        worker.shutdown(wait=False, cancel_futures=True)
        camera.release()
        if not headless:
            cv2.destroyAllWindows()
        if outputs is not None:
            outputs.close()


# Command-line modes support hardware testing, headless operation and owner alarm reset.
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gpio-test', action='store_true')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--owner-reset', action='store_true')
    args = parser.parse_args()
    if args.gpio_test:
        hardware_test()
    # Owner reset clears a server alarm without granting access to the door.
    elif args.owner_reset:
        if not TOKEN:
            raise RuntimeError('Set PI_API_TOKEN first.')
        status = api('/api/status')
        if status['status'] != 'ALARM':
            raise RuntimeError('No active server alarm to reset.')
        print(api('/api/owner-reset', {'id': status['id']}))
    else:
        run(args.headless)
