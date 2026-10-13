// TENNO TRADE WFM sign-in, native Windows WebView2 host.
// Uses the installed Evergreen Runtime, no pythonnet / Qt / remote debugging.
// A persistent app-specific user-data folder allows ordinary challenge cookies
// to survive retries. Cookie contents travel only through an inherited pipe.
using System;
using System.IO;
using System.Linq;
using System.Drawing;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace TennoTradeWfmLogin {
    internal sealed class LoginForm : Form {
        private readonly WebView2 view = new WebView2();
        private readonly Label status = new Label();
        private readonly System.Windows.Forms.Timer poll = new System.Windows.Forms.Timer();
        private readonly object pipeLock = new object();
        private readonly StreamWriter output;
        private readonly StreamReader input;
        private string lastCandidate = "";
        private bool checking = false;
        private bool finished = false;
        private bool verified = false;
        private bool triedPublicHome = false;
        private readonly string mode;
        private readonly System.Windows.Forms.Timer probeTimeout = new System.Windows.Forms.Timer();
        protected override bool ShowWithoutActivation { get { return mode != "login"; } }

        internal LoginForm(string modeName) {
            mode = modeName;
            if (mode != "login") {
                ShowInTaskbar = false;
                Opacity = 0;
            }
            Text = "TENNO TRADE — вход Warframe Market";
            StartPosition = FormStartPosition.CenterScreen;
            MinimumSize = new Size(750, 550);
            ClientSize = new Size(1040, 760);
            BackColor = Color.FromArgb(9, 17, 22);
            status.Dock = DockStyle.Bottom;
            status.Height = 45;
            status.Padding = new Padding(16, 12, 8, 8);
            status.ForeColor = Color.Goldenrod;
            status.BackColor = Color.FromArgb(15, 26, 34);
            status.Text = "Войди через Steam на сайте Warframe Market. Окно закроется после подтверждения сессии.";
            view.Dock = DockStyle.Fill;
            Controls.Add(view);
            Controls.Add(status);
            output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false));
            output.AutoFlush = true;
            input = new StreamReader(Console.OpenStandardInput(), Encoding.UTF8);
            poll.Interval = 1700;
            poll.Tick += async (s, e) => await CheckWfmCookie();
            probeTimeout.Interval = 20000;
            probeTimeout.Tick += (s, e) => {
                probeTimeout.Stop();
                if (!finished) {
                    Send(mode == "probe" ? "NONE" : "ERROR\tWebView2 clear timed out");
                    finished = true;
                    Close();
                }
            };
            Shown += async (s, e) => await InitializeBrowser();
            FormClosing += (s, e) => {
                poll.Stop();
                probeTimeout.Stop();
                if (!finished && mode == "login") Send("CANCEL");
            };
            Task.Run(() => ReadCommands());
        }

        private void Send(string line) {
            try { lock(pipeLock) { output.WriteLine(line); } }
            catch (IOException) { }
            catch (ObjectDisposedException) { }
        }

        private void ReadCommands() {
            try {
                string line;
                while ((line = input.ReadLine()) != null) {
                    if (line == "OK") {
                        verified = true;
                        finished = true;
                        if (!IsDisposed && IsHandleCreated) BeginInvoke(new Action(Close));
                        return;
                    }
                    if (line == "RETRY" && !IsDisposed && IsHandleCreated) {
                        BeginInvoke(new Action(() => {
                            if (mode == "probe") {
                                Send("NONE");
                                finished = true;
                                Close();
                            } else {
                                status.Text = "Сессия пока не подтверждена. Заверши вход через Steam на WFM.";
                            }
                        }));
                    }
                    if (line == "CLOSE") {
                        finished = true;
                        if (!IsDisposed && IsHandleCreated) BeginInvoke(new Action(Close));
                        return;
                    }
                }
            } catch (IOException) { }
            catch (ObjectDisposedException) { }
            // Parent disappeared: don't leave an orphan auth window running.
            if (!IsDisposed && IsHandleCreated) {
                try { BeginInvoke(new Action(Close)); } catch (InvalidOperationException) { }
            }
        }

        private async Task InitializeBrowser() {
            bool startupFailed = false;
            try {
                string dir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                          "TennoTrade", "WFM_WebView2_Profile");
                Directory.CreateDirectory(dir);
                // Never use user browser profiles or a browser debugging port.
                CoreWebView2Environment env = await CoreWebView2Environment.CreateAsync(null, dir, null);
                await view.EnsureCoreWebView2Async(env);
                view.CoreWebView2.NewWindowRequested += (sender, args) => {
                    // Steam login can open a new tab. Keep it within this
                    // same WebView2 profile, without creating a second host.
                    args.Handled = true;
                    Uri target;
                    if (Uri.TryCreate(args.Uri, UriKind.Absolute, out target) && target.Scheme == "https")
                        view.CoreWebView2.Navigate(target.AbsoluteUri);
                };
                if (mode == "clear") {
                    // Explicit logout removes only WFM JWTs from this app-owned
                    // profile. Do not touch Chrome, Edge or Steam credentials.
                    var cookies = await view.CoreWebView2.CookieManager.GetCookiesAsync("https://warframe.market/");
                    foreach (var cookie in cookies) {
                        string domain = (cookie.Domain ?? "").TrimStart('.').ToLowerInvariant();
                        if (cookie.Name == "JWT" && (domain == "warframe.market" || domain == "www.warframe.market"))
                            view.CoreWebView2.CookieManager.DeleteCookie(cookie);
                    }
                    Send("CLEARED");
                    finished = true;
                    Close();
                    return;
                }
                if (mode == "probe") {
                    // Offline cookie check: no WFM page load, no visible window.
                    probeTimeout.Start();
                    await CheckWfmCookie();
                    if (String.IsNullOrEmpty(lastCandidate)) {
                        Send("NONE");
                        finished = true;
                        Close();
                    }
                    return;
                }
                view.CoreWebView2.NavigationCompleted += (sender, args) => {
                    if (!args.IsSuccess && !triedPublicHome && mode == "login") {
                        // A direct WFM /auth/signin load sometimes fails in embedded
                        // browsers. Reuse the same persisted WebView2 session at home.
                        triedPublicHome = true;
                        status.Text = "Прямая страница входа недоступна. Открываю главную WFM…";
                        view.CoreWebView2.Navigate("https://warframe.market/");
                    }
                };
                view.Source = new Uri("https://warframe.market/auth/signin");
                poll.Start();
                await CheckWfmCookie();
            } catch (Exception ex) {
                // No URLs/cookies/token in diagnostics: only type and HRESULT.
                Send("ERROR\tWebView2 " + ex.GetType().Name + " HRESULT=0x" + ex.HResult.ToString("X8"));
                finished = true;
                status.Text = "Ошибка запуска WebView2. Подробности в журнале TENNO TRADE.";
                poll.Stop();
                startupFailed = true;
            }
            // .NET Framework's in-box csc.exe targets C# 5, which rejects
            // await inside catch/finally (CS1985). Delay after the handler.
            if (startupFailed) {
                await Task.Delay(1200);
                Close();
            }
        }

        private async Task CheckWfmCookie() {
            if (checking || verified || view.CoreWebView2 == null) return;
            Uri current;
            if (mode == "login") {
                if (!Uri.TryCreate(view.Source == null ? "" : view.Source.AbsoluteUri, UriKind.Absolute, out current)) return;
                string host = current.Host.ToLowerInvariant();
                if (current.Scheme != "https" || (host != "warframe.market" && host != "www.warframe.market")) return;
            }
            checking = true;
            try {
                var cookies = await view.CoreWebView2.CookieManager.GetCookiesAsync("https://warframe.market/");
                foreach (var cookie in cookies) {
                    string domain = (cookie.Domain ?? "").TrimStart('.').ToLowerInvariant();
                    if (cookie.Name != "JWT" || (domain != "warframe.market" && domain != "www.warframe.market")) continue;
                    string value = cookie.Value ?? "";
                    if (value.Length < 8 || value.Length > 8192 || value.Any(char.IsWhiteSpace)) continue;
                    if (value == lastCandidate) continue;
                    lastCandidate = value;
                    // ONLY direct inherited stdout pipe. Never textboxes,
                    // filesystem, clipboard, debug logs or command line.
                    Send("JWT\t" + value);
                    status.Text = "Проверяю подтверждённую сессию через API Warframe Market…";
                    break;
                }
            } catch (Exception ex) {
                // Repeated Chromium navigation transient errors aren't fatal;
                // continue polling without logging security-sensitive data.
                status.Text = "Ожидаю завершения входа на WFM (" + ex.GetType().Name + ")…";
            } finally { checking = false; }
        }

        [STAThread]
        internal static void Main(string[] args) {
            string mode = args.Length > 0 && args[0] == "--probe" ? "probe" :
                          args.Length > 0 && args[0] == "--clear" ? "clear" : "login";
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var form = new LoginForm(mode)) Application.Run(form);
        }
    }
}
