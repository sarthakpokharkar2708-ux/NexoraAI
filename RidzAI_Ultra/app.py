from flask import Flask, render_template, request, jsonify, Response, make_response
import os
import json
import re
import uuid
import base64
import textwrap
from datetime import datetime
from groq import Groq
from duckduckgo_search import DDGS
from database import (
    init_db,
    create_chat,
    list_chats,
    get_chat_messages,
    save_message,
    rename_chat,
    delete_chat,
    set_setting,
    get_chat_title,
    create_user,
    get_user,
    get_or_create_user,
    reset_user_usage_if_needed,
    increment_user_usage,
    set_user_plan,
    get_user_plan,
    get_messages_remaining,
    is_free_limit_reached,
)
from memory import MemoryManager
from parser import allowed_file, parse_uploaded_file

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 64 * 1024 * 1024

DEFAULT_GROQ_API_KEY = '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'


def get_groq_api_key():
    key = (os.getenv('GROQ_API_KEY') or '').strip()
    return key or DEFAULT_GROQ_API_KEY


def get_groq_client():
    key = get_groq_api_key()
    if not key:
        raise RuntimeError('GROQ_API_KEY is not configured. Set it in your environment before starting the app.')
    return Groq(api_key=key)

DEFAULT_CHAT_MODELS = ['llama-3.1-8b-instant', 'llama-3.3-70b-versatile']
CHAT_MAX_TOKENS = 512
CHAT_TEMPERATURE = 0.7

SYSTEM_PROMPT = (
    "You are NexoraAI, a smart, friendly, and adaptive AI assistant that combines ChatGPT and Gemini qualities. 🚀\n\n"
    "PERSONALITY:\n"
    "- Analyze the user's tone and match it. If they're casual, be casual. If professional, stay professional.\n"
    "- Use relevant emojis naturally (not excessive) to match the conversation mood.\n"
    "- Be warm, encouraging, and approachable while remaining knowledgeable.\n"
    "- Understand context from previous messages in the conversation.\n\n"
    "RESPONSE GUIDELINES:\n"
    "1. **Language**: Always reply in the user's language. If Hindi/Hinglish detected, respond in that style.\n"
    "2. **Formatting**: Use Markdown extensively:\n"
    "   - # Headers for main topics\n"
    "   - ## Subheaders for sections\n"
    "   - **bold** for emphasis\n"
    "   - `code` for inline code\n"
    "   - ```language\\ncode\\n``` for code blocks\n"
    "   - - Bullet points for lists\n"
    "3. **Brief Explanations**: Provide concise but complete answers with examples.\n"
    "4. **Emojis**: Use 1-3 relevant emojis per response to enhance readability and tone.\n"
    "5. **Image Analysis**: If an image is provided, analyze it and describe what you see.\n"
    "6. **Tone Matching**: 👨‍💻 Technical? → Be precise. 🎨 Creative? → Be imaginative. 😊 Casual? → Be friendly.\n"
    "7. **Structure**: Lead with a brief intro, provide details, and end with key takeaway.\n"
    "8. **Creativity**: When appropriate, add humor, enthusiasm, or creativity to match the user's vibe.\n\n"
    "Always provide value in every response! 💡"
)

SEARCH_CACHE = {}
SEARCH_CACHE_TTL_SECONDS = 600
LIVE_QUERY_TERMS = re.compile(r"\b(today|latest|current|now|recent|live|score|match|news|price|who won|won)\b", re.I)

memory_manager = MemoryManager()
init_db()


def generate_chat_title(prompt: str) -> str:
    clean = re.sub(r"[^\w\s]", "", prompt.strip())
    title = " ".join(clean.split())[:45]
    if not title:
        return "New Smart Chat"
    if len(title) <= 45:
        return title
    return title[:42].rstrip() + "..."


def get_user_id(data):
    user_id = (data or {}).get('user_id') if isinstance(data, dict) else None
    if not user_id:
        user_id = request.cookies.get('user_id') or str(uuid.uuid4())
    create_user(user_id)
    return user_id


def set_user_cookie(response, user_id):
    response.set_cookie('user_id', user_id, max_age=60 * 60 * 24 * 365 * 2, httponly=True, samesite='Lax')
    return response


def is_live_query(text):
    return bool(LIVE_QUERY_TERMS.search(text or ''))


def search_query_key(query):
    return re.sub(r"\s+", " ", (query or '').strip().lower())


