/**
 * Eval Visualization Dashboard - Frontend JavaScript
 *
 * Handles WebSocket communication, UI updates, file tree, and diff viewing.
 */

// =============================================================================
// State Management
// =============================================================================

const state = {
    ws: null,
    connected: false,
    running: false,
    step: 0,
    maxSteps: 50,
    score: null,
    totalInputTokens: 0,
    totalOutputTokens: 0,
    toolCallCount: 0,
    selectedFile: null,
    showDiff: false,
    modifiedFiles: new Set(),
    fileTree: null,
    reconnectAttempts: 0,
    maxReconnectAttempts: 5
};

// =============================================================================
// DOM Elements
// =============================================================================

const elements = {
    // Controls
    problemSelect: document.getElementById('problem-select'),
    maxStepsInput: document.getElementById('max-steps'),
    startBtn: document.getElementById('start-btn'),
    stopBtn: document.getElementById('stop-btn'),

    // Status
    statusIndicator: document.getElementById('status-indicator'),
    stepDisplay: document.getElementById('step-display'),
    scoreDisplay: document.getElementById('score-display'),
    inputTokens: document.getElementById('input-tokens'),
    outputTokens: document.getElementById('output-tokens'),
    toolCount: document.getElementById('tool-count'),

    // Panels
    llmMessages: document.getElementById('llm-messages'),
    toolCalls: document.getElementById('tool-calls'),
    fileTree: document.getElementById('file-tree'),
    fileContent: document.getElementById('file-content'),
    currentFilePath: document.getElementById('current-file-path'),

    // Footer
    footer: document.querySelector('.footer'),
    footerToggle: document.getElementById('footer-toggle'),
    logEntries: document.getElementById('log-entries'),

    // Buttons
    refreshTreeBtn: document.getElementById('refresh-tree-btn'),
    toggleDiffBtn: document.getElementById('toggle-diff-btn'),

    // Modal
    modal: document.getElementById('content-modal'),
    modalTitle: document.getElementById('modal-title'),
    modalCode: document.getElementById('modal-code'),
    modalClose: document.getElementById('modal-close')
};

// =============================================================================
// WebSocket Connection
// =============================================================================

function connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    state.ws = new WebSocket(wsUrl);

    state.ws.onopen = () => {
        state.connected = true;
        state.reconnectAttempts = 0;
        updateConnectionStatus();
        logEvent('system', 'Connected to server');
    };

    state.ws.onclose = () => {
        state.connected = false;
        updateConnectionStatus();
        logEvent('system', 'Disconnected from server');

        // Attempt reconnection
        if (state.reconnectAttempts < state.maxReconnectAttempts) {
            state.reconnectAttempts++;
            const delay = Math.min(1000 * Math.pow(2, state.reconnectAttempts), 30000);
            logEvent('system', `Reconnecting in ${delay / 1000}s...`);
            setTimeout(connectWebSocket, delay);
        }
    };

    state.ws.onerror = (error) => {
        console.error('WebSocket error:', error);
        logEvent('error', 'WebSocket error');
    };

    state.ws.onmessage = (event) => {
        try {
            const message = JSON.parse(event.data);
            handleWebSocketMessage(message);
        } catch (e) {
            console.error('Failed to parse message:', e);
        }
    };
}

