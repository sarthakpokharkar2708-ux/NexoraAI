class MemoryManager:
    def __init__(self):
        self.context = {}

    def add_to_context(self, chat_id, role, content):
        if chat_id not in self.context:
            self.context[chat_id] = []
        self.context[chat_id].append({"role": role, "content": content})
        if len(self.context[chat_id]) > 50:
            self.context[chat_id].pop(0)

    def get_context(self, chat_id):
        return self.context.get(chat_id, [])

    def reset_context(self, chat_id):
        self.context[chat_id] = []
