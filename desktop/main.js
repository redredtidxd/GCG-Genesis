'use strict';

const { app, BrowserWindow, Menu, ipcMain, shell } = require('electron');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');

const APP_VERSION = '0.9.0';
const CONFIG_FILE = 'config.json';
const LOG_FILE = 'genesis-desktop.log';
const LOCAL_RENDERER = path.join(__dirname, 'renderer', 'index.html');

let mainWindow = null;
let agentChild = null;
let agentState = 'stopped';
let logs = [];
let serverOrigin = null;

function userDataPath(...parts) {
  return path.join(app.getPath('userData'), ...parts);
}

function ensureUserData() {
  fs.mkdirSync(app.getPath('userData'), { recursive: true });
}

function log(level, message) {
  const clean = String(message ?? '').replace(/\r/g, '').trimEnd();
  if (!clean) return;
  const line = `${new Date().toISOString()} [${level}] ${clean}`;
  logs.push(line);
  if (logs.length > 500) logs = logs.slice(-500);
  try {
    ensureUserData();
    fs.appendFileSync(userDataPath(LOG_FILE), `${line}\n`, 'utf8');
  } catch {
    // Logging must never crash the app.
  }
  if (mainWindow && !mainWindow.isDestroyed()) {
    try {
      mainWindow.webContents.send('desktop:log', line);
    } catch {
      // The remote page may be loading; the log is still kept in memory.
    }
  }
}

function readConfig() {
  try {
    const raw = fs.readFileSync(userDataPath(CONFIG_FILE), 'utf8');
    const parsed = JSON.parse(raw);
    return {
      serverUrl: typeof parsed.serverUrl === 'string' ? parsed.serverUrl : '',
    };
  } catch {
    return { serverUrl: '' };
  }
}

function writeConfig(config) {
  ensureUserData();
  fs.writeFileSync(userDataPath(CONFIG_FILE), JSON.stringify(config, null, 2) + '\n', 'utf8');
}

function normalizeServerUrl(raw) {
  const value = String(raw ?? '').trim();
  if (!value) throw new Error('Enter the Genesis server URL.');
  let url;
  try {
    url = new URL(value);
  } catch {
    throw new Error('The URL is not valid. Example: https://genesis.example.com');
  }
  if (url.protocol !== 'https:' && url.protocol !== 'http:') {
    throw new Error('The URL must start with https:// (http:// is accepted only for localhost).');
  }
  const local = ['localhost', '127.0.0.1', '::1', '[::1]'].includes(url.hostname);
  if (url.protocol === 'http:' && !local) {
    throw new Error('Use HTTPS for a remote Genesis server. HTTP is allowed only for localhost.');
  }
  url.hash = '';
  url.search = '';
  return url.toString().replace(/\/+$/, '');
}

async function testConnection(rawUrl) {
  const base = normalizeServerUrl(rawUrl);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 9000);
  try {
    const response = await fetch(`${base}/api/v1/health`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    const text = await response.text();
    let body = null;
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
    if (!response.ok) {
      throw new Error(`The server answered HTTP ${response.status}. Check the URL and proxy.`);
    }
    if (!body || body.status !== 'ok') {
      throw new Error('The URL answered, but not as a healthy GCG Genesis API.');
    }
    return { ok: true, url: base, data: body };
  } catch (error) {
    const message =
      error && error.name === 'AbortError'
        ? 'Connection timed out after 9 seconds.'
        : error && error.message
          ? error.message
          : 'Connection failed.';
    throw new Error(message);
  } finally {
    clearTimeout(timer);
  }
}

function agentScriptPath() {
  if (app.isPackaged) {
    return path.join(process.resourcesPath, 'agent', 'gpu_watcher_agent.py');
  }
  return path.join(__dirname, '..', 'agent', 'gpu_watcher_agent.py');
}

function findPython() {
  const candidates = process.platform === 'win32' ? ['python', 'py', 'python3'] : ['python3', 'python'];
  return candidates[0];
}