function handleWebSocketMessage(message) {
    const { type, data, timestamp } = message;

    // Debug logging
    console.log('[WS]', type, data);

    // Log all events (skip pong)
    if (type !== 'pong' && type !== 'ping') {
        logEvent(type, data ? JSON.stringify(data).substring(0, 100) : '');
    }

    switch (type) {
        case 'status':
            handleStatusUpdate(data);
            break;

        case 'eval_started':
            handleEvalStarted(data);
            break;

        case 'eval_stopped':
            handleEvalStopped(data);
            break;

        case 'step_started':
            handleStepStarted(data);
            break;

        case 'llm_request':
            // Add user message indicator
            addLLMMessage('user', 'Sending request...', data.messages_count);
            break;

        case 'llm_response':
            handleLLMResponse(data);
            break;

        case 'tool_call_started':
            handleToolCallStarted(data);
            break;

        case 'tool_call_completed':
            handleToolCallCompleted(data);
            break;

        case 'file_changed':
            handleFileChanged(data);
            break;

        case 'grading_started':
            addLLMMessage('system', 'Running grading...', null);
            break;

        case 'eval_completed':
            handleEvalCompleted(data);
            break;

        case 'error':
            handleError(data);
            break;

        case 'tools_available':
            logEvent('info', `Tools: ${data.tools.join(', ')}`);
            break;

        case 'setup_complete':
            logEvent('info', `Setup complete (${data.result_length} chars)`);
            break;

        case 'file_tree_loaded':
            if (data.tree && !data.tree.error) {
                state.fileTree = data.tree;
                renderFileTree(data.tree);
            }
            break;

        case 'ping':
            state.ws.send(JSON.stringify({ type: 'pong' }));
            break;

        case 'pong':
            // Keep-alive response
            break;

        default:
            console.log('Unknown message type:', type, data);
    }
}

// =============================================================================
// Event Handlers
// =============================================================================

function handleStatusUpdate(data) {
    console.log('[handleStatusUpdate]', data);
    state.running = data.running || false;
    state.step = data.step || 0;
    state.maxSteps = data.max_steps || 50;
    updateUI();
}

function handleEvalStarted(data) {
    console.log('[handleEvalStarted]', data);
    state.running = true;
    state.step = 0;
    state.maxSteps = data.max_steps || 50;
    state.score = null;
    state.totalInputTokens = 0;
    state.totalOutputTokens = 0;
    state.toolCallCount = 0;
    state.modifiedFiles.clear();

    // Clear panels
    elements.llmMessages.innerHTML = '';
    elements.toolCalls.innerHTML = '';

    updateUI();
    addLLMMessage('system', `Evaluation started: ${data.problem_id}`, null);

    // File tree will be loaded via WebSocket event after setup completes
    elements.fileTree.innerHTML = '<div class="empty-state">Loading file tree...</div>';
}

function handleEvalStopped(data) {
    state.running = false;
    updateUI();
    addLLMMessage('system', `Evaluation stopped: ${data.reason}`, null);
}

function handleStepStarted(data) {
    console.log('[handleStepStarted]', data);
    state.step = data.step || 0;
    state.maxSteps = data.max_steps || state.maxSteps || 50;
    updateUI();
}

function handleLLMResponse(data) {
    state.totalInputTokens += data.usage?.input_tokens || 0;
    state.totalOutputTokens += data.usage?.output_tokens || 0;

    // Process content blocks
    for (const block of data.content_blocks || []) {
        if (block.type === 'text') {
            addLLMMessage('assistant', block.text, data.usage);
        } else if (block.type === 'thinking') {
            addLLMMessage('thinking', block.thinking, null);
        } else if (block.type === 'tool_use') {
            // Tool calls are handled separately
        }
    }

    updateUI();
}

function handleToolCallStarted(data) {
    state.toolCallCount++;
    addToolCall(data.tool_name, data.tool_input, null, 'running');
    updateUI();
}

function handleToolCallCompleted(data) {
    updateToolCall(data.tool_name, data.tool_input, data.result, data.error, data.duration_ms);
}

function handleFileChanged(data) {
    state.modifiedFiles.add(data.path);
    updateFileTreeItem(data.path);
    logEvent('file', `${data.change_type}: ${data.path}`);
}

function handleEvalCompleted(data) {
    state.running = false;
    state.score = data.score;
    updateUI();

    const scoreText = data.score !== undefined
        ? `Score: ${(data.score * 100).toFixed(1)}%`
        : 'Completed';

    const details = data.passed !== undefined
        ? ` (${data.passed} passed, ${data.failed} failed)`
        : '';

    addLLMMessage('system', `Evaluation complete! ${scoreText}${details}`, null);
}

