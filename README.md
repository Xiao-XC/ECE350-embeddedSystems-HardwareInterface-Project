# Automatic Security System (ASS) — ECE 350 Fall 2026

**Team Name:** MVIDIA

**Team Members:** Tom Chen, Jake Yurasko

**Course:** ECE 350 — Embedded Systems and Hardware Interfaces

---

## 1. Executive Summary & Value Proposition

> **Value Statement:** *Our security system helps property owners by providing an automated security and verification device that increases safety through real-time detection, remote authentication, and audiovisual alerts.*

### Project Summary

The **Automatic Security System (ASS)** is an interactive, Raspberry Pi-based property security prototype designed to automatically detect human presence, notify property owners, and deter unauthorized entry into restricted areas.

The system utilizes a USB camera and OpenCV facial detection to continuously monitor a designated area. When a face is detected, the system transitions from a safe standby state (**Green LED**) to a warning state (**Flashing Yellow LED**).

During the warning state, the system generates a randomized four-digit verification code and sends it to the registered user's email address. The user can access a dedicated web application through a phone or computer and enter the verification code to confirm that the detected presence is authorized.

If the correct verification code is entered before the countdown expires, the web application communicates the successful authentication to the Raspberry Pi, returning the hardware to its safe state.

If authentication is unsuccessful within the designated time limit, the system transitions into an active alarm state (**Red LED and Buzzer**), providing visual and auditory alerts.

An LCD screen is also planned to provide local feedback, including system status and the remaining authentication time.

### Project Objectives

- Implement real-time facial detection using OpenCV.
- Develop a three-state finite state machine for security monitoring.
- Integrate physical hardware with a web-based application.
- Implement randomized email-based verification codes.
- Enable remote authentication through a phone or computer.
- Provide visual and auditory feedback through LEDs, a buzzer, and an LCD.
- Record security events and authentication results.

### Stakeholders & Value Creation

Aligned with the ECE 350 Value Creation & Entrepreneurial Mindset framework of **Curiosity, Connections, and Creating Value**, this project delivers multidimensional value:

- **Primary Stakeholders:** Homeowners, residents, property owners, and security personnel.
- **Risk Reduction & Safety Value:** Automatically detects potential unauthorized entry and provides immediate notifications and audiovisual alerts.
- **User & Stakeholder Value:** Allows authorized individuals to remotely verify their presence and prevent unnecessary alarms.
- **Technical & Functional Value:** Integrates computer vision, GPIO hardware control, finite state machines, network communication, email services, and web development into a single embedded system.
- **Accessibility & Convenience:** Provides a browser-based authentication interface without requiring users to install a dedicated mobile application.

---

## 2. System Architecture

The system consists of five interconnected subsystems.

| Subsystem | Function |
| :--- | :--- |
| Computer Vision | Detects human faces using a USB camera and OpenCV |
| Embedded Controller | Executes state-machine logic and controls hardware through GPIO |
| Email Authentication | Generates and delivers randomized verification codes |
| Web Application | Receives and verifies user-entered authentication codes |
| Hardware Feedback | Communicates system status through LEDs, a buzzer, and a planned LCD |

The Raspberry Pi acts as the central controller connecting the physical hardware, computer vision software, and web application.

---

## 3. System State Workflow

The Automatic Security System operates using a three-state finite state machine (FSM).

### State 0 — SAFE / STANDBY

- Green LED: ON
- Yellow LED: OFF
- Red LED: OFF
- Buzzer: OFF
- LCD: Displays SAFE status (planned)
- Camera: Continuously monitors the designated area.

When a face is detected, the system transitions to State 1.

### State 1 — WARNING / AUTHENTICATION

- Green LED: OFF
- Yellow LED: Flashing repeatedly
- Red LED: OFF
- Buzzer: OFF
- LCD: Displays authentication countdown (planned)
- A randomized four-digit verification code is generated.
- An email containing the verification code is sent to the registered user.
- The web application waits for user authentication.

If the correct code is entered before the countdown expires, the system returns to State 0.

If the countdown expires or the maximum number of incorrect authentication attempts is reached, the system transitions to State 2.

### State 2 — ACTIVE ALARM

- Green LED: OFF
- Yellow LED: OFF
- Red LED: ON
- Buzzer: ON
- LCD: Displays ALARM ACTIVE (planned)
- The system alerts nearby individuals of a potential unauthorized intrusion.

