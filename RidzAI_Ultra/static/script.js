const chatLog = document.getElementById('chat-log');
const promptInput = document.getElementById('prompt');
const sendBtn = document.getElementById('send-btn');
const stopBtn = document.getElementById('stop-btn');
const streamStatus = document.getElementById('stream-status');

const deleteChatBtn = document.getElementById('delete-chat');
const renameChatBtn = document.getElementById('rename-chat');
const closeSidebarBtn = document.getElementById('close-sidebar');
const chatList = document.getElementById('chat-list');
const currentTitle = document.getElementById('current-title');
const chatPanel = document.querySelector('.chat-panel');
const heroPanel = document.querySelector('.hero-panel');
const menuPopup = document.getElementById('menu-popup');
const popupNewChat = document.getElementById('popup-new-chat');
const popupHistory = document.getElementById('popup-history');
const exploreBtn = document.getElementById('explore-btn');
const writeBtn = document.getElementById('write-btn');
const learnBtn = document.getElementById('learn-btn');

let currentSession = null;
let abortController = null;
let markdown;
if (window.markdownit) {
    markdown = window.markdownit({
        html: false,
        linkify: true,
        typographer: true,
        highlight: function (str, lang) {
            if (lang && window.hljs && window.hljs.getLanguage(lang)) {
                try {
                    return hljs.highlight(str, { language: lang }).value;
                } catch (__) {}
            }
            return window.hljs ? hljs.highlightAuto(str).value : str;
        },
    });
} else {
    // Fallback simple renderer when CDN is blocked
    markdown = {
        render: function (text) {
            if (!text) return '';
            const esc = (s) => s.replace(/[&<>]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
            return '<div>' + esc(text).replace(/\n/g, '<br>') + '</div>';
        }
    };
}

function setStatus(message) {
    streamStatus.textContent = message;
}

function closeDeletePopup() {
    const existing = document.querySelector('.delete-confirm-popup');
    if (existing) {
        existing.remove();
    }
}

function showDeletePopup(item, chat) {
    closeDeletePopup();
    item.classList.add('delete-popup-active');
    item.style.position = 'relative';

    const popup = document.createElement('div');
    popup.className = 'delete-confirm-popup';
    popup.innerHTML = `
        <div class="delete-popup-text">Delete "${chat.title}"?</div>
        <div class="delete-popup-actions">
            <button type="button" class="delete-popup-btn confirm">Delete</button>
            <button type="button" class="delete-popup-btn cancel">Cancel</button>
        </div>
    `;

    popup.querySelector('.confirm').addEventListener('click', async (event) => {
        event.stopPropagation();
        closeDeletePopup();
        await deleteChatSession(chat.session);
    });
    popup.querySelector('.cancel').addEventListener('click', (event) => {
        event.stopPropagation();
        closeDeletePopup();
    });

    item.appendChild(popup);
    setTimeout(closeDeletePopup, 6000);
}

function openSidebar() {
    const sidebar = document.getElementById('sidebar');
    sidebar.classList.add('visible');
}

function closeSidebar() {
    const sidebar = document.getElementById('sidebar');
    sidebar.classList.remove('visible');
}

function toggleSidebar() {
    const sidebar = document.getElementById('sidebar');
    sidebar.classList.toggle('visible');
}

function showChatPanel() {
    if (heroPanel) heroPanel.classList.add('hidden');
    if (chatPanel) {
        chatPanel.classList.remove('hidden');
        chatPanel.classList.add('active');
    }
    const statusBar = document.querySelector('.status-bar');
    if (statusBar) {
        statusBar.classList.remove('hidden');
    }
}

function showHeroPanel() {
    if (heroPanel) heroPanel.classList.remove('hidden');
    if (chatPanel) {
        chatPanel.classList.remove('active');
        chatPanel.classList.add('hidden');
    }
}

function renderMarkdown(text) {
    if (!text) return '';
    return markdown.render(text);
}

function scrollBottom() {
    chatLog.scrollTop = chatLog.scrollHeight;
}

async function deleteChatSession(session) {
    const response = await fetch('/deletechat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session }),
    });
    const data = await response.json();
    currentSession = data.session;
    setStatus('Chat deleted.');
    await loadHistory(currentSession);
}