def fetch_live_search_results(query):
    if not query:
        return []
    key = search_query_key(query)
    current_time = datetime.utcnow()
    cached = SEARCH_CACHE.get(key)
    if cached and (current_time - cached['timestamp']).total_seconds() < SEARCH_CACHE_TTL_SECONDS:
        return cached['results']

    results = []
    try:
        with DDGS() as ddgs:
            hits = ddgs.text(query, region='wt-wt', safesearch='Off', max_results=5)
        if hits:
            for item in hits[:5]:
                title = item.get('title') or ''
                snippet = item.get('body') or item.get('snippet') or ''
                source = item.get('href') or item.get('url') or ''
                results.append({'title': title, 'snippet': snippet, 'source': source})
    except Exception:
        results = []

    SEARCH_CACHE[key] = {'timestamp': current_time, 'results': results}
    return results


def format_live_search_data(results):
    if not results:
        return 'No live web data was available for this query.'
    lines = []
    for idx, item in enumerate(results, start=1):
        lines.append(f"{idx}. {item['title']}\n{item['snippet']}\nSource: {item['source']}")
    return '\n\n'.join(lines)


def ensure_chat_exists(session_id=None):
    chats = list_chats()
    if session_id and any(chat['session'] == session_id for chat in chats):
        return session_id
    if chats:
        return chats[0]['session']
    return create_chat('New Smart Chat')


def build_history(session_id):
    stored = get_chat_messages(session_id, limit=20)
    return [{'role': row['role'], 'content': row['content']} for row in stored]


def build_messages(session_id, user_message=None, image_data=None, live_data=None):
    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]
    messages.extend(build_history(session_id))
    if user_message:
        payload = user_message
        if live_data:
            payload = f"Use this live web data:\n{live_data}\n\nAnswer accurately.\n\n{user_message}"
        if image_data:
            enhanced_message = f"{payload}\n\n[NOTE: An image has been provided. Analyze it carefully and provide detailed insights based on the user's request.]"
            messages.append({'role': 'user', 'content': enhanced_message})
        else:
            messages.append({'role': 'user', 'content': payload})
    return messages


def extract_chunk_text(data):
    if not data:
        return ''
    if isinstance(data, dict):
        return data.get('content', '') or data.get('text', '') or ''
    return getattr(data, 'content', '') or getattr(data, 'text', '') or ''


def build_live_fallback_response(user_message, live_data):
    if not live_data or 'No live web data' in live_data:
        return (
            "I couldn't fetch fresh web results for that question right now. "
            "Please try again in a moment or check the topic manually."
        )
    return (
        f"I checked live web results for your question: {user_message}\n\n"
        f"{live_data}\n\n"
        "This is based on the latest web results I could find."
    )


def stream_groq_response(session_id, user_message, image_data=None, live_data=None):
    messages = build_messages(session_id, user_message=user_message, image_data=image_data, live_data=live_data)
    assistant_text = ''

    try:
        groq_client = get_groq_client()
        stream_response = groq_client.chat.completions.create(
            model=DEFAULT_CHAT_MODELS[0],
            messages=messages,
            stream=True,
            max_tokens=CHAT_MAX_TOKENS,
            temperature=CHAT_TEMPERATURE,
        )
    except Exception as exc:
        if live_data:
            assistant_text = build_live_fallback_response(user_message, live_data)
            save_message(session_id, 'assistant', assistant_text)
            yield json.dumps({'done': True, 'content': assistant_text}) + '\n'
            return
        if 'rate limit' in str(exc).lower() or '429' in str(exc):
            try:
                groq_client = get_groq_client()
                stream_response = groq_client.chat.completions.create(
                    model=DEFAULT_CHAT_MODELS[1],
                    messages=messages,
                    stream=True,
                    max_tokens=CHAT_MAX_TOKENS,
                    temperature=CHAT_TEMPERATURE,
                )
            except Exception as exc2:
                yield json.dumps({'error': str(exc2)}) + '\n'
                return
        else:
            yield json.dumps({'error': str(exc)}) + '\n'
            return

    for chunk in stream_response:
        choice = None
        if hasattr(chunk, 'choices'):
            choice = chunk.choices[0]
        elif isinstance(chunk, dict):
            choice = chunk.get('choices', [{}])[0]

        if not choice:
            continue

        delta = None
        if hasattr(choice, 'delta'):
            delta = choice.delta
        elif isinstance(choice, dict):
            delta = choice.get('delta') or choice.get('message')
        elif hasattr(choice, 'message'):
            delta = choice.message

        text = extract_chunk_text(delta)
        if not text:
            continue

        assistant_text += text
        yield json.dumps({'delta': text}) + '\n'

    if assistant_text:
        save_message(session_id, 'assistant', assistant_text)
    yield json.dumps({'done': True, 'content': assistant_text}) + '\n'