function handleError(data) {
    addLLMMessage('error', `Error: ${data.message}`, null);
    logEvent('error', data.message);
}

// =============================================================================
// UI Updates
// =============================================================================

function updateUI() {
    // Update status indicator
    elements.statusIndicator.className = 'status-indicator';
    if (!state.connected) {
        elements.statusIndicator.querySelector('.text').textContent = 'Disconnected';
    } else if (state.running) {
        elements.statusIndicator.classList.add('running');
        elements.statusIndicator.querySelector('.text').textContent = 'Running';
    } else {
        elements.statusIndicator.classList.add('connected');
        elements.statusIndicator.querySelector('.text').textContent = 'Connected';
    }

    // Update controls
    elements.startBtn.disabled = state.running || !state.connected;
    elements.stopBtn.disabled = !state.running;
    elements.problemSelect.disabled = state.running;
    elements.maxStepsInput.disabled = state.running;

    // Update progress (with defaults)
    const step = state.step ?? 0;
    const maxSteps = state.maxSteps ?? 50;
    elements.stepDisplay.textContent = `Step: ${step}/${maxSteps}`;
    elements.scoreDisplay.textContent = state.score !== null
        ? `Score: ${(state.score * 100).toFixed(1)}%`
        : 'Score: --';

    // Update token counts
    elements.inputTokens.textContent = `In: ${formatNumber(state.totalInputTokens || 0)}`;
    elements.outputTokens.textContent = `Out: ${formatNumber(state.totalOutputTokens || 0)}`;

    // Update tool count
    elements.toolCount.textContent = `${state.toolCallCount} calls`;
}

function updateConnectionStatus() {
    updateUI();
}

// =============================================================================
// LLM Messages Panel
// =============================================================================

function addLLMMessage(role, content, usage) {
    // Remove empty state if present
    const emptyState = elements.llmMessages.querySelector('.empty-state');
    if (emptyState) emptyState.remove();

    const messageDiv = document.createElement('div');
    messageDiv.className = `llm-message ${role}`;

    const header = document.createElement('div');
    header.className = 'llm-message-header';

    const roleSpan = document.createElement('span');
    roleSpan.className = 'llm-message-role';
    roleSpan.textContent = role === 'thinking' ? 'Thinking' : role.charAt(0).toUpperCase() + role.slice(1);
    header.appendChild(roleSpan);

    if (usage) {
        const tokensSpan = document.createElement('span');
        tokensSpan.className = 'llm-message-tokens';
        tokensSpan.textContent = `${usage.input_tokens} in / ${usage.output_tokens} out`;
        header.appendChild(tokensSpan);
    }

    const contentDiv = document.createElement('div');
    contentDiv.className = 'llm-message-content';
    contentDiv.textContent = content;

    // Make expandable if content is long
    if (content.length > 500) {
        contentDiv.classList.add('expandable');
        contentDiv.onclick = () => {
            contentDiv.classList.toggle('expanded');
        };
    }

    messageDiv.appendChild(header);
    messageDiv.appendChild(contentDiv);
    elements.llmMessages.appendChild(messageDiv);

    // Auto-scroll
    elements.llmMessages.scrollTop = elements.llmMessages.scrollHeight;
}

// =============================================================================
// Tool Calls Panel
// =============================================================================

