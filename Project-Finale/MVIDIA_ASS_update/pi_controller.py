"""ECE 350 MVIDIA ASS: camera detection, HTTP communication and GPIO FSM.
AI-assisted integration of the team's GPIO and instructor OpenCV examples.
GPIO numbers are BCM, not physical header numbers.
"""
import argparse
import json
import os
import time
from urllib.request import Request, urlopen

BASE = os.environ.get('ASS_URL', 'http://127.0.0.1:8000').rstrip('/')
TOKEN = os.environ.get('PI_API_TOKEN', '')
POLL = 0.5
REARM_SECONDS = 2.0


def api(path, body=None):
    headers = {'Authorization': 'Bearer ' + TOKEN}
    payload = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        payload = json.dumps(body).encode()
    with urlopen(Request(BASE + path, data=payload, headers=headers), timeout=20 if path == '/api/trigger' else 3) as response:
        return json.load(response)


class Outputs:
    def __init__(self):
        from gpiozero import LED, PWMOutputDevice, Buzzer
        self.green = LED(int(os.environ.get('GREEN_GPIO', '17')))
        self.yellow = LED(int(os.environ.get('YELLOW_GPIO', '27')))
        self.red = LED(int(os.environ.get('RED_GPIO', '22')))
        pin = int(os.environ.get('BUZZER_GPIO', '18'))
        self.passive = os.environ.get('BUZZER_TYPE', 'passive') == 'passive'
        self.buzzer = PWMOutputDevice(pin, frequency=1000) if self.passive else Buzzer(pin)
        self.state = None

    def set(self, state):
        if self.state == state:
            return
        self.green.off()
        self.yellow.off()  # Stops the background blink.
        self.red.off()
        self.buzzer.off()
        if state == 'SAFE':
            self.green.on()
        elif state == 'WARNING':
            self.yellow.blink(on_time=0.5, off_time=0.5, background=True)
        elif state == 'ALARM':
            self.red.on()
            if self.passive:
                self.buzzer.value = 0.5
            else:
                self.buzzer.on()
        self.state = state
        print('Hardware state:', state, flush=True)

    def close(self):
        for device in (self.green, self.yellow, self.red, self.buzzer):
            device.off()
            device.close()


def hardware_test():
    outputs = Outputs()
    try:
        for state in ('SAFE', 'WARNING', 'ALARM', 'SAFE'):
            outputs.set(state)
            time.sleep(3)
    finally:
        outputs.close()


def run(headless=False):
    import cv2
    if not TOKEN:
        raise RuntimeError('Set PI_API_TOKEN to the same value as the server.')
    cascade_path = os.environ.get('CASCADE_PATH', 'haarcascade_frontalface_alt.xml')
    cascade = cv2.CascadeClassifier(cascade_path)
    if cascade.empty():
        raise RuntimeError('Cannot load Haar cascade: ' + cascade_path)
    camera = cv2.VideoCapture(int(os.environ.get('CAMERA_INDEX', '0')))
    if not camera.isOpened():
        camera.release()
        raise RuntimeError('Cannot open camera.')
    outputs = None
    armed = True
    clear_since = None
    next_poll = 0.0
    server_state = 'UNKNOWN'
    try:
        outputs = Outputs()
        while True:
            ok, frame = camera.read()
            if not ok:
                outputs.set('ALARM')
                print('Camera read failed; alarm remains active until stopped.')
                while True:
                    time.sleep(1)
            # Based on the instructor's half-resolution grayscale detection.
            half = cv2.resize(frame, None, fx=0.5, fy=0.5)
            gray = cv2.cvtColor(half, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            detected = len(faces) > 0
            now = time.monotonic()
            if detected:
                clear_since = None
            elif clear_since is None:
                clear_since = now
            if now >= next_poll:
                next_poll = now + POLL
                try:
                    status = api('/api/status')
                    server_state = status['status']
                    if server_state == 'VERIFIED':
                        outputs.set('SAFE')
                        armed = False
                        clear_since = None
                        api('/api/ack', {'id': status['id']})
                        server_state = 'IDLE'
                    elif server_state == 'IDLE':
                        outputs.set('SAFE')
                        if not armed and clear_since is not None and now - clear_since >= REARM_SECONDS:
                            armed = True
                    elif server_state == 'PENDING':
                        outputs.set('WARNING')
                        armed = False
                        clear_since = None
                    else:
                        outputs.set('ALARM')
                        armed = False
                        clear_since = None
                except Exception as exc:
                    outputs.set('ALARM')
                    server_state = 'UNKNOWN'
                    armed = False
                    clear_since = None
                    print('Status/ack failed:', exc, flush=True)
            if server_state == 'IDLE' and armed and detected:
                armed = False
                outputs.set('WARNING')
                try:
                    api('/api/trigger', {})
                    server_state = 'PENDING'
                except Exception as exc:
                    outputs.set('ALARM')
                    server_state = 'UNKNOWN'
                    print('Trigger failed:', exc, flush=True)
                next_poll = 0.0
            if not headless:
                for x, y, w, h in faces:
                    cv2.rectangle(half, (x, y), (x+w, y+h), (0, 255, 255), 2)
                cv2.putText(half, outputs.state or 'STARTING', (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (255, 255, 255), 2)
                cv2.imshow('MVIDIA ASS - Face Detection', half)
                if cv2.waitKey(1) & 0xff == ord('q'):
                    break
    except KeyboardInterrupt:
        pass
    finally:
        camera.release()
        if not headless:
            cv2.destroyAllWindows()
        if outputs is not None:
            outputs.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--gpio-test', action='store_true')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--owner-reset', action='store_true')
    args = parser.parse_args()
    if args.gpio_test:
        hardware_test()
    elif args.owner_reset:
        if not TOKEN:
            raise RuntimeError('Set PI_API_TOKEN first.')
        status = api('/api/status')
        if status['status'] != 'ALARM':
            raise RuntimeError('No active server alarm to reset.')
        print(api('/api/owner-reset', {'id': status['id']}))
    else:
        run(args.headless)
