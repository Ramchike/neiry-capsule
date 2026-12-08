const { defineConfig } = require('@playwright/test');
const fs = require('node:fs');
const chrome = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
module.exports = defineConfig({
  testDir: './ui-tests',
  use: { baseURL: 'http://127.0.0.1:18744', launchOptions: fs.existsSync(chrome) ? {executablePath: chrome} : {} },
  webServer: { command: 'python3 -m http.server 18744 --bind 127.0.0.1 --directory dashboard', port: 18744, reuseExistingServer: false },
});
