'use strict';

const api = window.genesisDesktop;
const $ = (id) => document.getElementById(id);

const ui = {
  url: $('server-url'),
  saveTest: $('save-test'),
  serverMessage: $('server-message'),
  statusPill: $('status-pill'),
  openGenesis: $('open-genesis'),
  openLocal: $('open-local'),
  agentPill: $('agent-pill'),
  pairing: $('pairing-code'),
  startAgent: $('start-agent'),
  stopAgent: $('stop-agent'),
  agentMessage: $('agent-message'),
  agentRequirement: $('agent-requirement'),
  logOutput: $('log-output'),
  copyLogs: $('copy-logs'),
  dataPath: $('data-path'),
  logPath: $('log-path'),
  version: $('version'),
};

let state = null;

function setMessage(element, text, tone = '') {
  element.textContent = text;
  element.className = `message${tone ? ` ${tone}` : ''}`;
}

function setPill(element, text, tone = '') {
  element.textContent = text;
  element.className = `pill${tone ? ` ${tone}` : ''}`;
}

function renderLogs(lines) {
  ui.logOutput.textContent = (lines || []).join('\n');
  ui.logOutput.scrollTop = ui.logOutput.scrollHeight;
}

function renderState(next) {
  if (!next) return;
  state = next;
  ui.version.textContent = `v${next.version}`;
  if (document.activeElement !== ui.url) ui.url.value = next.serverUrl || '';
  ui.dataPath.textContent = next.userDataPath || '—';
  ui.logPath.textContent = next.logPath || '—';
  renderLogs(next.logs);

  const running = next.agentState === 'running';
  const stopping = next.agentState === 'stopping';
  setPill(ui.agentPill, running ? 'Running' : stopping ? 'Stopping…' : 'Stopped', running ? 'ok' : stopping ? 'warn' : '');
  ui.startAgent.disabled = running || stopping || !next.serverUrl;
  ui.stopAgent.disabled = !running && !stopping;
  ui.pairing.disabled = running || stopping;
  ui.agentRequirement.textContent = `Uses ${next.pythonCommand} with ${next.agentScript}. Python 3.9+ must be on PATH.`;

  const configured = Boolean(next.serverUrl);
  ui.openGenesis.disabled = !configured;
  ui.openLocal.disabled = !configured;
  if (configured && (!ui.serverMessage.textContent || ui.serverMessage.textContent.startsWith('Saved'))) {
    // Keep the last test result; only show a neutral configured hint if empty.
    if (!ui.serverMessage.textContent) {
      setMessage(ui.serverMessage, `Configured server: ${next.serverUrl}`);
      setPill(ui.statusPill, 'Configured', '');
    }
  }
}

async function refresh() {
  try {
    renderState(await api.getState());
  } catch (error) {
    setMessage(ui.serverMessage, `Could not read desktop state: ${error.message}`, 'err');
  }
}

ui.saveTest.addEventListener('click', async () => {
  const raw = ui.url.value.trim();
  if (!raw) {
    setMessage(ui.serverMessage, 'Enter the Genesis server URL first.', 'err');
    return;
  }
  ui.saveTest.disabled = true;
  setMessage(ui.serverMessage, 'Saving and checking connection…');
  setPill(ui.statusPill, 'Checking…', 'warn');
  try {
    const result = await api.saveServer(raw);
    const version = result.data && result.data.version ? `Genesis ${result.data.version}` : 'Genesis';
    setMessage(ui.serverMessage, `Connected: ${version}, database ${result.data.database}.`, 'ok');
    setPill(ui.statusPill, 'Connected', 'ok');
    renderState(result.state);
  } catch (error) {
    setMessage(ui.serverMessage, error.message || 'Connection check failed.', 'err');
    setPill(ui.statusPill, 'Unreachable', 'err');
    await refresh();
  } finally {
    ui.saveTest.disabled = false;
  }
});

ui.openGenesis.addEventListener('click', async () => {
  setMessage(ui.serverMessage, 'Checking the server before opening Genesis…');
  try {
    await api.openGenesis();
  } catch (error) {
    setMessage(ui.serverMessage, error.message || 'Could not open Genesis.', 'err');
  }
});

ui.openLocal.addEventListener('click', async () => {
  try {
    await api.openLocal();
  } catch (error) {
    setMessage(ui.serverMessage, error.message || 'Could not return to settings.', 'err');
  }
});

ui.startAgent.addEventListener('click', async () => {
  const code = ui.pairing.value.trim();
  if (!code) {
    setMessage(ui.agentMessage, 'Enter the one-time pairing code from GPU Watcher.', 'err');
    return;
  }
  setMessage(ui.agentMessage, 'Starting local hardware agent…');
  try {
    await api.startAgent(code);
    ui.pairing.value = '';
    setMessage(ui.agentMessage, 'Agent started. Watch the logs for the pairing result.', 'ok');
    await refresh();
  } catch (error) {
    setMessage(ui.agentMessage, error.message || 'Could not start the agent.', 'err');
  }
});

ui.stopAgent.addEventListener('click', async () => {
  try {
    await api.stopAgent();
    setMessage(ui.agentMessage, 'Stopping the local agent…');
    await refresh();
  } catch (error) {
    setMessage(ui.agentMessage, error.message || 'Could not stop the agent.', 'err');
  }
});

ui.copyLogs.addEventListener('click', async () => {
  try {
    await api.copyText(ui.logOutput.textContent || '');
    setMessage(ui.agentMessage, 'Logs copied to clipboard.', 'ok');
  } catch (error) {
    setMessage(ui.agentMessage, error.message || 'Could not copy logs.', 'err');
  }
});

api.onLog((line) => {
  if (!state) return;
  state.logs = [...(state.logs || []), line].slice(-200);
  renderLogs(state.logs);
});

api.onState((next) => renderState(next));

void refresh();