function createMessageElement({ role, content, actions = [], origin = null }) {
    const wrapper = document.createElement('div');
    wrapper.classList.add('message', role === 'user' ? 'user-message' : 'ai-message');
    wrapper.dataset.role = role;
    if (origin) wrapper.dataset.origin = origin;

    const header = document.createElement('div');
    header.className = 'bubble-header';
    header.innerHTML = `<span>${role === 'user' ? 'You' : 'NexoraAI'}</span><span>${new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</span>`;

    const contentEl = document.createElement('div');
    contentEl.className = 'bubble-content';
    contentEl.innerHTML = renderMarkdown(content || '...');
    wrapper.contentEl = contentEl;

    const actionsContainer = document.createElement('div');
    actionsContainer.className = 'bubble-actions';
    actions.forEach(action => {
        const button = document.createElement('button');
        button.textContent = action.label;
        button.dataset.action = action.type;
        button.className = action.className || '';
        actionsContainer.appendChild(button);
    });

    wrapper.appendChild(header);
    wrapper.appendChild(contentEl);
    if (actions.length) wrapper.appendChild(actionsContainer);
    return wrapper;
}

function createTypingBubble(originMessage) {
    const bubble = createMessageElement({
        role: 'assistant',
        content: 'NexoraAI is typing…',
        actions: [],
        origin: originMessage,
    });
    bubble.querySelector('.bubble-content').innerHTML = '<div class="typing-dots"><span></span><span></span><span></span></div>';
    return bubble;
}

function updateMessageContent(bubble, text) {
    bubble.contentEl.innerHTML = renderMarkdown(text);
    bubble.dataset.content = text;
    if (window.hljs) {
        bubble.querySelectorAll('pre code').forEach(block => {
            hljs.highlightElement(block);
            const pre = block.parentElement;
            if (!pre.querySelector('.code-copy-btn')) {
                const copyBtn = document.createElement('button');
                copyBtn.className = 'code-copy-btn';
                copyBtn.textContent = 'Copy';
                copyBtn.onclick = async (e) => {
                    e.preventDefault();
                    const code = block.textContent;
                    await navigator.clipboard.writeText(code);
                    copyBtn.textContent = '✓ Copied';
                    setTimeout(() => copyBtn.textContent = 'Copy', 2000);
                };
                pre.style.position = 'relative';
                pre.appendChild(copyBtn);
            }
        });
    }
}

function addMessage(role, content, origin = null) {
    const actions = role === 'assistant'
        ? [
            { label: 'Copy', type: 'copy' },
            { label: 'Regenerate', type: 'regenerate' },
            { label: 'Share', type: 'share' },
            { label: '👍', type: 'like' },
            { label: '👎', type: 'dislike' },
        ]
        : [
            { label: 'Edit', type: 'edit' },
            { label: 'Resend', type: 'resend' },
            { label: 'Delete', type: 'delete' },
        ];

    const bubble = createMessageElement({ role, content, actions, origin });
    chatLog.appendChild(bubble);
    scrollBottom();
    return bubble;
}

async function loadHistory(session = null) {
    try {
        const query = session ? `?session=${encodeURIComponent(session)}` : '';
            const response = await fetch(`/history${query}`);
        if (!response.ok) {
            throw new Error('Unable to load history');
        }
        const data = await response.json();
        currentSession = data.session;
        currentTitle.textContent = data.chats.find(chat => chat.session === currentSession)?.title || 'New Smart Chat';
        chatList.innerHTML = '';
        data.chats.forEach(chat => {
        const item = document.createElement('button');
        item.type = 'button';
        item.className = 'chat-item' + (chat.session === currentSession ? ' active' : '');
        item.innerHTML = `<div class="chat-item-title">${chat.title}</div><div class="chat-item-meta">${new Date(chat.created_at).toLocaleString()}</div>`;

        let pressTimer = null;
        let longPressTriggered = false;

        item.onclick = async (event) => {
            if (longPressTriggered) {
                longPressTriggered = false;
                return;
            }
            currentSession = chat.session;
            await loadHistory(currentSession);
            toggleSidebar();
        };

        const startLongPress = (event) => {
            if (event.type === 'mousedown' && event.button !== 0) return;
            longPressTriggered = false;
            pressTimer = setTimeout(() => {
                longPressTriggered = true;
                event.preventDefault();
                showDeletePopup(item, chat);
            }, 600);
        };

        const cancelLongPress = () => {
            clearTimeout(pressTimer);
        };

        item.addEventListener('mousedown', startLongPress);
        item.addEventListener('touchstart', startLongPress, { passive: false });
        item.addEventListener('mouseup', cancelLongPress);
        item.addEventListener('mouseleave', cancelLongPress);
        item.addEventListener('touchend', cancelLongPress);
        item.addEventListener('touchcancel', cancelLongPress);
        item.addEventListener('touchmove', cancelLongPress);
        item.addEventListener('contextmenu', async (event) => {
            event.preventDefault();
            const confirmed = confirm(`Delete chat "${chat.title}"?`);
            if (confirmed) {
                await deleteChatSession(chat.session);
            }
        });
        chatList.appendChild(item);
    });

    chatLog.innerHTML = '';
    data.history.forEach(message => {
        addMessage(message.role, message.content);
    });
} catch (error) {
    console.error('History load failed', error);
    setStatus('Unable to load history.');
}
}

