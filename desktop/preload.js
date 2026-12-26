'use strict';

const { contextBridge, ipcRenderer } = require('electron');

// Only expose the desktop bridge to the bundled local configuration page.
// Remote Genesis pages never receive this API.
if (window.location.protocol === 'file:') {
  contextBridge.exposeInMainWorld('genesisDesktop', {
    getState: () => ipcRenderer.invoke('desktop:get-state'),
    saveServer: (url) => ipcRenderer.invoke('desktop:save-server', url),
    testConnection: (url) => ipcRenderer.invoke('desktop:test-connection', url),
    openGenesis: () => ipcRenderer.invoke('desktop:open-genesis'),
    openLocal: () => ipcRenderer.invoke('desktop:open-local'),
    startAgent: (pairingCode) => ipcRenderer.invoke('desktop:start-agent', pairingCode),
    stopAgent: () => ipcRenderer.invoke('desktop:stop-agent'),
    openExternal: (url) => ipcRenderer.invoke('desktop:open-external', url),
    copyText: (text) => ipcRenderer.invoke('desktop:copy-text', text),
    onLog: (callback) => {
      const listener = (_event, line) => callback(line);
      ipcRenderer.on('desktop:log', listener);
      return () => ipcRenderer.removeListener('desktop:log', listener);
    },
    onState: (callback) => {
      const listener = (_event, state) => callback(state);
      ipcRenderer.on('desktop:state', listener);
      return () => ipcRenderer.removeListener('desktop:state', listener);
    },
  });
}