An authorized reset mechanism is planned to return the system to its safe state.

### State Transition Table

| Current State | Condition | Next State |
| :--- | :--- | :--- |
| SAFE | No face detected | SAFE |
| SAFE | Face detected | WARNING |
| WARNING | Authentication pending | WARNING |
| WARNING | Correct verification code | SAFE |
| WARNING | Incorrect code with attempts remaining | WARNING |
| WARNING | Countdown expires | ALARM |
| WARNING | Maximum incorrect attempts reached | ALARM |
| ALARM | Authorized reset | SAFE |

### Hardware Output Table

| State | Green LED | Yellow LED | Red LED | Buzzer |
| :--- | :---: | :---: | :---: | :---: |
| SAFE | ON | OFF | OFF | OFF |
| WARNING | OFF | FLASHING | OFF | OFF |
| ALARM | OFF | OFF | ON | ON |

---

## 4. Email & Web Authentication

The authentication subsystem provides communication between the security system and the property owner.

### Authentication Process

1. The camera detects a human face.
2. The Raspberry Pi enters the warning state.
3. A randomized four-digit verification code is generated.
4. The code is sent to the registered user's email address.
5. The user opens the Automatic Security System web application.
6. The user enters the four-digit verification code.
7. The Python backend validates the submitted code.
8. If verification is successful, the Raspberry Pi receives an all-clear status and returns to the safe state.
9. If verification fails to occur within the allotted time, the system activates the alarm.

### Web Application Features

- Mobile-friendly authentication dashboard.
- Four-digit verification code input.
- Real-time system status.
- Authentication countdown timer.
- Incorrect-code validation.
- Successful authentication confirmation.
- Security event history.
- Raspberry Pi API communication.
- Simulated security events for software testing.

The existing web application uses a five-minute verification window and allows a maximum of five incorrect attempts. These parameters may be adjusted for the final classroom demonstration.

### Security Features

- Randomly generated, single-use verification codes.
- Time-limited authentication.
- Restricted authentication attempts.
- HMAC-SHA256 protection of stored verification codes.
- SQLite security event logging.
- Token-protected hardware trigger endpoint.
- Email credentials managed through environment variables in the integrated design.

---

## 5. Hardware Components & Bill of Materials

| Component | Quantity | Role in System |
| :--- | :---: | :--- |
| Raspberry Pi | 1 | Central embedded controller executing Python, computer vision, and GPIO control |
| Logitech C270 USB Camera | 1 | Captures live video for facial detection |
| Green LED | 1 | Indicates safe standby state |
| Yellow LED | 1 | Indicates pending authentication through repeated flashing |
| Red LED | 1 | Indicates active alarm state |
| Buzzer | 1 | Generates an audible alarm signal |
| LCD Screen | 1 | Planned display for system status and countdown |
| Current-Limiting Resistors | 3 | Protects LEDs and GPIO outputs |
| Breadboard | 1 | Supports circuit prototyping |
| Jumper Wires | Assorted | Connects hardware components to GPIO pins |
| Raspberry Pi Power Supply | 1 | Provides power to the embedded system |

---

## 6. Software Architecture & Technologies

### Programming Languages

| Language | Application |
| :--- | :--- |
| Python | Computer vision, hardware control, email delivery, backend server, and authentication logic |
| HTML | Web application structure |
| CSS | Web application appearance and responsive design |
| JavaScript | Interactive authentication and communication with the backend API |
| SQL | Security event storage and retrieval |

### Libraries & Technologies

| Library / Technology | Purpose |
| :--- | :--- |
| OpenCV (`cv2`) | Camera capture, image processing, and facial detection |
| Haar Cascade Classifier | Detection of frontal human faces |
| NumPy | Image and numerical processing |
| GPIO Zero (`gpiozero`) | Raspberry Pi hardware control |
| SMTP (`smtplib`) | Email verification code delivery |
| `secrets` | Secure random verification code generation |
| `threading` | Concurrent operations and background processing |
| `http.server` | Python-based web server |
| `sqlite3` | Persistent security event database |
| `hashlib` / `hmac` | Verification code protection |
| JSON | Data exchange between software components |
| HTTP / REST API | Communication between the web application and embedded controller |

---

## 7. Project File Structure

The project combines instructor-provided computer vision examples, custom hardware control software, email detection software, and a web-based authentication system.