function getPromptValue() {
    return promptInput.value.trim();
}

async function sendMessage(content = null) {
    if (abortController) {
        return;
    }

    showChatPanel();
    const text = content || getPromptValue();
    if (!text) return;

    promptInput.value = '';
    setStatus('Sending message...');
    sendBtn.disabled = true;

    addMessage('user', text);
    const assistantBubble = createTypingBubble(text);
    chatLog.appendChild(assistantBubble);
    scrollBottom();

    abortController = new AbortController();
    stopBtn.classList.remove('hidden');
    setStatus('✨ NexoraAI is thinking...');

    try {
        const payload = { content: text, session: currentSession };
        
        const response = await fetch('/stream', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
            signal: abortController.signal,
        });

        if (!response.ok) {
            const errorData = await response.json();
            throw new Error(errorData.error || 'Unable to get response');
        }

        if (!response.body) {
            const data = await response.json();
            const assistantText = data.response || data.content || data.error || '';
            if (assistantText) {
                updateMessageContent(assistantBubble, assistantText);
            }
        } else {
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let chunk = '';
            let accumulated = '';

            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                chunk += decoder.decode(value, { stream: true });
                const lines = chunk.split('\n');
                chunk = lines.pop();
                for (const line of lines) {
                    if (!line.trim()) continue;
                    let payload;
                    try {
                        payload = JSON.parse(line);
                    } catch (error) {
                        continue;
                    }
                    if (payload.error) {
                        throw new Error(payload.error);
                    }
                    if (payload.delta) {
                        accumulated += payload.delta;
                        updateMessageContent(assistantBubble, accumulated);
                        scrollBottom();
                    }
                    if (payload.done) {
                        accumulated = payload.content || accumulated;
                        updateMessageContent(assistantBubble, accumulated);
                    }
                }
            }
        }

        setStatus('✅ Response complete!');
        stopBtn.classList.add('hidden');
    } catch (error) {
        if (error.name === 'AbortError') {
            setStatus('⏸️ Response stopped.');
        } else {
            setStatus(`❌ Error: ${error.message}`);
            assistantBubble.contentEl.innerHTML = `<div class="error-message">${error.message}</div>`;
        }
    } finally {
        abortController = null;
        sendBtn.disabled = false;
        stopBtn.classList.add('hidden');
    }
}

function registerMessageActions() {
    chatLog.addEventListener('click', async (event) => {
        const action = event.target.dataset.action;
        if (!action) return;
        const messageBubble = event.target.closest('.message');
        if (!messageBubble) return;

        const content = messageBubble.dataset.content || messageBubble.contentEl?.innerText || '';

        if (action === 'copy') {
            await navigator.clipboard.writeText(content || '');
            setStatus('Copied to clipboard.');
        }
        if (action === 'share') {
            if (navigator.share) {
                navigator.share({ title: 'NexoraAI response', text: content });
            } else {
                const shared = await showModal('Share response', 'Copy the response text below to share it.', content);
                if (shared !== null) {
                    await navigator.clipboard.writeText(content || '');
                    setStatus('Copied response text to clipboard.');
                }
            }
        }
        if (action === 'regenerate') {
            const origin = messageBubble.dataset.origin || content;
            await sendMessage(origin);
        }
        if (action === 'like') {
            event.target.textContent = '❤️';
            setStatus('Liked response.');
        }
        if (action === 'dislike') {
            event.target.textContent = '💔';
            setStatus('Disliked response.');
        }
        if (action === 'edit') {
            promptInput.value = content;
            promptInput.focus();
            setStatus('Edit your message and press Send.');
        }
        if (action === 'resend') {
            await sendMessage(content);
        }
        if (action === 'delete') {
            messageBubble.remove();
            setStatus('Message deleted.');
        }
    });
}

function startVoiceRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
        alert('Voice recognition is not supported on this browser.');
        return;
    }

    const recognition = new SpeechRecognition();
    recognition.lang = 'en-US';
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;

    recognition.onstart = () => setStatus('Listening...');
    recognition.onerror = (event) => setStatus(`Voice error: ${event.error}`);
    recognition.onresult = (event) => {
        const transcript = Array.from(event.results)
            .map(result => result[0].transcript)
            .join('');
        promptInput.value = transcript;
    };
    recognition.onend = () => setStatus('Voice input complete.');
    recognition.start();
}

function showModal(title, placeholder = '', defaultValue = '') {
    const backdrop = document.getElementById('modal-backdrop');
    const modalTitle = document.getElementById('modal-title');
    const modalInput = document.getElementById('modal-input');

    modalTitle.textContent = title;
    modalInput.value = defaultValue;
    modalInput.placeholder = placeholder;
    backdrop.classList.remove('hidden');
    modalInput.focus();

    return new Promise((resolve) => {
        const cancelBtn = document.getElementById('modal-cancel');
        const okBtn = document.getElementById('modal-ok');

        const cleanup = () => {
            backdrop.classList.add('hidden');
            cancelBtn.removeEventListener('click', onCancel);
            okBtn.removeEventListener('click', onOk);
        };

        const onCancel = () => {
            cleanup();
            resolve(null);
        };

        const onOk = () => {
            cleanup();
            resolve(modalInput.value.trim());
        };

        cancelBtn.addEventListener('click', onCancel);
        okBtn.addEventListener('click', onOk);
    });
}

function registerUIEvents() {
    
    // Setup popup menu toggle
    const menuToggle = document.getElementById('menu-toggle');
    const menuPopup = document.getElementById('menu-popup');
    
    if (menuToggle && menuPopup) {
        menuToggle.addEventListener('click', (e) => {
            e.stopPropagation();
            menuPopup.classList.toggle('hidden');
        });
        document.addEventListener('click', (e) => {
            if (!menuToggle.contains(e.target) && !menuPopup.contains(e.target)) {
                menuPopup.classList.add('hidden');
            }
        });
    }
    
    sendBtn.addEventListener('click', () => sendMessage());
    promptInput.addEventListener('keydown', (event) => {
        if (event.key === 'Enter' && !event.shiftKey) {
            event.preventDefault();
            sendMessage();
        }
    });
    if (popupNewChat) {
        popupNewChat.addEventListener('click', async () => {
            const response = await fetch('/newchat', { method: 'POST' });
            const data = await response.json();
            currentSession = data.session;
            currentTitle.textContent = data.title;
            chatLog.innerHTML = '';
            showChatPanel();
            setStatus('New chat ready.');
            menuPopup.classList.add('hidden');
            await loadHistory(currentSession);
        });
    }
    if (popupHistory) {
        popupHistory.addEventListener('click', async () => {
            showChatPanel();
            menuPopup.classList.add('hidden');
            openSidebar();
            await loadHistory(currentSession);
        });
    }
    if (exploreBtn) {
        exploreBtn.addEventListener('click', () => {
            promptInput.value = 'Explore IPL Fan Zone';
            showChatPanel();
            sendMessage();
        });
    }
    if (writeBtn) {
        writeBtn.addEventListener('click', () => {
            promptInput.value = 'Write anything';
            showChatPanel();
            sendMessage();
        });
    }
    if (learnBtn) {
        learnBtn.addEventListener('click', () => {
            promptInput.value = 'Help me learn';
            showChatPanel();
            sendMessage();
        });
    }
    stopBtn.addEventListener('click', () => {
        if (abortController) {
            abortController.abort();
        }
    });
    
    if (renameChatBtn) {
        renameChatBtn.addEventListener('click', async () => {
            const newTitle = await showModal('Rename Chat', 'Enter new chat title', currentTitle.textContent);
            if (!newTitle) return;
            await fetch('/renamechat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session: currentSession, title: newTitle }),
            });
            currentTitle.textContent = newTitle;
            await loadHistory(currentSession);
        });
    }
    if (deleteChatBtn) {
        deleteChatBtn.addEventListener('click', async () => {
            if (!confirm('Delete this chat?')) return;
            const response = await fetch('/deletechat', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ session: currentSession }),
            });
            const data = await response.json();
            currentSession = data.session;
            setStatus('Chat deleted.');
            await loadHistory(currentSession);
        });
    }
    if (closeSidebarBtn) {
        closeSidebarBtn.addEventListener('click', toggleSidebar);
    }
}

(async function initialize() {
    registerMessageActions();
    registerUIEvents();
    await loadHistory();
})();
