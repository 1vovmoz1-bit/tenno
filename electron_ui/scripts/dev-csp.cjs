'use strict';
// Vite injects its development CSS through <style> elements. In the packaged
// app index.html must retain the strict Content-Security-Policy. Only the Vite
// serve response is relaxed for style HMR and its loopback WebSocket.
function developmentHtml(html) {
  const style = "style-src 'self';";
  const connect = "connect-src 'self';";
  if (!html.includes(style) || !html.includes(connect)) {
    throw new Error('TENNO TRADE CSP template changed; review dev-only CSP overrides.');
  }
  return html.replace(style, "style-src 'self' 'unsafe-inline';")
    .replace(connect, "connect-src 'self' ws://127.0.0.1:5173;");
}
module.exports = {developmentHtml};