function addToolCall(toolName, toolInput, result, status) {
    // Remove empty state if present
    const emptyState = elements.toolCalls.querySelector('.empty-state');
    if (emptyState) emptyState.remove();

    const callDiv = document.createElement('div');
    callDiv.className = `tool-call ${toolName}`;
    callDiv.dataset.toolId = `${toolName}-${Date.now()}`;

    const header = document.createElement('div');
    header.className = 'tool-call-header';

    const nameDiv = document.createElement('div');
    nameDiv.className = 'tool-call-name';

    const icon = document.createElement('span');
    icon.className = 'icon';
    icon.textContent = toolName === 'bash' ? '$' : (toolName === 'editor' ? '{}' : '?');
    nameDiv.appendChild(icon);

    const nameSpan = document.createElement('span');
    nameSpan.textContent = toolName;
    nameDiv.appendChild(nameSpan);

    const meta = document.createElement('div');
    meta.className = 'tool-call-meta';

    const duration = document.createElement('span');
    duration.className = 'tool-call-duration';
    duration.textContent = '--';
    meta.appendChild(duration);

    const statusDot = document.createElement('span');
    statusDot.className = `tool-call-status ${status}`;
    meta.appendChild(statusDot);

    header.appendChild(nameDiv);
    header.appendChild(meta);

    // Toggle expansion on click
    header.onclick = () => callDiv.classList.toggle('expanded');

    const body = document.createElement('div');
    body.className = 'tool-call-body';

    // Input section
    const inputSection = document.createElement('div');
    inputSection.className = 'tool-call-section';

    const inputTitle = document.createElement('div');
    inputTitle.className = 'tool-call-section-title';
    inputTitle.textContent = 'Input';
    inputSection.appendChild(inputTitle);

    const inputContent = document.createElement('div');
    inputContent.className = 'tool-call-input';
    inputContent.textContent = JSON.stringify(toolInput, null, 2);
    inputSection.appendChild(inputContent);

    body.appendChild(inputSection);

    // Result section
    const resultSection = document.createElement('div');
    resultSection.className = 'tool-call-section';

    const resultTitle = document.createElement('div');
    resultTitle.className = 'tool-call-section-title';
    resultTitle.textContent = 'Result';
    resultSection.appendChild(resultTitle);

    const resultContent = document.createElement('div');
    resultContent.className = 'tool-call-result';
    resultContent.textContent = result || 'Waiting...';
    resultSection.appendChild(resultContent);

    body.appendChild(resultSection);

    callDiv.appendChild(header);
    callDiv.appendChild(body);
    elements.toolCalls.appendChild(callDiv);

    // Auto-scroll
    elements.toolCalls.scrollTop = elements.toolCalls.scrollHeight;

    return callDiv;
}

function updateToolCall(toolName, toolInput, result, error, durationMs) {
    // Find the most recent matching tool call
    const calls = elements.toolCalls.querySelectorAll(`.tool-call.${toolName}`);
    const callDiv = calls[calls.length - 1];

    if (!callDiv) return;

    // Update duration
    const duration = callDiv.querySelector('.tool-call-duration');
    if (duration) {
        duration.textContent = `${durationMs}ms`;
    }

    // Update status
    const statusDot = callDiv.querySelector('.tool-call-status');
    if (statusDot) {
        statusDot.classList.remove('running');
        if (error) statusDot.classList.add('error');
    }

    // Update result
    const resultContent = callDiv.querySelector('.tool-call-result');
    if (resultContent) {
        resultContent.textContent = result || error || 'No output';
        if (error) resultContent.classList.add('error');
    }
}

// =============================================================================
// File Explorer
// =============================================================================

async function loadFileTree() {
    if (!state.connected) return;

    try {
        const response = await fetch('/api/files/tree');
        const tree = await response.json();

        if (tree.error) {
            // Show friendly message based on error
            if (tree.error === 'Container not ready') {
                elements.fileTree.innerHTML = '<div class="empty-state">Waiting for container...</div>';
            } else {
                elements.fileTree.innerHTML = `<div class="empty-state">${tree.error}</div>`;
            }
            return;
        }

        state.fileTree = tree;
        renderFileTree(tree);
    } catch (e) {
        console.error('Failed to load file tree:', e);
        elements.fileTree.innerHTML = '<div class="empty-state">Failed to load files</div>';
    }
}