function pushState() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  try {
    mainWindow.webContents.send('desktop:state', getState());
  } catch {
    // Ignore state push errors while navigating.
  }
}

function getState() {
  const config = readConfig();
  return {
    version: APP_VERSION,
    serverUrl: config.serverUrl || '',
    agentState,
    agentPid: agentChild ? agentChild.pid ?? null : null,
    logs: logs.slice(-200),
    userDataPath: app.getPath('userData'),
    logPath: userDataPath(LOG_FILE),
    pythonCommand: findPython(),
    agentScript: agentScriptPath(),
  };
}

function stopAgent() {
  if (!agentChild) {
    agentState = 'stopped';
    return;
  }
  const child = agentChild;
  agentChild = null;
  agentState = 'stopping';
  log('INFO', 'Stopping local hardware agent.');
  try {
    if (process.platform === 'win32' && child.pid) {
      spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true });
    } else {
      child.kill('SIGTERM');
    }
  } catch (error) {
    log('WARN', `Could not stop agent cleanly: ${error.message}`);
  }
  setTimeout(() => {
    if (!agentChild) {
      agentState = 'stopped';
      pushState();
    }
  }, 600);
  pushState();
}

function startAgent(pairingCode) {
  if (agentChild) {
    throw new Error('The local agent is already running.');
  }
  const config = readConfig();
  if (!config.serverUrl) {
    throw new Error('Save the Genesis server URL first.');
  }
  const code = String(pairingCode ?? '').trim();
  if (!code) {
    throw new Error('Enter the one-time pairing code from GPU Watcher.');
  }
  const script = agentScriptPath();
  if (!fs.existsSync(script)) {
    throw new Error(`Agent script not found: ${script}`);
  }
  const python = findPython();
  log('INFO', `Starting local hardware agent with ${python}. Pairing code is not logged.`);
  const child = spawn(python, ['-u', script, '--api-url', config.serverUrl, '--pairing-code', code], {
    cwd: path.dirname(script),
    env: { ...process.env, PYTHONUNBUFFERED: '1' },
    windowsHide: true,
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  agentChild = child;
  agentState = 'running';
  child.stdout.on('data', (chunk) => {
    for (const line of String(chunk).split(/\r?\n/)) {
      if (line.trim()) log('AGENT', line);
    }
  });
  child.stderr.on('data', (chunk) => {
    for (const line of String(chunk).split(/\r?\n/)) {
      if (line.trim()) log('AGENT-ERR', line);
    }
  });
  child.on('error', (error) => {
    log('ERROR', `Could not start the agent (${python}): ${error.message}. Install Python 3.9+ and ensure it is on PATH.`);
    agentChild = null;
    agentState = 'stopped';
    pushState();
  });
  child.on('close', (code) => {
    log('INFO', `Local hardware agent stopped (exit code ${code ?? 'unknown'}).`);
    if (agentChild === child) agentChild = null;
    agentState = 'stopped';
    pushState();
  });
  pushState();
  return { ok: true };
}

function isLocalPage(url) {
  try {
    return new URL(url).protocol === 'file:';
  } catch {
    return false;
  }
}

function buildMenu() {
  const template = [
    {
      label: 'Genesis',
      submenu: [
        {
          label: 'Configuración del escritorio',
          accelerator: 'CmdOrCtrl+,',
          click: () => showLocalPage(),
        },
        { type: 'separator' },
        { label: 'Salir', role: 'quit' },
      ],
    },
    {
      label: 'Ver',
      submenu: [
        { label: 'Recargar', role: 'reload' },
        { label: 'Controles de desarrollo', role: 'toggleDevTools' },
        { type: 'separator' },
        { label: 'Acercar', role: 'zoomIn' },
        { label: 'Alejar', role: 'zoomOut' },
        { label: 'Tamaño real', role: 'resetZoom' },
        { type: 'separator' },
        { label: 'Pantalla completa', role: 'togglefullscreen' },
      ],
    },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

function showLocalPage() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  serverOrigin = null;
  mainWindow.loadFile(LOCAL_RENDERER).catch((error) => log('ERROR', error.message));
}

function createWindow() {
  ensureUserData();
  mainWindow = new BrowserWindow({
    width: 1240,
    height: 820,
    minWidth: 900,
    minHeight: 620,
    backgroundColor: '#0c0f14',
    title: 'Genesis',
    icon: path.join(__dirname, 'build', process.platform === 'win32' ? 'icon.ico' : 'icon.png'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webSecurity: true,
      spellcheck: false,
    },
  });

  mainWindow.setMenuBarVisibility(true);
  log('INFO', `Genesis Desktop ${APP_VERSION} started. Data folder: ${app.getPath('userData')}`);

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://') || url.startsWith('http://')) {
      void shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, targetUrl) => {
    if (isLocalPage(targetUrl)) return;
    try {
      const target = new URL(targetUrl);
      const allowed = serverOrigin && target.origin === serverOrigin;
      if (!allowed) {
        event.preventDefault();
        if (target.protocol === 'https:' || target.protocol === 'http:') {
          void shell.openExternal(targetUrl);
        }
      }
    } catch {
      event.preventDefault();
    }
  });

  mainWindow.webContents.on('did-fail-load', (_event, errorCode, errorDescription, validatedUrl) => {
    if (errorCode === -3) return; // Navigation aborted by a new load.
    log('ERROR', `Page failed to load (${errorCode} ${errorDescription}): ${validatedUrl}`);
    if (serverOrigin) {
      showLocalPage();
    }
  });

  mainWindow.on('closed', () => {
    mainWindow = null;
  });

  showLocalPage();
}

ipcMain.handle('desktop:get-state', () => getState());

ipcMain.handle('desktop:save-server', async (_event, rawUrl) => {
  const base = normalizeServerUrl(rawUrl);
  writeConfig({ serverUrl: base });
  log('INFO', `Server URL saved: ${base}`);
  const result = await testConnection(base);
  return { ...result, state: getState() };
});

ipcMain.handle('desktop:test-connection', async (_event, rawUrl) => {
  const target = rawUrl ? rawUrl : readConfig().serverUrl;
  const result = await testConnection(target);
  log('INFO', `Connection check OK: ${result.url} (Genesis ${result.data.version ?? 'unknown'})`);
  return result;
});

ipcMain.handle('desktop:open-genesis', async () => {
  const config = readConfig();
  if (!config.serverUrl) throw new Error('Save the Genesis server URL first.');
  const check = await testConnection(config.serverUrl);
  serverOrigin = new URL(check.url).origin;
  log('INFO', `Opening Genesis at ${check.url}`);
  await mainWindow.loadURL(check.url);
  return { ok: true };
});

ipcMain.handle('desktop:open-local', () => {
  showLocalPage();
  return { ok: true };
});

ipcMain.handle('desktop:start-agent', (_event, pairingCode) => startAgent(pairingCode));
ipcMain.handle('desktop:stop-agent', () => {
  stopAgent();
  return { ok: true };
});

ipcMain.handle('desktop:open-external', async (_event, url) => {
  if (typeof url === 'string' && /^https?:\/\//i.test(url)) {
    await shell.openExternal(url);
  }
  return { ok: true };
});

ipcMain.handle('desktop:copy-text', (_event, text) => {
  const { clipboard } = require('electron');
  clipboard.writeText(String(text ?? ''));
  return { ok: true };
});

app.whenReady().then(() => {
  app.setAppUserModelId('com.gcg.genesis.desktop');
  buildMenu();
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('before-quit', () => {
  if (agentChild) {
    try {
      agentChild.kill();
    } catch {
      // Best effort on exit.
    }
  }
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