| File | Description |
| :--- | :--- |
| `ECE350-prototype-project.py` | Initial GPIO hardware and security state prototype |
| `face_detect.py` | OpenCV facial detection implementation |
| `email_detection.py` | Facial detection and email notification prototype |
| `P500_CVcapture.py` | Instructor-provided camera capture reference |
| `P510_CVedge.py` | Instructor-provided image processing and edge detection reference |
| `app.py` | Python backend, authentication, email delivery, API, and database management |
| `app.js` | Web application interaction and API communication |
| `index.html` | Web application interface |
| `styles.css` | Web application styling and responsive layout |
| `test_app.py` | Automated backend and authentication tests |
| `.gitignore` | Excludes private data and unnecessary generated files |
| `README.md` | Project documentation |

The camera capture and edge detection programs serve as educational references for the computer vision subsystem. The facial detection, authentication, and hardware control components will be integrated into the final security system.

---

## 8. Engineering Concepts & Course Connections

The project demonstrates several engineering and embedded system concepts covered throughout ECE 350.

| Engineering Concept | Project Implementation |
| :--- | :--- |
| General-Purpose Input/Output (GPIO) | Controlling LEDs and the buzzer |
| Finite State Machines | Managing safe, warning, and alarm states |
| Timing & Synchronization | Authentication countdown and LED flashing |
| Computer Vision | Real-time facial detection |
| Digital Image Processing | Image resizing, grayscale conversion, and feature detection |
| Concurrent Programming | Camera monitoring and background email delivery |
| Network Communication | HTTP communication between the Raspberry Pi and web application |
| Hardware-Software Integration | Translating authentication results into physical hardware responses |
| User Interaction | Web authentication, visual indicators, and planned LCD feedback |
| Data Persistence | Recording security events and authentication results |

---

## 9. Testing & Verification

The following tests will be performed to validate the integrated prototype.

| Test | Expected Result |
| :--- | :--- |
| System initialization | Green LED activates |
| No face detected | System remains in safe state |
| Face detected | Yellow LED begins flashing |
| Email notification | User receives a randomized four-digit code |
| Correct verification code | System returns to safe state |
| Incorrect verification code | System remains in warning state while attempts remain |
| Authentication timeout | Red LED and buzzer activate |
| Maximum incorrect attempts | System enters active alarm state |
| Repeated face detection | No duplicate emails during the same security event |
| Authorized reset | Alarm is cleared and system returns to standby |
| Network or email failure | System reports the failure without incorrectly granting an all-clear |
| Security event logging | Event information appears in the web dashboard |

---

## 10. Software & Attribution Guidelines

Per ECE 350 Fall 2026 project requirements:

- **Core Libraries:** Python, GPIO Zero, OpenCV, NumPy, SMTP, SQLite, and applicable LCD driver libraries.
- **Instructor-Provided Code:** Camera capture, image processing, and facial detection examples.
- **External Resources:** Applicable library documentation, Adeept laboratory kit examples, and technical references.
- **Generative AI Assistance:** Used to assist with web application development, software integration, debugging, and project documentation.
- **Code Attribution:** External code, instructor-provided examples, and GenAI-assisted code segments will be documented through appropriate inline Python comments and source references.

---

## 11. Course Milestones & Evaluation Breakdown

- **Proposal & Team Signup:** October 21, 2026
- **Showcase Presentations (The MIX):** Wednesday, December 2, 2026 (Group 1) / Monday, December 7, 2026 (Group 2)

| Evaluation Category | Weight |
| :--- | :---: |
| Proposal (with Value Statement) | 2 pts |
| Overall Design (Functionality, complexity, craftsmanship, aesthetics, cable management, interaction, creativity) | 10 pts |
| Project Demonstration (Working prototype at The MIX) | 10 pts |
| Well-Commented Python Code (Including proper external/GenAI citations) | 4 pts |
| **Total** | **26 pts** |

---

## 12. Future Improvements

Potential extensions beyond the initial prototype include:

- Full-body human detection.
- Facial recognition for registered individuals.
- Multiple camera support.
- Remote access outside the local network.
- Mobile push notifications.
- Servo-controlled camera positioning.
- Automatic door-lock integration.
- Security image capture and event snapshots.
- Improved authentication and network security.

---

**Developed by Team MVIDIA**

**Automatic Security System (ASS)**

George Mason University — ECE 350 — Fall 2026
