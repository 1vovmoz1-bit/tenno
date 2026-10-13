// Native WebView2 is an optional migration helper; Electron provides its own WFM login.
'use strict';
const fs = require('node:fs');
const path = require('node:path');
const pkg = require('./package.json');
const native = path.resolve(__dirname, '..', 'native_webview2', 'build');
const needed = ['WFMLogin.exe', 'Microsoft.Web.WebView2.Core.dll',
                'Microsoft.Web.WebView2.WinForms.dll', 'WebView2Loader.dll'];
const hasNative = needed.every(name => fs.existsSync(path.join(native, name)));
const config = {...pkg.build,
  directories: {...pkg.build.directories, output:process.env.TENNO_BUILD_OUTPUT || 'release'},
  extraResources: [
    {from:'backend_dist/tenno_engine', to:'tenno_engine'},
    {from:'../THIRD_PARTY_NOTICES.txt', to:'licenses/THIRD_PARTY_NOTICES.txt'},
    {from:'../ocr_models/Apache-2.0-LICENSE.txt', to:'licenses/Apache-2.0-LICENSE.txt'},
    ...(hasNative ? [{from:'../native_webview2/build',to:'wfm_native'}] : [])
  ]
};
module.exports = config;
