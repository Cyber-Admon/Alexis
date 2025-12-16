import os
import sqlite3
from flask import Flask, request, Response
from openai import OpenAI
from dotenv import load_dotenv

# 1. CONFIGURATION
load_dotenv()
app = Flask(__name__)
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
DB_FILE = "kidder.db"

# ==========================================
# 2. REAL ESTATE INVENTORY & CONTACT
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
4. LIFE SCIENCE: 25,000 SF Wet Lab. South San Francisco.
"""

# ==========================================
# 3. DATABASE LAYER
# ==========================================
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
# 4. ALEXIS BRAIN (Conversational but Concise)
# ==========================================
def ask_alexis(user_phone, user_message):
    profile = get_user_profile(user_phone)
    history = get_chat_history(user_phone)
    current_name = profile['name'] if profile['name'] != "Unknown" else "UNKNOWN"
    
    system_prompt = f"""
    You are 'Alexis', a professional Support Agent at Kidder Mathews (kidder.com).
    
    USER: {current_name} ({user_phone})
    
    OUR CONTACT:
    {CONTACT_INFO}

    INVENTORY:
    {ACTIVE_LISTINGS}

    GUIDELINES:
    1. TONE: Warm, helpful, and professional. Speak like a human agent, not a robot.
    2. LENGTH: Keep responses concise (approx 2-3 sentences). Avoid long paragraphs.
    3. RESIDENTIAL: If they ask for apartments/family housing, politely explain we strictly specialize in Commercial properties for businesses.
    4. ACTION: If they want to inspect or meet, share Brett McDermott's contact details naturally in the conversation.
    5. COMMANDS: 
       - If Name is 'UNKNOWN', ask for it. Then output: [SET_NAME: Name]
       - If they give requirements, output: [SAVE_SPECS]
    """

    messages = [{"role": "system", "content": system_prompt}] + history + [{"role": "user", "content": user_message}]

    try:
        completion = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=messages,
            max_tokens=150 # Increased slightly to allow for warmth
        )
        return completion.choices[0].message.content
    except Exception as e:
        print(f"AI Error: {e}")
        return "I'm having trouble connecting to the network right now."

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

    # COMMANDS
    if "[SET_NAME:" in raw_reply:
        start = raw_reply.find("[SET_NAME:") + 10
        end = raw_reply.find("]", start)
        new_name = raw_reply[start:end].strip()
        update_user_name(user_phone, new_name)
        print(f"✅ NAME: {new_name}")
        clean_reply = raw_reply.replace(f"[SET_NAME: {new_name}]", "").strip()

    if "[SAVE_SPECS]" in raw_reply:
        history = get_chat_history(user_phone, limit=4)
        summary = " | ".join([m['content'] for m in history])
        save_lead_requirements(user_phone, summary)
        print(f"🔥 LEAD SAVED")
        clean_reply = raw_reply.replace("[SAVE_SPECS]", "").strip()

    save_chat(user_phone, "assistant", clean_reply)
    return Response(f"<Response><Message>{clean_reply}</Message></Response>", mimetype='application/xml')

if __name__ == "__main__":
    init_db()
    print("👩‍💼 Alexis (Balanced Mode) is Online.")
    app.run(host="0.0.0.0", port=8000)