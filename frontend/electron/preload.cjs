const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('jarvisDesktop', {
  platform: process.platform,
  isDesktop: true,
  checkWorkspaceAuthorization: (workspaceId, operation) => (
    ipcRenderer.invoke('workspace:authorization-check', {
      workspaceId,
      operation,
    })
  ),
})
