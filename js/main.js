/*
 * JavaScript from index.html moved to external file.
 * This file contains the custom script that was previously inline.
 */

// Polyfill for Array.at() - needed for older browser engines (pywebview)
if (!Array.prototype.at) {
    Array.prototype.at = function (index) {
        // Convert negative index to positive
        if (index < 0) {
            index = this.length + index;
        }
        // Return undefined if index is out of range
        if (index < 0 || index >= this.length) {
            return undefined;
        }
        // Return the element at the given index
        return this[index];
    };
}

const welcomeContent = `Olá! 👋 Eu sou o Melvin. Sinta-se à vontade para me perguntar qualquer coisa ou apenas conversar comigo.`;

// Initialize marked with default options
if (typeof marked !== 'undefined') {
    const renderer = new marked.Renderer();

    // Custom link rendering to open in new tab and add nofollow attribute for SEO-friendly behavior on static pages.
    renderer.link = function (href, title, text) {
        return `<a href="${href}" target="_blank" rel="noopener noreferrer">${text}</a>`;
    };

    const originalCodeRenderer = renderer.code.bind(renderer);
    renderer.code = function (code, language, isEscaped) {
        const renderedCode = originalCodeRenderer(code, language, isEscaped);
        return `<div class="code-block-wrapper position-relative mt-2 mb-2">
            <button class="btn btn-sm btn-dark copy-code-btn position-absolute top-0 end-0 m-2 border-secondary shadow-sm" 
                    style="z-index: 10; padding: 2px 6px;"
                    title="Copiar código">
                <i class="far fa-copy text-white pointer-events-none"></i>
            </button>
            ${renderedCode}
        </div>`;
    };

    marked.setOptions({
        renderer: renderer,
        breaks: true,
        gfm: true,
        langPrefix: 'hljs language-'
    });
}

// DOM Elements
const chatMessages = document.getElementById('chatMessages');
const messageInput = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');
const fileInput = document.getElementById('fileInput');
const autoScreenshotBtn = document.getElementById('autoScreenshotBtn');

let autoScreenshotEnabled = true;
let streamingTTSEnabled = false;
let currentFontSize = 0;
let boldTextEnabled = false;

// Streaming state
let currentStreamId = null;
let currentStreamContent = '';

// File Preview Area elements
const inlineImagePreview = document.getElementById('inlineImagePreview');
const inlinePreviewImg = document.getElementById('inlinePreviewImg');
const removeImageBtn = document.getElementById('removeImageBtn');
const inlineFilePreview = document.getElementById('inlineFilePreview');
const inlineFileName = document.getElementById('inlineFileName');
const removeFileBtn = document.getElementById('removeFileBtn');

// Attachment Options elements
const attachBtn = document.getElementById('attachBtn');

let currentAttachmentType = null;
let pendingImageBlobUrl = null;
let pendingFile = null;

function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onloadend = () => resolve(reader.result);
        reader.onerror = reject;
        reader.readAsDataURL(blob);
    });
}

// Renders markdown content in the message bubble
function renderMarkdown(content) {
    if (typeof marked === 'undefined') return escapeHtml(content);

    // Convert to HTML using Marked.js, then sanitize it.
    const rawHtml = marked.parse(content || '');

    // Basic sanitization - remove script tags and event handlers for security
    // while preserving markdown formatting
    let safeHtml = rawHtml.replace(/<script\b[^>]*>([\s\S]*?)<\/script>/gim, '')
        .replace(/on\w+="[^"]*"/gi, '');

    return safeHtml;
}

// Escapes HTML to prevent XSS attacks in plain text
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text || '';
    return div.innerHTML.replace(/\n/g, '<br>');
}

