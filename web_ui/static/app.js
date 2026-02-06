/**
 * AI Agent Evaluation Dashboard - Frontend JavaScript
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
    maxReconnectAttempts: 5,
    lastEventTime: null
};

// =============================================================================
// DOM Elements
// =============================================================================

const elements = {
    // Controls
    providerSelect: document.getElementById('provider-select'),
    modelSelect: document.getElementById('model-select'),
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
    footerToggle: document.getElementById('footer-toggle'),
    logEntries: document.getElementById('log-entries'),

    // Buttons
    refreshTreeBtn: document.getElementById('refresh-tree-btn'),
    toggleDiffBtn: document.getElementById('toggle-diff-btn'),
    changesCount: document.getElementById('changes-count'),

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
        updateUI();
        logEvent('system', 'Connected to server');
    };

    state.ws.onclose = () => {
        state.connected = false;
        updateUI();
        logEvent('system', 'Disconnected from server');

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

    console.log('[WS] Received:', type, data ? JSON.stringify(data).substring(0, 200) : 'no data');

    // Log events (skip pings)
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
        case 'file_tree_loaded':
            if (data.tree && !data.tree.error) {
                state.fileTree = data.tree;
                renderFileTree(data.tree);
            }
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
        case 'system_prompt':
            handleSystemPrompt(data);
            break;
        case 'ping':
            state.ws.send(JSON.stringify({ type: 'pong' }));
            break;
        case 'pong':
            break;
        default:
            console.log('Unknown message type:', type, data);
    }
}

// =============================================================================
// Event Handlers
// =============================================================================

function handleStatusUpdate(data) {
    state.running = data.running || false;
    state.step = data.step || 0;
    state.maxSteps = data.max_steps || 50;
    updateUI();
}

function handleEvalStarted(data) {
    state.running = true;
    state.step = 0;
    state.maxSteps = data.max_steps || 50;
    state.score = null;
    state.totalInputTokens = 0;
    state.totalOutputTokens = 0;
    state.toolCallCount = 0;
    state.modifiedFiles.clear();

    elements.llmMessages.innerHTML = '';
    elements.toolCalls.innerHTML = '';

    // Reset changes counter
    elements.changesCount.classList.add('hidden');
    elements.changesCount.textContent = '0 changes';

    updateUI();
    addLLMMessage('system', `Evaluation started: ${data.problem_id}`, null);
    elements.fileTree.innerHTML = '<div class="empty-state">Loading file tree...</div>';
}

function handleEvalStopped(data) {
    state.running = false;
    updateUI();
    addLLMMessage('system', `Evaluation stopped: ${data.reason}`, null);
}

function handleStepStarted(data) {
    state.step = data.step || 0;
    state.maxSteps = data.max_steps || state.maxSteps || 50;
    updateUI();
}

function handleLLMResponse(data) {
    state.totalInputTokens += data.usage?.input_tokens || 0;
    state.totalOutputTokens += data.usage?.output_tokens || 0;

    for (const block of data.content_blocks || []) {
        if (block.type === 'text') {
            addLLMMessage('assistant', block.text, data.usage);
        } else if (block.type === 'thinking') {
            addLLMMessage('thinking', block.thinking, null);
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
    updateFileTreeIndicators();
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

function handleSystemPrompt(data) {
    // Show only the problem description (not full prompt with instructions)
    if (data && data.setup_result) {
        addLLMMessage('task', data.setup_result, null);
        logEvent('info', 'Task description displayed');
    }
}

// =============================================================================
// UI Updates
// =============================================================================

function updateUI() {
    // Status indicator
    elements.statusIndicator.className = 'status-indicator';
    const statusText = elements.statusIndicator.querySelector('.status-text');

    if (!state.connected) {
        statusText.textContent = 'Disconnected';
    } else if (state.running) {
        elements.statusIndicator.classList.add('running');
        statusText.textContent = 'Running';
    } else {
        elements.statusIndicator.classList.add('connected');
        statusText.textContent = 'Connected';
    }

    // Controls
    elements.startBtn.disabled = state.running || !state.connected;
    elements.stopBtn.disabled = !state.running;
    elements.problemSelect.disabled = state.running;
    elements.maxStepsInput.disabled = state.running;

    // Progress
    const step = state.step ?? 0;
    const maxSteps = state.maxSteps ?? 50;
    elements.stepDisplay.textContent = `${step}/${maxSteps}`;
    elements.scoreDisplay.textContent = state.score !== null
        ? `${(state.score * 100).toFixed(1)}%`
        : '--';

    // Tokens
    elements.inputTokens.textContent = `In: ${formatNumber(state.totalInputTokens || 0)}`;
    elements.outputTokens.textContent = `Out: ${formatNumber(state.totalOutputTokens || 0)}`;

    // Tool count
    elements.toolCount.textContent = `${state.toolCallCount} calls`;
}

// =============================================================================
// LLM Messages Panel
// =============================================================================

function addLLMMessage(role, content, usage) {
    const emptyState = elements.llmMessages.querySelector('.empty-state');
    if (emptyState) emptyState.remove();

    const messageDiv = document.createElement('div');
    messageDiv.className = 'message-item';

    const meta = document.createElement('div');
    meta.className = 'message-meta';

    const roleBadge = document.createElement('span');
    roleBadge.className = `role-badge ${role}`;
    roleBadge.textContent = role.charAt(0).toUpperCase() + role.slice(1);
    meta.appendChild(roleBadge);

    if (usage) {
        const tokens = document.createElement('span');
        tokens.textContent = `${usage.input_tokens + usage.output_tokens} tokens`;
        meta.appendChild(tokens);
    }

    const contentDiv = document.createElement('div');
    let extraClass = '';
    if (role === 'thinking') extraClass = ' thinking';
    if (role === 'prompt') extraClass = ' prompt-content';
    if (role === 'task') extraClass = ' task-content';
    contentDiv.className = `message-content${extraClass}`;
    contentDiv.textContent = content;

    if (content.length > 400) {
        contentDiv.classList.add('expandable');
        contentDiv.onclick = () => contentDiv.classList.toggle('expanded');
    }

    messageDiv.appendChild(meta);
    messageDiv.appendChild(contentDiv);
    elements.llmMessages.appendChild(messageDiv);
    elements.llmMessages.scrollTop = elements.llmMessages.scrollHeight;
}

// =============================================================================
// Tool Calls Panel
// =============================================================================

function addToolCall(toolName, toolInput, result, status) {
    const emptyState = elements.toolCalls.querySelector('.empty-state');
    if (emptyState) emptyState.remove();

    const toolDiv = document.createElement('div');
    toolDiv.className = 'tool-item';
    toolDiv.dataset.toolId = `${toolName}-${Date.now()}`;

    // Track if this tool call modifies a file
    const filePath = toolInput?.path || toolInput?.file_path;
    const isFileEdit = toolName === 'editor' && toolInput?.command !== 'view' && filePath;
    if (isFileEdit) {
        toolDiv.dataset.filePath = filePath;
        toolDiv.classList.add('file-edit');
    }

    const header = document.createElement('div');
    header.className = 'tool-header';

    // Icon
    const icon = document.createElement('div');
    icon.className = `tool-icon ${toolName}`;
    icon.textContent = toolName === 'bash' ? 'SH' : (toolName === 'editor' ? 'ED' : toolName.substring(0, 2).toUpperCase());
    header.appendChild(icon);

    // Name
    const name = document.createElement('span');
    name.className = 'tool-name';
    name.textContent = toolName;
    header.appendChild(name);

    // File link for editor commands
    if (isFileEdit) {
        const fileLink = document.createElement('span');
        fileLink.className = 'tool-file-link';
        fileLink.textContent = filePath.split('/').pop();
        fileLink.title = `View ${filePath}`;
        fileLink.addEventListener('click', (e) => {
            e.stopPropagation();
            viewFileDiff(filePath);
        });
        header.appendChild(fileLink);
    }

    // Meta (duration + status)
    const meta = document.createElement('div');
    meta.className = 'tool-meta';

    const duration = document.createElement('span');
    duration.className = 'tool-duration';
    duration.textContent = '--';
    meta.appendChild(duration);

    const statusDot = document.createElement('div');
    statusDot.className = `tool-status ${status}`;
    meta.appendChild(statusDot);

    header.appendChild(meta);
    toolDiv.appendChild(header);

    // Preview
    const preview = document.createElement('div');
    preview.className = 'tool-preview';
    const inputStr = JSON.stringify(toolInput);
    preview.textContent = inputStr.length > 60 ? inputStr.substring(0, 60) + '...' : inputStr;
    toolDiv.appendChild(preview);

    // Details (hidden by default)
    const details = document.createElement('div');
    details.className = 'tool-details';

    const inputSection = document.createElement('div');
    inputSection.className = 'tool-details-section';
    inputSection.innerHTML = `<div class="tool-details-label">Input</div><div class="tool-details-content">${escapeHtml(JSON.stringify(toolInput, null, 2))}</div>`;
    details.appendChild(inputSection);

    const resultSection = document.createElement('div');
    resultSection.className = 'tool-details-section';
    resultSection.innerHTML = `<div class="tool-details-label">Result</div><div class="tool-details-content">Waiting...</div>`;
    details.appendChild(resultSection);

    toolDiv.appendChild(details);

    // Toggle expand on click
    toolDiv.addEventListener('click', () => toolDiv.classList.toggle('expanded'));

    elements.toolCalls.appendChild(toolDiv);
    elements.toolCalls.scrollTop = elements.toolCalls.scrollHeight;

    return toolDiv;
}

function updateToolCall(toolName, toolInput, result, error, durationMs) {
    const tools = elements.toolCalls.querySelectorAll('.tool-item');
    const toolDiv = tools[tools.length - 1];
    if (!toolDiv) return;

    // Duration
    const duration = toolDiv.querySelector('.tool-duration');
    if (duration) duration.textContent = `${durationMs}ms`;

    // Status
    const statusDot = toolDiv.querySelector('.tool-status');
    if (statusDot) {
        statusDot.classList.remove('running');
        statusDot.classList.add(error ? 'error' : 'success');
    }

    // Result
    const resultContent = toolDiv.querySelector('.tool-details-section:last-child .tool-details-content');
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

    // Get the root path (usually /home/ubuntu/project)
    const rootPath = tree.path || '/home/ubuntu/project';

    renderTreeNode(tree.children, elements.fileTree, 0, rootPath);

    // Update change indicators after rendering
    if (state.modifiedFiles.size > 0) {
        updateFileTreeIndicators();
    }
}

function renderTreeNode(children, parentEl, depth, currentPath) {
    const entries = Object.entries(children).sort((a, b) => {
        const aIsDir = a[1].type === 'directory';
        const bIsDir = b[1].type === 'directory';
        if (aIsDir !== bIsDir) return bIsDir - aIsDir;
        return a[0].localeCompare(b[0]);
    });

    for (const [name, node] of entries) {
        const item = document.createElement('div');
        item.className = 'tree-item';
        item.style.paddingLeft = `${16 + depth * 16}px`;

        // Icon
        const icon = document.createElement('span');
        icon.className = 'tree-icon';
        if (node.type === 'directory') {
            icon.innerHTML = '<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M3 7v10a2 2 0 002 2h14a2 2 0 002-2V9a2 2 0 00-2-2h-6l-2-2H5a2 2 0 00-2 2z"/></svg>';
        } else {
            icon.innerHTML = '<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24"><path d="M13 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V9z"/><path d="M13 2v7h7"/></svg>';
        }
        item.appendChild(icon);

        // Name
        const nameSpan = document.createElement('span');
        nameSpan.className = 'tree-name';
        nameSpan.textContent = name;
        item.appendChild(nameSpan);

        if (node.type === 'directory') {
            // Build the folder path for tracking changes
            const folderPath = currentPath ? `${currentPath}/${name}` : name;
            item.dataset.folderPath = node.path || folderPath;

            item.addEventListener('click', (e) => {
                e.stopPropagation();
                item.classList.toggle('expanded');
            });

            parentEl.appendChild(item);

            if (node.children && Object.keys(node.children).length > 0) {
                const childContainer = document.createElement('div');
                childContainer.className = 'tree-children';
                renderTreeNode(node.children, childContainer, depth + 1, node.path || folderPath);
                parentEl.appendChild(childContainer);
            }
        } else {
            item.dataset.path = node.path;
            item.addEventListener('click', (e) => {
                e.stopPropagation();
                selectFile(node.path);
            });
            parentEl.appendChild(item);
        }
    }
}

function updateFileTreeIndicators() {
    // Update changes counter in header
    const changeCount = state.modifiedFiles.size;
    if (changeCount > 0) {
        elements.changesCount.textContent = `${changeCount} change${changeCount > 1 ? 's' : ''}`;
        elements.changesCount.classList.remove('hidden');
    } else {
        elements.changesCount.classList.add('hidden');
    }

    // Build a set of folder paths that have changes
    const foldersWithChanges = new Map(); // path -> count of changes

    for (const filePath of state.modifiedFiles) {
        // Get all parent folders
        const parts = filePath.split('/');
        for (let i = 1; i < parts.length; i++) {
            const folderPath = parts.slice(0, i).join('/');
            foldersWithChanges.set(folderPath, (foldersWithChanges.get(folderPath) || 0) + 1);
        }
    }

    // Update file items
    const items = elements.fileTree.querySelectorAll('.tree-item');
    items.forEach(item => {
        const path = item.dataset.path;
        const folderPath = item.dataset.folderPath;

        // Remove existing indicators
        const existingIndicator = item.querySelector('.change-indicator');
        const existingCount = item.querySelector('.change-count');
        if (existingIndicator) existingIndicator.remove();
        if (existingCount) existingCount.remove();

        // Check if this is a modified file
        if (path && state.modifiedFiles.has(path)) {
            item.classList.add('modified');
            const indicator = document.createElement('span');
            indicator.className = 'change-indicator';
            indicator.title = 'File modified - click to view diff';
            indicator.addEventListener('click', (e) => {
                e.stopPropagation();
                viewFileDiff(path);
            });
            item.appendChild(indicator);
        }
        // Check if this is a folder with changes inside
        else if (folderPath && foldersWithChanges.has(folderPath)) {
            const count = foldersWithChanges.get(folderPath);
            item.classList.add('has-changes');

            // Add count badge
            const countBadge = document.createElement('span');
            countBadge.className = 'change-count';
            countBadge.textContent = count;
            countBadge.title = `${count} file${count > 1 ? 's' : ''} modified`;
            item.appendChild(countBadge);

            // Add indicator dot
            const indicator = document.createElement('span');
            indicator.className = 'change-indicator';
            indicator.title = `${count} file${count > 1 ? 's' : ''} modified inside`;
            item.appendChild(indicator);
        }
    });
}

function viewFileDiff(path) {
    // Enable diff mode and select the file
    state.showDiff = true;
    elements.toggleDiffBtn.classList.add('active');
    selectFile(path);

    // Also expand parent folders to make the file visible
    expandToFile(path);
}

function expandToFile(path) {
    const parts = path.split('/');
    let currentPath = '';

    for (let i = 0; i < parts.length - 1; i++) {
        currentPath += (i > 0 ? '/' : '') + parts[i];
        const folderItem = elements.fileTree.querySelector(`.tree-item[data-folder-path="${currentPath}"]`);
        if (folderItem && !folderItem.classList.contains('expanded')) {
            folderItem.classList.add('expanded');
        }
    }
}

async function selectFile(path) {
    // Update selection
    const items = elements.fileTree.querySelectorAll('.tree-item');
    items.forEach(item => item.classList.remove('selected'));

    const fileItem = Array.from(items).find(item => item.dataset.path === path);
    if (fileItem) fileItem.classList.add('selected');

    state.selectedFile = path;
    elements.currentFilePath.textContent = path;

    if (state.showDiff) {
        await loadFileDiff(path);
    } else {
        await loadFileContent(path);
    }
}

async function loadFileContent(path) {
    elements.fileContent.innerHTML = '<div class="empty-state">Loading...</div>';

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

        const lines = data.content.split('\n');
        let html = '';

        // Show cache indicator if content is from cache
        if (data.cached) {
            html += '<div class="cache-indicator">📋 Cached (initial state)</div>';
        }

        lines.forEach((line, i) => {
            html += `<div class="code-line"><span class="line-num">${i + 1}</span><span class="line-content">${escapeHtml(line)}</span></div>`;
        });

        elements.fileContent.innerHTML = html;
    } catch (e) {
        elements.fileContent.innerHTML = '<div class="empty-state">Failed to load file</div>';
    }
}

async function loadFileDiff(path) {
    elements.fileContent.innerHTML = '<div class="empty-state">Loading diff...</div>';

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

        let html = '';
        for (const line of data.diff || []) {
            const lineClass = line.type === 'insert' ? 'diff-line insert' : (line.type === 'delete' ? 'diff-line delete' : 'code-line');
            html += `<div class="${lineClass}"><span class="line-num">${line.line}</span><span class="line-content">${escapeHtml(line.text)}</span></div>`;
        }

        elements.fileContent.innerHTML = html;
    } catch (e) {
        elements.fileContent.innerHTML = '<div class="empty-state">Failed to load diff</div>';
    }
}

// =============================================================================
// Event Log
// =============================================================================

function logEvent(type, message) {
    state.lastEventTime = new Date();

    // Update footer time display
    const timeDisplay = document.querySelector('.event-time');
    if (timeDisplay) {
        timeDisplay.textContent = state.lastEventTime.toLocaleTimeString();
    }

    const entry = document.createElement('div');
    entry.className = 'log-entry';

    entry.innerHTML = `
        <span class="log-time">${state.lastEventTime.toLocaleTimeString()}</span>
        <span class="log-type">${type}</span>
        <span class="log-message">${escapeHtml(message)}</span>
    `;

    elements.logEntries.appendChild(entry);

    // Keep only last 100
    while (elements.logEntries.children.length > 100) {
        elements.logEntries.removeChild(elements.logEntries.firstChild);
    }

    elements.logEntries.scrollTop = elements.logEntries.scrollHeight;
}

// =============================================================================
// API Functions
// =============================================================================

async function startEval() {
    const problemId = elements.problemSelect.value;
    const maxSteps = parseInt(elements.maxStepsInput.value) || 50;
    const provider = elements.providerSelect.value;
    const model = elements.modelSelect.value;

    logEvent('info', `Starting eval with ${provider}/${model}`);

    try {
        const response = await fetch('/api/eval/start', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                problem_id: problemId,
                max_steps: maxSteps,
                provider: provider,
                model: model
            })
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

// Provider/model data cache
let providersData = {};

async function loadProviders() {
    try {
        const response = await fetch('/api/providers');
        const data = await response.json();

        if (data.providers) {
            // Cache provider data for model updates
            for (const provider of data.providers) {
                providersData[provider.id] = provider;
            }

            // Populate provider dropdown
            elements.providerSelect.innerHTML = '';
            for (const provider of data.providers) {
                const option = document.createElement('option');
                option.value = provider.id;
                option.textContent = provider.name + (provider.configured ? '' : ' (No API key)');
                option.disabled = !provider.configured;
                elements.providerSelect.appendChild(option);
            }

            // Select first configured provider
            const configuredProvider = data.providers.find(p => p.configured);
            if (configuredProvider) {
                elements.providerSelect.value = configuredProvider.id;
                updateModelOptions(configuredProvider.id);
            }
        }
    } catch (e) {
        console.error('Failed to load providers:', e);
    }
}

function updateModelOptions(providerId) {
    const provider = providersData[providerId];
    if (!provider) return;

    elements.modelSelect.innerHTML = '';
    for (const model of provider.models) {
        const option = document.createElement('option');
        option.value = model.id;
        option.textContent = model.name;
        elements.modelSelect.appendChild(option);
    }
}

// =============================================================================
// Modal
// =============================================================================

function showModal(title, content) {
    elements.modalTitle.textContent = title;
    elements.modalCode.textContent = content;
    elements.modal.classList.add('visible');
}

function hideModal() {
    elements.modal.classList.remove('visible');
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
    elements.startBtn.addEventListener('click', startEval);
    elements.stopBtn.addEventListener('click', stopEval);

    // Footer toggle
    elements.footerToggle.addEventListener('click', () => {
        document.querySelector('.footer-wrapper').classList.toggle('footer-expanded');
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

    // Modal
    elements.modalClose.addEventListener('click', hideModal);
    elements.modal.addEventListener('click', (e) => {
        if (e.target === elements.modal) hideModal();
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') hideModal();
    });
}

// =============================================================================
// Initialization
// =============================================================================

function init() {
    console.log('%c[APP] Version 3.0 - Task Description Display', 'color: green; font-weight: bold; font-size: 14px;');
    setupEventListeners();
    loadProviders();
    loadProblems();
    connectWebSocket();
    updateUI();

    // Provider change handler
    elements.providerSelect.addEventListener('change', (e) => {
        updateModelOptions(e.target.value);
    });

    // Keep-alive
    setInterval(() => {
        if (state.ws && state.ws.readyState === WebSocket.OPEN) {
            state.ws.send(JSON.stringify({ type: 'ping' }));
        }
    }, 25000);
}

document.addEventListener('DOMContentLoaded', init);
