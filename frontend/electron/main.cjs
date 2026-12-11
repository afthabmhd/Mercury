// Desktop window for a running Mercury demo. Start `python demo.py` first.
const { app, BrowserWindow, shell } = require('electron')

const URL_TO_LOAD = process.env.MERCURY_URL || 'http://localhost:8000'

function createWindow() {
    const win = new BrowserWindow({
        width: 1440,
        height: 900,
        minWidth: 420,
        backgroundColor: '#101113',
        autoHideMenuBar: true,
        title: 'Mercury',
        webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
    })
    win.webContents.setWindowOpenHandler(({ url }) => {
        if (url.startsWith('https://')) shell.openExternal(url)
        return { action: 'deny' }
    })
    win.loadURL(URL_TO_LOAD).catch(() => win.loadURL('data:text/html,' + encodeURIComponent(
        '<body style="background:#101113;color:#e9e8e4;font:16px system-ui;padding:40px">' +
        'Mercury is not running. Start it with <code>python demo.py</code>, then reopen this window.')))
}

app.whenReady().then(() => {
    createWindow()
    app.on('activate', () => BrowserWindow.getAllWindows().length || createWindow())
})
app.on('window-all-closed', () => process.platform === 'darwin' || app.quit())
