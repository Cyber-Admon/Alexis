import os
import sqlite3
import requests
from flask import Flask, request, Response
from openai import OpenAI
from dotenv import load_dotenv

# 1. CONFIGURATION
load_dotenv()
app = Flask(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Load Vapi Keys
VAPI_PRIVATE_KEY = os.getenv("VAPI_PRIVATE_KEY")
VAPI_PHONE_NUMBER_ID = os.getenv("VAPI_PHONE_NUMBER_ID")

DB_FILE = "kidder.db"

# ==========================================
# 2. DATA & HELPERS
# ==========================================
CONTACT_INFO = """
Senior Broker: Brett McDermott
Phone: (206) 555-0199
Email: brett.mcdermott@kidder.com
"""

ACTIVE_LISTINGS = """
1. INDUSTRIAL: 50,000 SF Distribution Center. Kent, WA. $1.10/SF.
2. OFFICE: 12,000 SF Class A. Downtown Seattle. $48/SF.
3. RETAIL: 3,500 SF Corner Unit. Portland Pearl District. $35/SF.
"""

def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS users 
                     (phone TEXT PRIMARY KEY, name TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)''')
        c.execute('''CREATE TABLE IF NOT EXISTS leads 
                     (phone TEXT PRIMARY KEY, requirements TEXT, status TEXT DEFAULT 'new')''')
        c.execute('''CREATE TABLE IF NOT EXISTS chats 
                     (id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT, role TEXT, content TEXT)''')
        conn.commit()

def get_user_profile(phone):
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT name FROM users WHERE phone = ?", (phone,))
        user_row = cur.fetchone()
        cur.execute("SELECT requirements FROM leads WHERE phone = ?", (phone,))
        lead_row = cur.fetchone()

        if user_row:
            return {"name": user_row["name"], "requirements": lead_row["requirements"] if lead_row else None}
        else:
            conn.execute("INSERT INTO users (phone, name) VALUES (?, ?)", (phone, "Unknown"))
            conn.commit()
            return {"name": "Unknown", "requirements": None}

def update_user_name(phone, name):
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("UPDATE users SET name = ? WHERE phone = ?", (name, phone))

def save_lead_requirements(phone, specs):
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("INSERT OR REPLACE INTO leads (phone, requirements, status) VALUES (?, ?, 'qualified')", (phone, specs))

def save_chat(phone, role, content):
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("INSERT INTO chats (phone, role, content) VALUES (?, ?, ?)", (phone, role, content))

def get_chat_history(phone, limit=6):
    with sqlite3.connect(DB_FILE) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("SELECT role, content FROM chats WHERE phone = ? ORDER BY id ASC", (phone,))
        rows = cur.fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in rows][-limit:]

# ==========================================
# 3. VAPI CALL FUNCTION
# ==========================================
def make_vapi_call(user_phone, context_summary):
    url = "https://api.vapi.ai/call"
    headers = {
        "Authorization": f"Bearer {VAPI_PRIVATE_KEY}", 
        "Content-Type": "application/json"
    }
    
    # We teach the Voice Bot what just happened in the text chat
    system_prompt_for_voice = f"""
    You are Alexis from Kidder Mathews. You are calling {user_phone}.
    CONTEXT FROM WHATSAPP: {context_summary}
    GOAL: Discuss these details and book a viewing with Brett.
    """

    payload = {
        "phoneNumberId": VAPI_PHONE_NUMBER_ID,
        "customer": {"number": user_phone},
        "assistant": {
            "firstMessage": "Hi, this is Alexis calling from Kidder Mathews. I have your requirements here. Do you have a minute?",
            "model": {
                "provider": "openai", 
                "model": "gpt-4o",
                "messages": [{"role": "system", "content": system_prompt_for_voice}]
            }
        }
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers)
        print(f"📞 CALL STATUS: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ CALL ERROR: {e}")

# ==========================================
# 4. ALEXIS BRAIN (Now with Call Powers)
# ==========================================
def ask_alexis(user_phone, user_message):
    profile = get_user_profile(user_phone)
    history = get_chat_history(user_phone)
    current_name = profile['name'] if profile['name'] != "Unknown" else "UNKNOWN"
    
    system_prompt = f"""
    You are 'Alexis', Support Agent at Kidder Mathews (kidder.com).
    USER: {current_name} ({user_phone})
    INVENTORY: {ACTIVE_LISTINGS}

    RULES:
    1. TONE: Warm, concise (2-3 sentences), professional.
    2. CAPTURE NAME: If 'UNKNOWN', ask for it. Output: [SET_NAME: Name]
    3. CAPTURE SPECS: If they give requirements, output: [SAVE_SPECS]
    4. TRIGGER CALL: If the user explicitly asks to "call", "speak", or "hear voice", output: [TRIGGER_CALL]
       (Do NOT output this unless they ask for it).
    """

    messages = [{"role": "system", "content": system_prompt}] + history + [{"role": "user", "content": user_message}]

    try:
        completion = client.chat.completions.create(
            model="gpt-4o-mini", messages=messages, max_tokens=150
        )
        return completion.choices[0].message.content
    except Exception as e:
        print(f"AI Error: {e}")
        return "I'm having trouble connecting right now."

# ==========================================
# 5. FLASK SERVER
# ==========================================
@app.route("/whatsapp", methods=['POST'])
def whatsapp():
    user_phone = request.values.get('From', '').replace('whatsapp:', '')
    user_message = request.values.get('Body', '').strip()
    print(f"📩 {user_phone}: {user_message}")

    save_chat(user_phone, "user", user_message)
    raw_reply = ask_alexis(user_phone, user_message)
    clean_reply = raw_reply

    # --- COMMAND PROCESSING ---
    if "[SET_NAME:" in raw_reply:
        start = raw_reply.find("[SET_NAME:") + 10
        end = raw_reply.find("]", start)
        new_name = raw_reply[start:end].strip()
        update_user_name(user_phone, new_name)
        clean_reply = raw_reply.replace(f"[SET_NAME: {new_name}]", "").strip()

    if "[SAVE_SPECS]" in raw_reply:
        # Save context
        history = get_chat_history(user_phone, limit=5)
        summary = " | ".join([m['content'] for m in history])
        save_lead_requirements(user_phone, summary)
        clean_reply = raw_reply.replace("[SAVE_SPECS]", "").strip()

    if "[TRIGGER_CALL]" in raw_reply:
        # 1. Get context for the voice bot
        history = get_chat_history(user_phone, limit=5)
        summary = " | ".join([m['content'] for m in history])
        
        # 2. Trigger the call
        make_vapi_call(user_phone, summary)
        
        # 3. Clean up the text message
        clean_reply = raw_reply.replace("[TRIGGER_CALL]", "").strip()
        if len(clean_reply) < 5:
            clean_reply = "I'm calling you now to discuss the details!"

    save_chat(user_phone, "assistant", clean_reply)
    return Response(f"<Response><Message>{clean_reply}</Message></Response>", mimetype='application/xml')

if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=8000)