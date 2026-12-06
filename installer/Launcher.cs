using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;

static class Launcher {
    [STAThread]
    static int Main(string[] args) {
        bool smoke = Array.IndexOf(args, "--smoke") >= 0;
#if NATIVE_DESKTOP
        bool desktopSmoke = Array.IndexOf(args, "--desktop-smoke") >= 0;
#else
        bool desktopSmoke = false;
#endif
        bool quiet = smoke || desktopSmoke;
        bool created;
        using (var mutex = new Mutex(true, @"Local\EZCAD.Launcher", out created)) {
            if (!created) { if (!quiet) MessageBox.Show("EZ-CAD is already running.", "EZ-CAD"); return 2; }
            Application.EnableVisualStyles();
            Process worker = null;
            StreamWriter log = null;
            object logLock = new object();
            string logPath = null;
            int port = 0;
            try {
                string root = AppDomain.CurrentDomain.BaseDirectory;
                string logDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "EZ-CAD", "logs");
                Directory.CreateDirectory(logDir);
                logPath = Path.Combine(logDir, "startup-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss-fff") + "-" + Process.GetCurrentProcess().Id + ".log");
                log = new StreamWriter(logPath, false) { AutoFlush = true };
                Action<string> write = line => { lock (logLock) { log.WriteLine(DateTime.UtcNow.ToString("o") + " " + line); } };
                write("Install root: " + root);
                // Use console Python with redirected streams and no visible console.
                // pythonw can leave stderr unavailable to BaseHTTPRequestHandler.
                string python = Path.Combine(root, "runtime", "python.exe");
#if NATIVE_DESKTOP
                // Test-only override; normal desktop launches always use the bundled engine.
                if (desktopSmoke && !String.IsNullOrEmpty(Environment.GetEnvironmentVariable("EZCAD_SMOKE_PYTHON")))
                    python = Environment.GetEnvironmentVariable("EZCAD_SMOKE_PYTHON");
#endif
                worker = new Process { StartInfo = new ProcessStartInfo {
                    FileName = python,
                    Arguments = "-u -m ezcad --no-browser --port 0",
                    WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardOutput = true, RedirectStandardError = true
                }};
                worker.OutputDataReceived += (s,e) => {
                    if (e.Data == null) return;
                    write("[stdout] " + e.Data);
                    var match = Regex.Match(e.Data, @"^EZ-CAD: http://127\.0\.0\.1:(\d+)/");
                    int value;
                    if (match.Success && Int32.TryParse(match.Groups[1].Value, out value) && value > 0 && value <= 65535)
                        Interlocked.Exchange(ref port, value);
                };
                worker.ErrorDataReceived += (s,e) => { if (e.Data != null) write("[stderr] " + e.Data); };
                if (!worker.Start()) throw new Exception("Could not start the bundled CAD engine.");
                worker.BeginOutputReadLine();
                worker.BeginErrorReadLine();
                string url = null;
                string lastError = "Waiting for startup announcement.";
                bool ready = false;
                var timer = Stopwatch.StartNew();
                while (timer.Elapsed < TimeSpan.FromSeconds(120)) {
                    if (worker.HasExited) throw new Exception("The bundled CAD engine stopped before startup (exit " + worker.ExitCode + ").");
                    int actualPort = Interlocked.CompareExchange(ref port, 0, 0);
                    if (actualPort > 0) {
                        url = "http://127.0.0.1:" + actualPort + "/";
                        try {
                            var request = (HttpWebRequest)WebRequest.Create(url);
                            request.Proxy = null; request.Timeout = 2000; request.ReadWriteTimeout = 2000;
                            request.AllowAutoRedirect = false;
                            using (var response = (HttpWebResponse)request.GetResponse())
                            using (var reader = new StreamReader(response.GetResponseStream()))
                                ready = response.StatusCode == HttpStatusCode.OK && reader.ReadToEnd().Contains("EZ-CAD");
                            if (ready) break;
                            lastError = "Unexpected workspace response.";
                        } catch (WebException ex) { lastError = ex.Message; }
                        catch (IOException ex) { lastError = ex.Message; }
                    }
                    Thread.Sleep(250);
                }
                if (!ready) throw new Exception("The local CAD engine did not start. " + lastError);
                write("Workspace ready: " + url);
                if (smoke) { write("Launcher smoke passed."); return 0; }
#if NATIVE_DESKTOP
                using (var desktop = new DesktopWindow(url, root, worker, desktopSmoke, write)) {
                    Application.Run(desktop);
                    return desktop.Result;
                }
#else
                Action open = () => Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });
                var form = new Form { Text = "EZ-CAD", Width = 390, Height = 190, StartPosition = FormStartPosition.CenterScreen,
                    BackColor = Color.FromArgb(23,28,32), ForeColor = Color.White, FormBorderStyle = FormBorderStyle.FixedDialog,
                    MaximizeBox = false, Icon = new Icon(Path.Combine(root,"ezcad.ico")) };
                var title = new Label { Text = "EZ-CAD  |  Local workspace", Left = 20, Top = 18, Width = 340, Height = 25, Font = new Font("Segoe UI", 14, FontStyle.Bold), ForeColor = Color.FromArgb(188,243,107) };
                var info = new Label { Text = "CAD engine running. Closing this launcher stops the workspace.", Left = 20, Top = 50, Width = 335, Height = 36 };
                var launch = new Button { Text = "Open workspace", Left = 20, Top = 98, Width = 160, Height = 33, ForeColor = Color.Black };
                var exit = new Button { Text = "Exit EZ-CAD", Left = 190, Top = 98, Width = 150, Height = 33, ForeColor = Color.Black };
                launch.Click += (s,e) => open(); exit.Click += (s,e) => form.Close();
                form.Controls.AddRange(new Control[] { title, info, launch, exit });
                open(); Application.Run(form);
                return 0;
#endif
            } catch (Exception e) {
                if (log != null) { lock (logLock) { log.WriteLine(e.ToString()); } }
                if (!quiet) MessageBox.Show(e.Message + (logPath == null ? "" : "\n\nStartup log: " + logPath), "EZ-CAD startup error", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            } finally {
                if (worker != null) {
                    try {
                        if (!worker.HasExited) worker.Kill();
                        if (worker.WaitForExit(5000)) worker.WaitForExit();
                    } catch {}
                    worker.Dispose();
                }
                lock (logLock) { if (log != null) log.Dispose(); }
            }
        }
    }
}