function renderFileTree(tree) {
    elements.fileTree.innerHTML = '';

    if (!tree.children || Object.keys(tree.children).length === 0) {
        elements.fileTree.innerHTML = '<div class="empty-state">No files found</div>';
        return;
    }

    const rootUl = document.createElement('div');
    rootUl.className = 'tree-root';

    renderTreeNode(tree.children, rootUl);
    elements.fileTree.appendChild(rootUl);
}

function renderTreeNode(children, parentEl) {
    // Sort: directories first, then files, alphabetically
    const entries = Object.entries(children).sort((a, b) => {
        const aIsDir = a[1].type === 'directory';
        const bIsDir = b[1].type === 'directory';
        if (aIsDir !== bIsDir) return bIsDir - aIsDir;
        return a[0].localeCompare(b[0]);
    });

    for (const [name, node] of entries) {
        const item = document.createElement('div');
        item.className = 'tree-item';

        if (node.type === 'directory') {
            const dir = document.createElement('div');
            dir.className = 'tree-directory';
            dir.innerHTML = `
                <span class="tree-icon">&#128193;</span>
                <span class="tree-name">${escapeHtml(name)}</span>
            `;
            dir.onclick = (e) => {
                e.stopPropagation();
                item.classList.toggle('expanded');
            };
            item.appendChild(dir);

            if (node.children && Object.keys(node.children).length > 0) {
                const childrenDiv = document.createElement('div');
                childrenDiv.className = 'tree-children';
                renderTreeNode(node.children, childrenDiv);
                item.appendChild(childrenDiv);
            }
        } else {
            const file = document.createElement('div');
            file.className = 'tree-file';
            if (state.modifiedFiles.has(node.path)) {
                file.classList.add('modified');
            }
            file.dataset.path = node.path;
            file.innerHTML = `
                <span class="tree-icon">&#128196;</span>
                <span class="tree-name">${escapeHtml(name)}</span>
            `;
            file.onclick = (e) => {
                e.stopPropagation();
                selectFile(node.path);
            };
            item.appendChild(file);
        }

        parentEl.appendChild(item);
    }
}

function updateFileTreeItem(path) {
    const fileEl = elements.fileTree.querySelector(`[data-path="${path}"]`);
    if (fileEl) {
        fileEl.classList.add('modified');
    }
}

async function selectFile(path) {
    // Update selection
    const prevSelected = elements.fileTree.querySelector('.tree-file.selected');
    if (prevSelected) prevSelected.classList.remove('selected');

    const fileEl = elements.fileTree.querySelector(`[data-path="${path}"]`);
    if (fileEl) fileEl.classList.add('selected');

    state.selectedFile = path;
    elements.currentFilePath.textContent = path;

    if (state.showDiff) {
        await loadFileDiff(path);
    } else {
        await loadFileContent(path);
    }
}

async function loadFileContent(path) {
    elements.fileContent.innerHTML = '<div class="spinner"></div>';

    try {
        const response = await fetch('/api/files/content', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path })
        });

        const data = await response.json();

        if (data.error) {
            elements.fileContent.innerHTML = `<div class="empty-state">Error: ${data.error}</div>`;
            return;
        }

        const pre = document.createElement('pre');
        const code = document.createElement('code');
        code.textContent = data.content;

        // Detect language from extension
        const ext = path.split('.').pop();
        const langMap = {
            'py': 'python',
            'ts': 'typescript',
            'tsx': 'typescript',
            'js': 'javascript',
            'jsx': 'javascript',
            'json': 'json',
            'sh': 'bash',
            'bash': 'bash'
        };
        if (langMap[ext]) {
            code.classList.add(`language-${langMap[ext]}`);
            hljs.highlightElement(code);
        }

        pre.appendChild(code);
        elements.fileContent.innerHTML = '';
        elements.fileContent.appendChild(pre);
    } catch (e) {
        elements.fileContent.innerHTML = `<div class="empty-state">Failed to load file</div>`;
    }
}

