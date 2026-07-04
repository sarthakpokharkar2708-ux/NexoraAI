from groq import Groq
# ⚠️ Ensure YOUR_GROQ_API_KEY is here
client = Groq(api_key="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")

def get_ai_response(user_input, history):
    system = "You are NexoraAI. Detect user language and reply in same. Markdown format."
    messages = [{"role": "system", "content": system}] + history + [{"role": "user", "content": user_input}]
    
    try:
        completion = client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=messages,
            max_tokens=512,
            temperature=0.7
        )
        return completion.choices[0].message.content
    except Exception as e:
        return f"System Error: {str(e)}"