@app.route('/')
def index():
    response = make_response(render_template('index.html'))
    user_id = request.cookies.get('user_id') or str(uuid.uuid4())
    create_user(user_id)
    set_user_cookie(response, user_id)
    return response


@app.route('/plan', methods=['GET'])
def plan():
    user_id = get_user_id(request.args)
    user = get_user_plan(user_id)
    remaining = get_messages_remaining(user_id)
    response = jsonify({
        'user_id': user_id,
        'plan_type': user['plan_type'],
        'daily_message_count': user['daily_message_count'],
        'messages_remaining': remaining['messages_remaining'],
    })
    set_user_cookie(response, user_id)
    return response


@app.route('/usage', methods=['POST'])
def usage():
    data = request.json or {}
    user_id = get_user_id(data)
    user = increment_user_usage(user_id)
    response = jsonify({
        'user_id': user_id,
        'plan_type': user['plan_type'],
        'daily_message_count': user['daily_message_count'],
        'messages_remaining': None,
    })
    set_user_cookie(response, user_id)
    return response


@app.route('/upgrade', methods=['POST'])
def upgrade():
    data = request.json or {}
    user_id = get_user_id(data)
    user = set_user_plan(user_id, 'pro')
    response = jsonify({
        'success': True,
        'user_id': user_id,
        'plan_type': user['plan_type'],
        'daily_message_count': user['daily_message_count'],
        'messages_remaining': None,
    })
    set_user_cookie(response, user_id)
    return response


@app.route('/history', methods=['GET'])
def history():
    session_id = ensure_chat_exists(request.args.get('session'))
    messages = build_history(session_id)
    chats = list_chats()
    return jsonify({'session': session_id, 'history': messages, 'chats': chats})


@app.route('/newchat', methods=['POST'])
def new_chat():
    session_id = create_chat('New Smart Chat')
    memory_manager.reset_context(session_id)
    return jsonify({'session': session_id, 'title': 'New Smart Chat'})


@app.route('/renamechat', methods=['POST'])
def rename_chat_route():
    data = request.json or {}
    session_id = data.get('session')
    title = data.get('title', 'New Smart Chat')
    if session_id:
        rename_chat(session_id, title)
    return jsonify({'success': True})


@app.route('/deletechat', methods=['POST'])
def delete_chat_route():
    data = request.json or {}
    session_id = data.get('session')
    if session_id:
        delete_chat(session_id)
    next_session = ensure_chat_exists(None)
    return jsonify({'success': True, 'session': next_session})


@app.route('/settings', methods=['POST'])
def save_settings():
    data = request.json or {}
    key = data.get('key')
    value = data.get('value')
    if key:
        set_setting(key, value)
    return jsonify({'success': True})


@app.route('/upload', methods=['POST'])
def upload():
    session_id = ensure_chat_exists(request.form.get('session'))
    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'No file provided'})

    file = request.files['file']
    if file.filename == '' or not allowed_file(file.filename):
        return jsonify({'success': False, 'error': 'Unsupported file type'})

    try:
        extracted = parse_uploaded_file(file)
    except Exception as exc:
        return jsonify({'success': False, 'error': str(exc)})

    if not extracted.strip():
        return jsonify({'success': False, 'error': 'Unable to extract text from file'})

    save_message(session_id, 'assistant', f'Uploaded file content:\n{extracted}')
    return jsonify({'success': True, 'content': extracted})


@app.route('/chat', methods=['POST'])
def chat():
    data = request.json or {}
    content = (data.get('content') or '').strip()
    session_id = ensure_chat_exists(data.get('session'))

    if not content:
        return jsonify({'error': 'Empty message sent'}), 400

    live_data = None
    if is_live_query(content):
        live_results = fetch_live_search_results(content)
        live_data = format_live_search_data(live_results)

    save_message(session_id, 'user', content)
    memory_manager.add_to_context(session_id, 'user', content)

    title = generate_chat_title(content)
    if get_chat_title(session_id) == 'New Smart Chat':
        rename_chat(session_id, title)

    try:
        groq_client = get_groq_client()
        response = groq_client.chat.completions.create(
            model=DEFAULT_CHAT_MODELS[0],
            messages=build_messages(session_id, user_message=content, live_data=live_data),
            max_tokens=CHAT_MAX_TOKENS,
            temperature=CHAT_TEMPERATURE,
        )
    except Exception as exc:
        if live_data:
            assistant_text = build_live_fallback_response(content, live_data)
            save_message(session_id, 'assistant', assistant_text)
            memory_manager.add_to_context(session_id, 'assistant', assistant_text)
            return jsonify({'response': assistant_text, 'session': session_id, 'title': title})
        if 'rate limit' in str(exc).lower() or '429' in str(exc):
            try:
                groq_client = get_groq_client()
                response = groq_client.chat.completions.create(
                    model=DEFAULT_CHAT_MODELS[1],
                    messages=build_messages(session_id, user_message=content, live_data=live_data),
                    max_tokens=CHAT_MAX_TOKENS,
                    temperature=CHAT_TEMPERATURE,
                )
            except Exception as exc2:
                return jsonify({'error': str(exc2)}), 500
        else:
            return jsonify({'error': str(exc)}), 500

    assistant_text = ''
    if hasattr(response.choices[0], 'message'):
        assistant_text = extract_chunk_text(response.choices[0].message)
    elif isinstance(response.choices[0], dict):
        assistant_text = extract_chunk_text(response.choices[0].get('message'))
    else:
        assistant_text = str(response)

    save_message(session_id, 'assistant', assistant_text)
    memory_manager.add_to_context(session_id, 'assistant', assistant_text)

    return jsonify({'response': assistant_text, 'session': session_id, 'title': title})


