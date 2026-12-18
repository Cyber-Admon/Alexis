# Alexis

Alexis is a commercial real estate assistant that handles enquiries on WhatsApp and can continue the conversation over a phone call. It answers questions about available properties, records what a prospect needs and passes recent messages to a voice assistant when the prospect asks for a callback.

**Example** · A prospect asks about warehouse space in Kent, mentions they need 50,000 square feet and then writes, "Can you call me about that property?" Alexis sends the recent exchange to Vapi so the voice assistant can pick up the discussion without asking the prospect to repeat the brief.

## How the handoff works

1. A WhatsApp provider posts the sender's number and message to `/whatsapp`. Flask saves the message in SQLite.
2. Alexis sends the prospect's name, the sample listings and recent chat history to GPT-4o mini. The model can include action markers in its reply.
3. Flask processes those markers to update the prospect's name, save property requirements or request a call. It returns the text reply as TwiML.
4. For a callback, Alexis passes the sender's number and the last five chat entries to Vapi. The voice assistant uses GPT-4o to discuss the requirements and a possible viewing.

The prototype uses three listings defined in [app.py](app.py). The voice assistant can discuss a viewing, but calendar booking requires a separate integration.

## Run locally

Use Python 3.11 or 3.12 and an OpenAI API key. You can test the text webhook locally before connecting a WhatsApp sender or configuring Vapi.

### 1. Set up the environment

```sh
git clone https://github.com/Cyber-Admon/Alexis.git
cd Alexis
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS or Linux, or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell.

Install the four direct dependencies used by the application. The versions below come from [requirements.txt](requirements.txt), which also contains packages for other tools.

```sh
python -m pip install Flask==3.0.3 openai==2.3.0 python-dotenv==1.1.1 requests==2.32.5
```

### 2. Configure the API keys

Create a file named `.env` beside `app.py`. Fill in the OpenAI key first. Leave the Vapi settings empty until you want to test outbound calls.

```dotenv
OPENAI_API_KEY=
VAPI_PRIVATE_KEY=
VAPI_PHONE_NUMBER_ID=
```

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Generates WhatsApp replies and action markers. |
| `VAPI_PRIVATE_KEY` | Authorises outbound call requests to Vapi. |
| `VAPI_PHONE_NUMBER_ID` | Identifies the outbound number in Vapi. Use its ID, not the phone number itself. |

Keep `.env` out of version control. Run `git check-ignore -v .env` to confirm Git ignores it. If the command prints nothing, save `.gitignore` as UTF-8 and add `.env` on its own line.

### 3. Start the server

```sh
python app.py
```

The app creates any missing tables in `kidder.db` and starts Flask on port `8000`. To test with an empty database, run the app from a fresh working directory using the full path to `app.py`. The database path is relative to the current working directory.

### 4. Send a test enquiry

In a second terminal, run this command with curl. In Windows PowerShell, use `curl.exe`.

```sh
curl -X POST http://127.0.0.1:8000/whatsapp --data-urlencode "From=whatsapp:+12025550123" --data-urlencode "Body=Hi, I'm Sam. Do you have warehouse space in Kent?"
```

This makes an OpenAI API request. The response should contain a `<Response>` element with a `<Message>` inside it. Repeat the request with the same `From` value and a different question to test conversational context.

## Connect WhatsApp and voice

For a WhatsApp test, use a Twilio WhatsApp Sandbox or a compatible sender. Configure its incoming message webhook to send an HTTP `POST` to your HTTPS endpoint at `/whatsapp`. The handler expects form fields named `From` and `Body`.

For a voice test, set both Vapi variables, restart the app and send "Can you call me about this listing?" from a number you control. Check the server log for the Vapi response. A WhatsApp acknowledgement alone does not confirm that the call connected.

> **Before exposing the webhook:** The current handler accepts the sender number from the request and relies on a model-generated marker to initiate calls. Verify the provider's request signature and enforce explicit callback consent in application code before enabling public traffic. Outbound calls can incur charges.

## Data and customisation

| Table | What Alexis stores |
| --- | --- |
| `users` | Phone number, name and creation time. |
| `leads` | The latest saved five-entry conversation excerpt and lead status, keyed by phone number. |
| `chats` | Individual user and assistant messages in conversation order. |

Run `python view_db.py` from the directory containing the database to print users and leads. Use synthetic data for demos. The database and application logs can contain phone numbers and message text.

To adapt Alexis to another brokerage, update `ACTIVE_LISTINGS`, the chat instructions in `ask_alexis()`, and the voice instructions and greeting in `make_vapi_call()`. The brokerage name appears in both the chat and voice prompts.

