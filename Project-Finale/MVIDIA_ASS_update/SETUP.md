# MVIDIA ASS integration prototype

Keep the original project as a backup. This package replaces the backend and public frontend and adds `pi_controller.py`. Do not copy old `data/` into this folder. Do not run the old email or GPIO programs simultaneously. Revoke the previously exposed Gmail app password if not already done.

## Windows web-only test
In PowerShell, configure the same SMTP variables that worked previously, plus `ENABLE_SIMULATION=true` and `PIN_LIFETIME_SECONDS=60`, then run `python app.py`. Open `http://localhost:8000/` manually. Test correct PIN, demo reset, timeout, demo alarm reset, and wrong PIN attempts. Run `python -m unittest test_app -v` to run mocked email tests.

## Raspberry Pi
Install `python3-opencv` and `python3-gpiozero` via apt if missing. Copy this entire folder to the Pi. Use the same SMTP settings in the server terminal, `HOST=0.0.0.0`, `ENABLE_SIMULATION=false`, and a private shared `PI_API_TOKEN`. Use the same token in the controller terminal. Launch `python3 app.py` and `python3 pi_controller.py` in separate terminals. Use `--headless` if running without a desktop. The controller defaults to a server on the same Pi. For a server on a different computer, set `ASS_URL` to its LAN address. Use a trusted LAN only; this development server is not internet-ready.

## Proposed BCM GPIO assignments (verify against actual circuit)
Green 17 (physical pin 11), yellow 27 (13), red 22 (15), buzzer 18 (12). Each LED needs its own series resistor (e.g. 330 ohms) and common ground. Verify the buzzer voltage/current and type before connecting; a driver may be necessary. Set GREEN_GPIO, YELLOW_GPIO, RED_GPIO, BUZZER_GPIO to override. Default BUZZER_TYPE=passive (PWM); set active for an active buzzer compatible with the circuit. Run `python3 pi_controller.py --gpio-test` before camera integration. It cycles safe, warning, alarm, safe.

Use `python3 pi_controller.py --owner-reset` in a terminal with the hardware token to clear a server alarm. The camera must observe no faces for two seconds before a new event can be triggered after a previous event. Network errors cause local alarm until communication returns; camera read failure causes alarm until the controller is stopped. LCD integration is not included: module and wiring are not known. The Haar cascade detects frontal faces, not all humans. No live camera, GPIO, or SMTP testing was performed in the generation environment.