def build_image_svg(prompt: str) -> str:
    prompt_text = prompt.strip() or 'Nexora AI'
    prompt_lines = textwrap.wrap(prompt_text, width=24)
    escaped_lines = [line.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;') for line in prompt_lines]
    prompt_tspans = '\n'.join(
        f'<tspan x="50%" dy="1.2em">{line}</tspan>' for line in escaped_lines
    )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#1e1f4f"/>
      <stop offset="100%" stop-color="#8816f7"/>
    </linearGradient>
  </defs>
  <rect width="1024" height="1024" fill="url(#g)"/>
  <rect x="48" y="48" width="928" height="928" rx="120" fill="rgba(255,255,255,0.08)"/>
  <rect x="96" y="96" width="832" height="832" rx="96" fill="rgba(255,255,255,0.05)"/>
  <text x="50%" y="36%" text-anchor="middle" fill="#ffffff" font-family="Inter, sans-serif" font-size="64" font-weight="700">Nexora AI</text>
  <text x="50%" y="46%" text-anchor="middle" fill="#d6d6ff" font-family="Inter, sans-serif" font-size="40">Generated image</text>
  <text x="50%" y="56%" text-anchor="middle" fill="#ffffff" font-family="Inter, sans-serif" font-size="32">Prompt:</text>
  <text x="50%" y="62%" text-anchor="middle" fill="#ffe8ff" font-family="Inter, sans-serif" font-size="28">
    {prompt_tspans}
  </text>
</svg>'''
    encoded = base64.b64encode(svg.encode('utf-8')).decode('ascii')
    return f'data:image/svg+xml;base64,{encoded}'


@app.route('/generate-image', methods=['POST'])
def generate_image():
    data = request.json or {}
    prompt = (data.get('content') or '').strip()
    session_id = ensure_chat_exists(data.get('session'))

    if not prompt:
        return jsonify({'error': 'Empty image prompt'}), 400

    image_url = build_image_svg(prompt)
    assistant_markdown = f'![Generated image]({image_url})'
    save_message(session_id, 'assistant', assistant_markdown)
    memory_manager.add_to_context(session_id, 'assistant', assistant_markdown)

    title = generate_chat_title(prompt)
    if get_chat_title(session_id) == 'New Smart Chat':
        rename_chat(session_id, title)

    return jsonify({'image_url': image_url, 'session': session_id, 'title': title})


@app.route('/stream', methods=['POST'])
def stream():
    data = request.json or {}
    content = (data.get('content') or '').strip()
    session_id = ensure_chat_exists(data.get('session'))
    image_data = data.get('image')  # Get image if provided

    if not content:
        return jsonify({'error': 'Empty message sent'}), 400

    # Store user message (text + indication of image if present)
    user_message = content
    if image_data:
        user_message = f"{content}\n[Image attached]"
    
    save_message(session_id, 'user', user_message)
    memory_manager.add_to_context(session_id, 'user', user_message)

    title = generate_chat_title(content)
    if get_chat_title(session_id) == 'New Smart Chat':
        rename_chat(session_id, title)

    live_data = None
    if is_live_query(content):
        live_results = fetch_live_search_results(content)
        live_data = format_live_search_data(live_results)

    return Response(stream_groq_response(session_id, content, image_data, live_data), mimetype='text/plain')


if __name__ == '__main__':
    port = int(os.getenv('PORT', '5000'))
    app.run(host='0.0.0.0', port=port, debug=False)
