Final project builds 


export ALERT_EMAIL="mvidiacode@gmail.com"
export SMTP_HOST="smtp.gmail.com"
export SMTP_PORT="587"
export SMTP_USER="mvidiacode@gmail.com"
export SMTP_PASSWORD="YOUR_WORKING_APP_PASSWORD"
export SMTP_FROM="mvidiacode@gmail.com"

export PI_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"

export HOST="0.0.0.0"
export PIN_LIFETIME_SECONDS="60"
export ENABLE_SIMULATION="true"