async function loadFileDiff(path) {
    elements.fileContent.innerHTML = '<div class="spinner"></div>';

    try {
        const response = await fetch('/api/files/diff', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ path })
        });

        const data = await response.json();

        if (data.error) {
            elements.fileContent.innerHTML = `<div class="empty-state">Error: ${data.error}</div>`;
            return;
        }

        if (!data.has_changes) {
            elements.fileContent.innerHTML = '<div class="empty-state">No changes</div>';
            return;
        }

        // Render diff
        const diffContainer = document.createElement('div');
        diffContainer.className = 'diff-container';

        for (const line of data.diff || []) {
            const lineDiv = document.createElement('div');
            lineDiv.className = `diff-line ${line.type}`;

            const lineNum = document.createElement('span');
            lineNum.className = 'diff-line-number';
            lineNum.textContent = line.line;

            const lineContent = document.createElement('span');
            lineContent.className = 'diff-line-content';
            lineContent.textContent = line.text;

            lineDiv.appendChild(lineNum);
            lineDiv.appendChild(lineContent);
            diffContainer.appendChild(lineDiv);
        }

        elements.fileContent.innerHTML = '';
        elements.fileContent.appendChild(diffContainer);
    } catch (e) {
        elements.fileContent.innerHTML = `<div class="empty-state">Failed to load diff</div>`;
    }
}

// =============================================================================
// Event Log
// =============================================================================

function logEvent(type, message) {
    const entry = document.createElement('div');
    entry.className = 'log-entry';

    const time = document.createElement('span');
    time.className = 'log-time';
    time.textContent = new Date().toLocaleTimeString();

    const typeSpan = document.createElement('span');
    typeSpan.className = 'log-type';
    typeSpan.textContent = type;

    const msg = document.createElement('span');
    msg.className = 'log-message';
    msg.textContent = message;

    entry.appendChild(time);
    entry.appendChild(typeSpan);
    entry.appendChild(msg);

    elements.logEntries.appendChild(entry);

    // Keep only last 100 entries
    while (elements.logEntries.children.length > 100) {
        elements.logEntries.removeChild(elements.logEntries.firstChild);
    }

    // Auto-scroll
    elements.logEntries.scrollTop = elements.logEntries.scrollHeight;
}

// =============================================================================
// Modal
// =============================================================================

function showModal(title, content) {
    elements.modalTitle.textContent = title;
    elements.modalCode.textContent = content;
    hljs.highlightElement(elements.modalCode);
    elements.modal.classList.add('visible');
}

function hideModal() {
    elements.modal.classList.remove('visible');
}

// =============================================================================
// API Functions
// =============================================================================

async function startEval() {
    const problemId = elements.problemSelect.value;
    const maxSteps = parseInt(elements.maxStepsInput.value) || 50;

    try {
        const response = await fetch('/api/eval/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ problem_id: problemId, max_steps: maxSteps })
        });

        const data = await response.json();
        if (data.error) {
            logEvent('error', data.error);
        }
    } catch (e) {
        logEvent('error', `Failed to start: ${e.message}`);
    }
}

async function stopEval() {
    try {
        const response = await fetch('/api/eval/stop', { method: 'POST' });
        const data = await response.json();
        if (data.error) {
            logEvent('error', data.error);
        }
    } catch (e) {
        logEvent('error', `Failed to stop: ${e.message}`);
    }
}

async function loadProblems() {
    try {
        const response = await fetch('/api/problems');
        const data = await response.json();

        if (data.problems) {
            elements.problemSelect.innerHTML = '';
            for (const problem of data.problems) {
                const option = document.createElement('option');
                option.value = problem.id;
                option.textContent = problem.id;
                option.title = problem.description;
                elements.problemSelect.appendChild(option);
            }
        }
    } catch (e) {
        console.error('Failed to load problems:', e);
    }
}