// Escapes content for use in HTML attributes (prevents attribute injection)
function escapeForHtmlAttribute(text) {
    if (!text) return '';
    return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Creates an HTML template for agent messages with markdown support.
function createAgentMessageTemplate(content = '', isLoading = false) {
    let processedContent = renderMarkdown(content);

    if (isLoading && !content) {
        processedContent = '<div class="d-flex align-items-center justify-content-center align-self-center" style="min-width: 24px; min-height: 24px;"><i class="fas fa-circle-notch fa-spin text-white fs-5"></i></div>';
    }

    let actionsHtml = '';
    if (!isLoading) {
        actionsHtml = `
        <div class="d-flex gap-2 mt-2 ms-1">
            <button class="tts-speak-btn btn btn-sm" 
                    title="Ouvir mensagem"
                    data-content="${escapeForHtmlAttribute(content)}">
                <i class="fas fa-volume-up text-white"></i>
            </button>
            <button class="copy-message-btn btn btn-sm" 
                    title="Copiar mensagem"
                    data-content="${escapeForHtmlAttribute(content)}">
                <i class="far fa-copy text-white"></i>
            </button>
        </div>`;
    }

    return `
<div class="message-group">
    <div class="agent-message d-flex flex-column align-items-start">
        <span class="small text-white ms-1 mb-1">Melvin</span>
        <div class="message-content bubble-commons text-white position-relative" style="--hover-actions: block;">
            ${processedContent}
        </div>${actionsHtml}
    </div>
</div>`;
}

// Creates and appends message bubbles (user or agent) with markdown support.
function addMessage(type, content = '', isLoading = false) {
    // Create container for the entire row
    const messageRow = document.createElement('div');

    if (type === 'agent') {
        messageRow.className = `d-flex align-items-start gap-2 mb-2 message-row`;

        // Create complete row structure using agent template
        const welcomeMessageHtml = createAgentMessageTemplate(content, isLoading);

        messageRow.innerHTML += `
<div class="d-flex align-items-start gap-2 mb-2" data-type="${type}">
            <img src="/assets/default-avatar.png"
                 alt="Agent Avatar"
                 class="rounded-circle bg-primary p-1 border border-secondary flex-shrink-0"/>
            
            ${welcomeMessageHtml}
        </div>`;
    } else {
        // User message structure
        const userBubbleDiv = document.createElement('div');

        const processedContent = '<div class="message-content bubble-commons">' + renderMarkdown(content) + '</div>';

        // Wrap content with label in a flex column
        userBubbleDiv.className = 'user-message position-relative d-flex flex-column align-items-end';
        userBubbleDiv.innerHTML = `
            <span class="small text-white me-1 mb-1">Você</span>
            ${processedContent}`;

        messageRow.classList.add('d-flex', 'justify-content-end', 'mb-2', 'message-row');
        messageRow.setAttribute('data-type', type);

        messageRow.innerHTML += userBubbleDiv.outerHTML;
    }

    // Append to chat container
    chatMessages.appendChild(messageRow);

    // Highlight code blocks
    if (typeof hljs !== 'undefined') {
        messageRow.querySelectorAll('pre code').forEach((block) => {
            hljs.highlightElement(block);
        });
    }

    return messageRow;
}

// Scrolls the chat window to bottom
function scrollToBottom() {
    // Wait for DOM update before scrolling (especially after appending)
    setTimeout(() => {
        const scrollHeight = chatMessages.scrollHeight;
        if (scrollHeight > 0) {
            chatMessages.scrollTop = scrollHeight;
        }
    }, 50); // Small delay to ensure DOM paint
}

// Initial scroll
scrollToBottom();
let lastMessageTime = Date.now();

/**
 * Appends a new chunk to the current streaming message.
 */
function appendStreamChunk(chunk) {
    if (!chunk) return;
    
    const streamElement = document.getElementById(currentStreamId);
    if (streamElement) {
        currentStreamContent += chunk;
        const contentDiv = streamElement.querySelector('.message-content');
        if (contentDiv) {
            contentDiv.innerHTML = renderMarkdown(currentStreamContent);
            
            // Highlight code blocks
            if (typeof hljs !== 'undefined') {
                streamElement.querySelectorAll('pre code').forEach((block) => {
                    hljs.highlightElement(block);
                });
            }
        }
        
        scrollToBottom();
    }
}

/**
 * Completes the streaming and finalizes the message.
 */
function completeStream() {
    if (!currentStreamId) return;
    
    const streamElement = document.getElementById(currentStreamId);
    if (streamElement) {
        // Add action buttons after completion
        const agentMessageDiv = streamElement.querySelector('.agent-message');
        if (agentMessageDiv) {
            const existingActions = agentMessageDiv.querySelector('.d-flex.gap-2.mt-2.ms-1');
            
            if (!existingActions) {
                const actionsHtml = `
                    <div class="d-flex gap-2 mt-2 ms-1">
                        <button class="tts-speak-btn btn btn-sm" 
                                title="Ouvir mensagem"
                                data-content="${escapeForHtmlAttribute(currentStreamContent)}">
                            <i class="fas fa-volume-up text-white"></i>
                        </button>
                        <button class="copy-message-btn btn btn-sm" 
                                title="Copiar mensagem"
                                data-content="${escapeForHtmlAttribute(currentStreamContent)}">
                            <i class="far fa-copy text-white"></i>
                        </button>
                    </div>`;
                
                agentMessageDiv.insertAdjacentHTML('beforeend', actionsHtml);
            }
        }
        
        // Clear stream state
        currentStreamId = null;
        currentStreamContent = '';
    }
}

/**
 * Updates the content of a streaming message element.
 */
function updateStreamContent(elementId, content) {
    const element = document.getElementById(elementId);
    if (element) {
        const contentDiv = element.querySelector('.message-content');
        if (contentDiv) {
            contentDiv.innerHTML = renderMarkdown(content);
            
            // Highlight code blocks
            if (typeof hljs !== 'undefined') {
                element.querySelectorAll('pre code').forEach((block) => {
                    hljs.highlightElement(block);
                });
            }
        }
    }
}

/**
 * Sends a user message (text or attachment).
 */
async function sendMessage() {
    let contentText = messageInput.value;
    let contentImage = null;

    if (!contentText.trim() && !pendingFile) return;

    if (currentAttachmentType === 'image' && pendingFile) {
        contentImage = await blobToBase64(pendingFile);
    } else if (currentAttachmentType === 'file' && pendingFile) {
        if (!contentText.trim()) {
             contentText = pendingFile.name;
        } else {
             contentText += `\n[Arquivo: ${pendingFile.name}]`;
        }
    }

    // --- Update UI with User Message ---
    const msgElement = addMessage('user', contentText);

    if (currentAttachmentType === 'file') {
        const displayContent = `<i class="fas fa-file-alt me-2"></i><span>${contentText}</span>`;
        msgElement.querySelector('.message-content').innerHTML = renderMarkdown(displayContent);
    } else if (currentAttachmentType === 'image') {
        // Show image preview in chat bubble
        const imgContainer = document.createElement('div');
        imgContainer.className = "mt-2";
        const img = document.createElement('img');
        img.src = contentImage || pendingImageBlobUrl;
        img.className = "rounded border-secondary shadow-sm";
        img.style.maxWidth = "100%";
        img.style.maxHeight = "300px";
        imgContainer.appendChild(img);
        msgElement.querySelector('.message-content').appendChild(imgContainer);
    }

    // --- Cleanup Input ---
    messageInput.value = '';
    messageInput.style.height = 'auto';
    messageInput.rows = 1;
    
    // Save blob url for UI display before clearing state
    const currentBlobUrl = pendingImageBlobUrl; 
    clearAttachmentState();
    scrollToBottom();

    // --- Call Backend ---
    
    // Create streaming message element
    const streamId = "stream-" + Date.now();
    const loadingRow = addMessage('agent', '', true);
    loadingRow.id = streamId;
    currentStreamId = streamId;
    currentStreamContent = '';
    scrollToBottom();

    if (window.pywebview) {
        try {
            await window.pywebview.api.send_message({
                text: contentText,
                image: contentImage,
                auto_screenshot: autoScreenshotEnabled,
                streaming_tts: streamingTTSEnabled
            });
            
            // Backend will call appendStreamChunk and completeStream via evaluate_js
        } catch (error) {
            if (currentStreamId) {
                const streamElement = document.getElementById(currentStreamId);
                if (streamElement) {
                    streamElement.remove();
                }
            }
            currentStreamId = null;
            currentStreamContent = '';
            addMessage('agent', `**Error:** ${error}`);
            console.error(error);
        }
    } else {
        // Fallback for browser testing - simulate streaming
        setTimeout(() => {
            if (currentStreamId) {
                const streamElement = document.getElementById(currentStreamId);
                if (streamElement) {
                    currentStreamContent = "I received your message (Simulated Response). Backend not connected.";
                    updateStreamContent(streamId, currentStreamContent);
                    
                    // Add action buttons
                    const agentMessageDiv = streamElement.querySelector('.agent-message');
                    if (agentMessageDiv) {
                        const actionsHtml = `
                            <div class="d-flex gap-2 mt-2 ms-1">
                                <button class="tts-speak-btn btn btn-sm" 
                                        title="Ouvir mensagem"
                                        data-content="${escapeForHtmlAttribute(currentStreamContent)}">
                                    <i class="fas fa-volume-up text-white"></i>
                                </button>
                                <button class="copy-message-btn btn btn-sm" 
                                        title="Copiar mensagem"
                                        data-content="${escapeForHtmlAttribute(currentStreamContent)}">
                                    <i class="far fa-copy text-white"></i>
                                </button>
                            </div>`;
                        
                        agentMessageDiv.insertAdjacentHTML('beforeend', actionsHtml);
                    }
                    
                    currentStreamId = null;
                    currentStreamContent = '';
                }
            } else {
                addMessage('agent', "I received your message (Simulated Response). Backend not connected.");
            }
            scrollToBottom();
        }, 1000);
    }
}

/**
* Clears the current chat session.
*/
async function clearChat() {
    // Wipe history on the backend
    if (window.pywebview) {
        await window.pywebview.api.clear_chat_history();
    }

    // Remove all messages
    chatMessages.innerHTML = '';

    // Add agent message template (with markdown)
    const welcomeMessageHtml = createAgentMessageTemplate(welcomeContent);

    // Create the complete row structure for agent message with avatar
    chatMessages.innerHTML += `
<div class="d-flex align-items-start gap-2 mb-2" data-type="agent">
            <img src="/assets/default-avatar.png"
                 alt="Agent Avatar"
                 class="rounded-circle bg-primary p-1 border border-secondary flex-shrink-0 message-avatar"/>
            
            ${welcomeMessageHtml}
        </div>`;

    // Highlight code blocks
    if (typeof hljs !== 'undefined') {
        chatMessages.querySelectorAll('pre code').forEach((block) => {
            hljs.highlightElement(block);
        });
    }
}

/**
* Handles image paste from clipboard.
*/
function handleImagePaste(event) {
    const items = event.clipboardData.items;

    for (let i = 0; i < items.length; i++) {
        if (items[i].type.indexOf('image') !== -1) {
            // Get the blob
            const blob = items[i].getAsFile();
            pendingFile = blob;
            pendingImageBlobUrl = URL.createObjectURL(blob);

            currentAttachmentType = 'image';
            showFilePreview(pendingImageBlobUrl, null);

            event.preventDefault();
            break;
        }
    }
}

/**
* Shows file preview in the inline input area.
*/
function showFilePreview(blobOrFilePath, fileName) {
    if (!blobOrFilePath && !fileName) return;

    // Clear just the visual state before showing new one
    hidePreviews();

    let imageUrl = blobOrFilePath || '';
    if (typeof window !== 'undefined' && typeof URL === 'object') {
        // If it's a Blob object or path that we can't display directly as an <img> src, handle accordingly.
        if (!imageUrl.startsWith('http') && !imageUrl.startsWith('blob:')) {
            try {
                const urlObj = new URL(imageUrl);
                imageUrl = `https://image.pollinations.ai/prompt/${encodeURIComponent(urlObj.pathname)}`;
            } catch (e) { }
        }
    }

    if (currentAttachmentType === 'image') {
        inlineImagePreview.classList.remove('d-none');
        inlineImagePreview.classList.add('d-inline-block');
        inlinePreviewImg.src = imageUrl;
    } else if (fileName) {
        inlineFilePreview.classList.remove('d-none');
        inlineFilePreview.classList.add('d-flex');
        inlineFileName.textContent = fileName;
    }
}

/**
* Hides the UI preview components
*/
function hidePreviews() {
    if (inlineImagePreview) {
        inlineImagePreview.classList.add('d-none');
        inlineImagePreview.classList.remove('d-inline-block');
        inlinePreviewImg.src = '';
    }
    
    if (inlineFilePreview) {
        inlineFilePreview.classList.add('d-none');
        inlineFilePreview.classList.remove('d-flex');
        inlineFileName.textContent = '';
    }
}

/**
* Clears all preview states and hides the inline panels. Also resets pendingBlobUrl if it exists
*/
function clearAttachmentState() {
    hidePreviews();

    // Reset global state
    currentAttachmentType = null;
    pendingFile = null;

    if (pendingImageBlobUrl) {
        URL.revokeObjectURL(pendingImageBlobUrl);
        pendingImageBlobUrl = null;
    }
}


/**
* Shows or updates the temporary action/insertion toolbar at top of input area based on selected file type (image vs other).
*/
function showAttachmentOptions(type) {
    // Reset visibility for image options first
    const imgOpts = document.querySelector('.image-options');
    if (imgOpts) {
        if (type === 'image') {
            attachBtn.classList.remove('d-none');
        } else {
            attachBtn.classList.add('d-none');
        }
    }

    // Re-show the toolbar container only when needed, using a generic class to toggle visibility.
    const optionsContainer = document.getElementById('attachmentOptions').parentNode;
    if (optionsContainer) {
        if (!type || type === 'image') return; // Only show for files other than images in this demo
    }

    return;
}


/**
* Registers event listeners: Send button clicks, Enter key handling, File input change events,
* and image paste via Ctrl+V.
*/
document.addEventListener('DOMContentLoaded', () => {
    const sendBtn = document.getElementById('sendBtn');

    if (removeImageBtn) {
        removeImageBtn.addEventListener('click', clearAttachmentState);
    }
    
    if (removeFileBtn) {
        removeFileBtn.addEventListener('click', clearAttachmentState);
    }

    if (autoScreenshotBtn) {
        autoScreenshotBtn.addEventListener('click', () => {
            autoScreenshotEnabled = !autoScreenshotEnabled;
            const icon = autoScreenshotBtn.querySelector('i');
            if (autoScreenshotEnabled) {
                autoScreenshotBtn.classList.replace('text-secondary', 'text-primary');
                autoScreenshotBtn.title = "Capturar tela automaticamente (Ativado)";
            } else {
                autoScreenshotBtn.classList.replace('text-primary', 'text-secondary');
                autoScreenshotBtn.title = "Capturar tela automaticamente (Desativado)";
            }
            localStorage.setItem('autoScreenshot', autoScreenshotEnabled.toString());
        });
    }

    // Handle delegated copy button clicks
    document.addEventListener('click', (event) => {
        const copyBtn = event.target.closest('.copy-code-btn');
        if (copyBtn) {
            window.copyCodeBlock(copyBtn);
        }
    });

    // Handle TTS speak button clicks on agent messages
    chatMessages.addEventListener('click', (event) => {
        const speakBtn = event.target.closest('.tts-speak-btn');
        if (speakBtn) {
            event.preventDefault();
            event.stopPropagation();
            const text = speakBtn.getAttribute('data-content') || '';
            speakMessage(text, speakBtn);
        }
    });

    // Handle copy message button clicks on agent messages
    chatMessages.addEventListener('click', (event) => {
        const copyBtn = event.target.closest('.copy-message-btn');
        if (copyBtn) {
            event.preventDefault();
            event.stopPropagation();
            const text = copyBtn.getAttribute('data-content') || '';
            copyMessageToClipboard(text, copyBtn);
        }
    });

    // 1. Handle sending a text message (Enter)
    sendMessageText();


    // Function to handle Sending Text Message
    function sendMessageText() {
        if (!messageInput.value.trim() && !pendingFile) return;
        sendMessage();
    }

    // Attach send button listener for both Click and Enter key handling (no Ctrl+Enter)
    sendBtn.addEventListener('click', () => {
        if (!messageInput.value.trim() && !pendingFile) return;
        sendMessage();
    });

    // Handle ENTER key to trigger send button when input is focused
    messageInput.addEventListener('keydown', (event) => {
        // Send on Enter, but allow Ctrl+Enter for new lines or Shift+Enter if needed
        if (event.key === 'Enter' && !event.ctrlKey && !event.shiftKey) {
            event.preventDefault(); // Prevent default newline behavior
            
            if (!messageInput.value.trim() && !pendingFile) return;

            sendMessage();
            
            // Reset textarea height to 1 row after sending
            setTimeout(() => {
                messageInput.style.height = 'auto';
                messageInput.rows = 1;
        }, 0);
    }
});

    // Attach send button listener for clicking the attachment icon
    attachBtn?.addEventListener('click', (e) => {
        e.stopPropagation();
        fileInput.click(); // Trigger hidden input to open native file picker.
    });


    // 2. Handle File Input Change Event - when user selects a new file via dialog, clear previous state and show preview.

    fileInput.addEventListener('change', function (e) {
        const files = this.files;

        if (files.length === 0) return;

        const selectedFile = files[0];
        pendingFile = selectedFile;

        // If it's an image:
        if (/^image\//.test(selectedFile.type)) {
            currentAttachmentType = 'image';
            // Create a blob URL for the file
            pendingImageBlobUrl = URL.createObjectURL(selectedFile);
            showFilePreview(pendingImageBlobUrl, null);

        } else {
            currentAttachmentType = 'file';
            showFilePreview(null, selectedFile.name);
        }
        
        // Reset the file input so the same file can be selected again if removed
        this.value = '';
    });


    // 3. Handle Image Paste via Ctrl+V

    document.addEventListener('paste', handleImagePaste);
    
    // Drag and Drop support for files
    const chatContainer = document.querySelector('.d-flex.flex-column.h-100');
    
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(eventName => {
        document.body.addEventListener(eventName, preventDefaults, false);
    });

    function preventDefaults(e) {
        e.preventDefault();
        e.stopPropagation();
    }

    ['dragenter', 'dragover'].forEach(eventName => {
        document.body.addEventListener(eventName, () => {
            messageInput.classList.add('bg-secondary', 'bg-opacity-25');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        document.body.addEventListener(eventName, () => {
            messageInput.classList.remove('bg-secondary', 'bg-opacity-25');
        }, false);
    });

    document.body.addEventListener('drop', handleDrop, false);

    function handleDrop(e) {
        const dt = e.dataTransfer;
        const files = dt.files;

        if (files && files.length > 0) {
            const selectedFile = files[0];
            pendingFile = selectedFile;

            // If it's an image:
            if (/^image\//.test(selectedFile.type)) {
                currentAttachmentType = 'image';
                pendingImageBlobUrl = URL.createObjectURL(selectedFile);
                showFilePreview(pendingImageBlobUrl, null);
            } else {
                currentAttachmentType = 'file';
                showFilePreview(null, selectedFile.name);
            }
        }
    }
    
    // 4. Handle Alt Key to Open Settings and Arrow Keys for Accessibility
    document.addEventListener('keydown', (event) => {
        const modalElement = document.getElementById('settingsModal');
        
        if (event.key === 'Alt' && !event.ctrlKey && !event.shiftKey) {
            event.preventDefault();
            if (modalElement) {
                const modalInstance = bootstrap.Modal.getOrCreateInstance(modalElement);
                // Check if modal is currently shown
                if (modalElement.classList.contains('show')) {
                    modalInstance.hide();
                } else {
                    modalInstance.show();
                }
            }
        } else if (modalElement && modalElement.classList.contains('show')) {
            // Handle arrow keys only when modal is open
            if (event.key === 'ArrowRight') {
                event.preventDefault();
                adjustFontSize(1);
            } else if (event.key === 'ArrowLeft') {
                event.preventDefault();
                adjustFontSize(-1);
            }
        }
    });


    // Initialize Accessibility Settings
    initAccessibility();

    // Load Chat History or Show Welcome Message
    // Listen for pywebviewready event to ensure API is available
    window.addEventListener('pywebviewready', () => {
        loadChatHistory();
    });
    
    // Fallback/Early check if event already fired or in browser mode
    setTimeout(() => {
        // If we have no messages yet (meaning loadChatHistory hasn't run or completed)
        if (chatMessages.children.length === 0) {
            if (window.pywebview) {
                 // Try calling it directly if pywebview is present but event might have been missed
                 loadChatHistory();
            } else {
                console.log("pywebview not detected after timeout, showing welcome message.");
                addMessage("agent", welcomeContent);
            }
        }
    }, 500);
});

let isHistoryLoading = false;

async function loadChatHistory() {
    if (isHistoryLoading || chatMessages.children.length > 0) return;
    isHistoryLoading = true;

    console.log("loadChatHistory called");
    try {
        if (!window.pywebview || !window.pywebview.api || typeof window.pywebview.api.load_chat_history !== 'function') {
            console.warn("pywebview API (or load_chat_history) not yet available in loadChatHistory");
            isHistoryLoading = false; // allow retry
            return;
        }

        const history = await window.pywebview.api.load_chat_history();
        console.log("Raw history received:", history);
        
        let hasMessages = false;
        
        // Helper to extract text from content (which can be string or array)
        const extractContent = (content) => {
            if (typeof content === 'string') return content;
            if (Array.isArray(content)) {
                return content
                    .filter(item => item.type === 'text')
                    .map(item => item.text)
                    .join('\n');
            }
            return '';
        };

        if (history) {
            
            // If history is array (direct list of messages)
            if (Array.isArray(history)) {
                history.forEach(msg => {
                    const content = extractContent(msg.content);
                    if (msg.role === 'user') {
                        addMessage('user', content);
                        hasMessages = true;
                    } else if (msg.role === 'assistant') {
                        addMessage('agent', content);
                        hasMessages = true;
                    }
                });
            } 
            // If history is object (dictionary of sessions)
            else if (typeof history === 'object') {
                for (const sessionId in history) {
                    const messages = history[sessionId];
                    if (Array.isArray(messages)) {
                        messages.forEach(msg => {
                            const content = extractContent(msg.content);
                            if (msg.role === 'user') {
                                addMessage('user', content);
                                hasMessages = true;
                            } else if (msg.role === 'assistant') {
                                addMessage('agent', content);
                                hasMessages = true;
                            }
                        });
                    }
                }
            }
        }
            
        if (!hasMessages) {
             addMessage("agent", welcomeContent);
        } else {
            scrollToBottom();
        }

    } catch (error) {
        console.error("Error loading chat history:", error);
        // If error, show welcome message so user isn't left with blank screen
        if (chatMessages.children.length === 0) {
            addMessage("agent", welcomeContent);
        }
    } finally {
        isHistoryLoading = false;
    }
}

// Accessibility Functions

function adjustFontSize(change) {
    const newSize = currentFontSize + change;
    if (newSize < -2 || newSize > 4) return;
    
    currentFontSize = newSize;
    updateFontSize();
    localStorage.setItem('fontSize', currentFontSize.toString());
}

function updateFontSize() {
    const root = document.documentElement;
    const sizeMap = {
        '-2': '12px',
        '-1': '14px',
        '0': '16px',
        '1': '18px',
        '2': '20px',
        '3': '22px',
        '4': '24px'
    };
    
    root.style.setProperty('--bs-body-font-size', sizeMap[currentFontSize]);
    root.style.fontSize = sizeMap[currentFontSize];
    
    // Update display text
    const display = document.getElementById('fontSizeDisplay');
    if (display) {
        if (currentFontSize === 0) display.textContent = 'Padrão';
        else if (currentFontSize > 0) display.textContent = `+${currentFontSize}`;
        else display.textContent = `${currentFontSize}`;
    }
}

function toggleBoldText() {
    document.body.classList.toggle('font-weight-bold');
    boldTextEnabled = document.body.classList.contains('font-weight-bold');
    localStorage.setItem('boldText', boldTextEnabled.toString());
}

function toggleStreamingTTS() {
    streamingTTSEnabled = !streamingTTSEnabled;
    localStorage.setItem('streamingTTS', streamingTTSEnabled.toString());
}

function initAccessibility() {
    // Load Font Size
    const savedFontSize = localStorage.getItem('fontSize');
    if (savedFontSize !== null) {
        currentFontSize = parseInt(savedFontSize);
        updateFontSize();
    }

    // Load Bold Text
    const savedBoldText = localStorage.getItem('boldText');
    if (savedBoldText === 'true') {
        boldTextEnabled = true;
        document.body.classList.add('font-weight-bold');
        const toggle = document.getElementById('boldTextToggle');
        if (toggle) toggle.checked = true;
    }

    // Load Streaming TTS
    const savedStreamingTTS = localStorage.getItem('streamingTTS');
    if (savedStreamingTTS === 'true') {
        streamingTTSEnabled = true;
        const toggle = document.getElementById('streamingTTSToggle');
        if (toggle) toggle.checked = true;
    }

    // Load Auto Screenshot
    const savedAutoScreenshot = localStorage.getItem('autoScreenshot');
    if (savedAutoScreenshot === 'false') {
        autoScreenshotEnabled = false;
        const btn = document.getElementById('autoScreenshotBtn');
        if (btn) {
            btn.classList.replace('text-primary', 'text-secondary');
            btn.title = "Capturar tela automaticamente (Desativado)";
        }
    }
}

// TTS Speak Functionality
async function speakMessage(text, buttonElement) {
    if (!text || !window.pywebview) return;

    // Disable button while speaking
    const originalContent = buttonElement.innerHTML;
    buttonElement.disabled = true;
    buttonElement.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Ouvindo...';

    try {
        await window.pywebview.api.tts_speak(text);
    } catch (error) {
        console.error('TTS Error:', error);
        alert('Erro ao reproduzir áudio: ' + error);
    } finally {
        // Restore button state
        buttonElement.disabled = false;
        buttonElement.innerHTML = originalContent;
    }
}

// --- API Configuration Modal Logic ---

const apiBaseUrlInput = document.getElementById('apiBaseUrl');
const apiKeyInput = document.getElementById('apiKey');
const apiModelInput = document.getElementById('apiModel');
const apiFeedbackEl = document.getElementById('apiFeedback');
const saveApiBtn = document.getElementById('saveApiBtn');

function showApiFeedback(message, isError = false) {
    if (!apiFeedbackEl) return;
    
    apiFeedbackEl.className = 'small mb-2 ' + (isError ? 'text-danger' : 'text-success');
    apiFeedbackEl.textContent = message;
    apiFeedbackEl.classList.remove('d-none');
}

async function loadApiConfig() {
    try {
        if (window.pywebview) {
            const config = await window.pywebview.api.get_api_config();
            
            if (config && typeof config === 'object') {
                if (apiBaseUrlInput) apiBaseUrlInput.value = config.base_url || '';
                if (apiKeyInput) apiKeyInput.value = config.api_key || '';
                if (apiModelInput) apiModelInput.value = config.model || '';
            } else if (typeof config === 'string') {
                try {
                    const parsed = JSON.parse(config);
                    if (parsed.base_url) apiBaseUrlInput.value = parsed.base_url;
                    if (parsed.api_key) apiKeyInput.value = parsed.api_key;
                    if (parsed.model) apiModelInput.value = parsed.model;
                } catch (e) {
                    console.error("Failed to parse API config", e);
                }
            }
        } else {
            // Fallback for browser testing - load from localStorage
            const saved = localStorage.getItem('api_config');
            if (saved) {
                try {
                    const parsed = JSON.parse(saved);
                    if (apiBaseUrlInput) apiBaseUrlInput.value = parsed.base_url || '';
                    if (apiKeyInput) apiKeyInput.value = parsed.api_key || '';
                    if (apiModelInput) apiModelInput.value = parsed.model || '';
                } catch (e) {}
            } else {
                apiBaseUrlInput.value = '';
                apiKeyInput.value = '';
                apiModelInput.value = '';
            }
        }
    } catch (e) {
        console.error("Failed to load API config", e);
        showApiFeedback('Erro ao carregar configurações: ' + e, true);
    }
}

async function saveApiConfig() {
    const base_url = apiBaseUrlInput?.value || '';
    const api_key = apiKeyInput?.value || '';
    const model = apiModelInput?.value || '';
    
    if (!base_url && !api_key && !model) {
        showApiFeedback('Preencha pelo menos um campo.', true);
        return;
    }
    
    try {
        const configData = { base_url, api_key, model };
        
        if (window.pywebview) {
            const result = await window.pywebview.api.save_api_config(JSON.stringify(configData));
            
            if (result === 'success') {
                showApiFeedback('Configurações salvas com sucesso!');
                
                setTimeout(() => {
                    apiFeedbackEl.classList.add('d-none');
                }, 2000);
            } else {
                showApiFeedback('Erro ao salvar: ' + result, true);
            }
        } else {
            // Fallback for browser testing
            localStorage.setItem('api_config', JSON.stringify(configData));
            showApiFeedback('Configurações salvas (modo teste).');
            
            setTimeout(() => {
                apiFeedbackEl.classList.add('d-none');
            }, 2000);
        }
    } catch (e) {
        showApiFeedback('Erro: ' + e, true);
    }
}

// --- MCP Configuration Modal Logic ---

const settingsModalEl = document.getElementById('settingsModal');
const mcpTabEl = document.getElementById('v-pills-mcp-tab');
const mcpEditor = document.getElementById('mcpEditor');

if (mcpTabEl) {
    mcpTabEl.addEventListener('show.bs.tab', async () => {
        try {
            if (window.pywebview) {
                const config = await window.pywebview.api.get_mcp_config();
                mcpEditor.value = config;
            } else {
                // Fallback for browser testing
                mcpEditor.value = "{\n    \"mcpServers\": {\n        \"demo\": {}\n    }\n}"; 
            }
        } catch (e) {
            console.error("Failed to load MCP config", e);
            mcpEditor.value = "// Error loading config: " + e;
        }
    });
}

// Load API and MCP configs when modal opens
if (settingsModalEl) {
    settingsModalEl.addEventListener('show.bs.modal', async () => {
        const activeTab = document.querySelector('#v-pills-tab .active');
        
        // Load API config
        if (apiBaseUrlInput && apiKeyInput && apiModelInput) {
            try {
                if (window.pywebview) {
                    const config = await window.pywebview.api.get_api_config();
                    
                    if (config && typeof config === 'object') {
                        if (apiBaseUrlInput) apiBaseUrlInput.value = config.base_url || '';
                        if (apiKeyInput) apiKeyInput.value = config.api_key || '';
                        if (apiModelInput) apiModelInput.value = config.model || '';
                    } else if (typeof config === 'string') {
                        try {
                            const parsed = JSON.parse(config);
                            if (parsed.base_url) apiBaseUrlInput.value = parsed.base_url;
                            if (parsed.api_key) apiKeyInput.value = parsed.api_key;
                            if (parsed.model) apiModelInput.value = parsed.model;
                        } catch (e) {}
                    }
                } else {
                    const saved = localStorage.getItem('api_config');
                    if (saved) {
                        try {
                            const config = JSON.parse(saved);
                            if (apiBaseUrlInput) apiBaseUrlInput.value = config.base_url || '';
                            if (apiKeyInput) apiKeyInput.value = config.api_key || '';
                            if (apiModelInput) apiModelInput.value = config.model || '';
                        } catch (e) {}
                    } else {
                        apiBaseUrlInput.value = '';
                        apiKeyInput.value = '';
                        apiModelInput.value = '';
                    }
                }
            } catch (e) {}
        }
        
        // Load MCP config if MCP tab is active
        if (activeTab && activeTab.id === 'v-pills-mcp-tab' && window.pywebview) {
            try {
                const config = await window.pywebview.api.get_mcp_config();
                mcpEditor.value = config;
            } catch (e) {}
        }
    });
}

async function saveMcpConfig() {
    const content = mcpEditor.value;
    try {
        // Client-side validation
        JSON.parse(content);
        
        if (window.pywebview) {
            const result = await window.pywebview.api.save_mcp_config(content);
            if (result === 'success') {
                // Show success feedback briefly
                const btn = document.getElementById('saveMcpBtn');
                const originalText = btn.innerHTML;
                btn.innerHTML = '<i class="fas fa-check"></i> Salvo!';
                btn.classList.replace('btn-primary', 'btn-success');
                
                setTimeout(() => {
                    const modal = bootstrap.Modal.getInstance(settingsModalEl);
                    if(modal) modal.hide();
                    
                    // Reset button
                    setTimeout(() => {
                        btn.innerHTML = originalText;
                        btn.classList.replace('btn-success', 'btn-primary');
                    }, 200);
                }, 800);
            } else {
                alert('Erro ao salvar: ' + result);
            }
        } else {
            alert('Simulação: Configuração salva (não persistida).');
        }
    } catch (e) {
        alert('JSON Inválido! Corrija os erros de sintaxe antes de salvar.\n\n' + e);
    }
}

function formatMcpJson() {
    try {
        const content = mcpEditor.value;
        const obj = JSON.parse(content);
        mcpEditor.value = JSON.stringify(obj, null, 4);
    } catch (e) {
        alert('Não é possível formatar: O JSON atual contém erros de sintaxe.');
    }
}

// Global function for copying code blocks
window.copyCodeBlock = async function(btn) {
    const wrapper = btn.closest('.code-block-wrapper');
    const codeBlock = wrapper.querySelector('code') || wrapper.querySelector('pre');
    if (!codeBlock) return;
    
    const codeText = codeBlock.textContent || codeBlock.innerText;
    
    const showSuccess = () => {
        const icon = btn.querySelector('i');
        icon.className = 'fas fa-check text-success';
        setTimeout(() => {
            icon.className = 'far fa-copy text-white';
        }, 2000);
    };

    if (window.pywebview && window.pywebview.api && window.pywebview.api.copy_to_clipboard) {
        try {
            const success = await window.pywebview.api.copy_to_clipboard(codeText);
            if (success) {
                showSuccess();
                return;
            }
        } catch (e) {
            console.error("Pywebview copy failed:", e);
        }
    }

    const fallbackCopyTextToClipboard = (text) => {
        const textArea = document.createElement("textarea");
        textArea.value = text;
        
        // Avoid scrolling to bottom
        textArea.style.top = "0";
        textArea.style.left = "0";
        textArea.style.position = "fixed";

        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();

        try {
            const successful = document.execCommand('copy');
            if (successful) {
                showSuccess();
            } else {
                console.error('Fallback: Copying text command was unsuccessful');
            }
        } catch (err) {
            console.error('Fallback: Oops, unable to copy', err);
        }

        document.body.removeChild(textArea);
    };

    if (!navigator.clipboard) {
        fallbackCopyTextToClipboard(codeText);
        return;
    }

    navigator.clipboard.writeText(codeText).then(() => {
        showSuccess();
    }).catch(err => {
        console.warn('Failed to copy code using navigator.clipboard, trying fallback: ', err);
        fallbackCopyTextToClipboard(codeText);
    });
};

// Function for copying agent message text to clipboard
function copyMessageToClipboard(text, btn) {
    if (!text) return;
    
    const showSuccess = () => {
        const icon = btn.querySelector('i');
        icon.className = 'fas fa-check text-success';
        setTimeout(() => {
            icon.className = 'far fa-copy text-white';
        }, 2000);
    };

    if (window.pywebview && window.pywebview.api && window.pywebview.api.copy_to_clipboard) {
        window.pywebview.api.copy_to_clipboard(text).then(success => {
            if (success) {
                showSuccess();
            }
        }).catch(err => {
            console.error("Pywebview copy failed:", err);
            fallbackCopyTextToClipboard(text);
        });
        return;
    }

    const fallbackCopyTextToClipboard = (text) => {
        const textArea = document.createElement("textarea");
        textArea.value = text;
        textArea.style.top = "0";
        textArea.style.left = "0";
        textArea.style.position = "fixed";
        document.body.appendChild(textArea);
        textArea.focus();
        textArea.select();

        try {
            const successful = document.execCommand('copy');
            if (successful) {
                showSuccess();
            }
        } catch (err) {
            console.error('Fallback: Oops, unable to copy', err);
        }

        document.body.removeChild(textArea);
    };

    if (!navigator.clipboard) {
        fallbackCopyTextToClipboard(text);
        return;
    }

    navigator.clipboard.writeText(text).then(() => {
        showSuccess();
    }).catch(err => {
        console.warn('Failed to copy message using navigator.clipboard, trying fallback: ', err);
        fallbackCopyTextToClipboard(text);
    });
}

// ============================================================
// Push-to-listen (Voice Assistant) UI Functions
// ============================================================

function showListeningUI() {
    const overlay = document.getElementById('listeningOverlay');
    if (overlay) {
        overlay.classList.add('active');
    }
}

function hideListeningOverlay() {
    const overlay = document.getElementById('listeningOverlay');
    if (overlay) {
        overlay.classList.remove('active');
    }
}

function stopListeningUI() {
    // This function is intentionally left as a no-op stub.
    // It exists for cases where cleanup might be needed beyond hiding the overlay.
}