// =============================================================================
// Panel Resizing
// =============================================================================

function setupResizers() {
    const resizer1 = document.getElementById('resizer-1');
    const resizer2 = document.getElementById('resizer-2');
    const llmPanel = document.getElementById('llm-panel');
    const toolsPanel = document.getElementById('tools-panel');
    const filesPanel = document.getElementById('files-panel');

    let isResizing = false;
    let currentResizer = null;

    function startResize(e, resizer) {
        isResizing = true;
        currentResizer = resizer;
        resizer.classList.add('active');
        document.body.style.cursor = 'col-resize';
        e.preventDefault();
    }

    function doResize(e) {
        if (!isResizing) return;

        const container = document.querySelector('.main-content');
        const containerRect = container.getBoundingClientRect();
        const x = e.clientX - containerRect.left;

        if (currentResizer === resizer1) {
            const newWidth = Math.max(200, Math.min(x, containerRect.width - 400));
            llmPanel.style.flex = 'none';
            llmPanel.style.width = `${newWidth}px`;
        } else if (currentResizer === resizer2) {
            const llmWidth = llmPanel.offsetWidth;
            const newToolsWidth = Math.max(200, Math.min(x - llmWidth - 6, containerRect.width - llmWidth - 200));
            toolsPanel.style.flex = 'none';
            toolsPanel.style.width = `${newToolsWidth}px`;
        }
    }

    function stopResize() {
        if (!isResizing) return;
        isResizing = false;
        if (currentResizer) currentResizer.classList.remove('active');
        currentResizer = null;
        document.body.style.cursor = '';
    }

    resizer1.addEventListener('mousedown', (e) => startResize(e, resizer1));
    resizer2.addEventListener('mousedown', (e) => startResize(e, resizer2));
    document.addEventListener('mousemove', doResize);
    document.addEventListener('mouseup', stopResize);
}

// =============================================================================
// Utilities
// =============================================================================

function formatNumber(num) {
    if (num >= 1000000) return (num / 1000000).toFixed(1) + 'M';
    if (num >= 1000) return (num / 1000).toFixed(1) + 'k';
    return num.toString();
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// =============================================================================
// Event Listeners
// =============================================================================

function setupEventListeners() {
    // Control buttons
    elements.startBtn.addEventListener('click', startEval);
    elements.stopBtn.addEventListener('click', stopEval);

    // Footer toggle
    elements.footerToggle.addEventListener('click', () => {
        elements.footer.classList.toggle('expanded');
    });

    // File tree refresh
    elements.refreshTreeBtn.addEventListener('click', loadFileTree);

    // Diff toggle
    elements.toggleDiffBtn.addEventListener('click', () => {
        state.showDiff = !state.showDiff;
        elements.toggleDiffBtn.classList.toggle('active', state.showDiff);
        if (state.selectedFile) {
            if (state.showDiff) {
                loadFileDiff(state.selectedFile);
            } else {
                loadFileContent(state.selectedFile);
            }
        }
    });

    // Modal close
    elements.modalClose.addEventListener('click', hideModal);
    elements.modal.addEventListener('click', (e) => {
        if (e.target === elements.modal) hideModal();
    });

    // Keyboard shortcuts
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') hideModal();
    });
}

// =============================================================================
// Initialization
// =============================================================================

function init() {
    setupEventListeners();
    setupResizers();
    loadProblems();
    connectWebSocket();

    // Initial UI update
    updateUI();

    // Keep-alive ping
    setInterval(() => {
        if (state.ws && state.ws.readyState === WebSocket.OPEN) {
            state.ws.send(JSON.stringify({ type: 'ping' }));
        }
    }, 25000);
}

// Start the app
document.addEventListener('DOMContentLoaded', init);
