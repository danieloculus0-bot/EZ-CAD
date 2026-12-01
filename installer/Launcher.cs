using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Threading;
using System.Windows.Forms;

static class Launcher {
    [STAThread]
    static void Main() {
        bool created;
        using (var mutex = new Mutex(true, @"Local\EZCAD.Launcher", out created)) {
            if (!created) { MessageBox.Show("EZ-CAD is already running.", "EZ-CAD"); return; }
            Application.EnableVisualStyles();
            Process worker = null;
            try {
                string root = AppDomain.CurrentDomain.BaseDirectory;
                var listener = new TcpListener(IPAddress.Loopback, 0);
                listener.Start(); int port = ((IPEndPoint)listener.LocalEndpoint).Port; listener.Stop();
                string url = "http://127.0.0.1:" + port + "/";
                worker = Process.Start(new ProcessStartInfo {
                    FileName = Path.Combine(root, "runtime", "pythonw.exe"),
                    Arguments = "-m ezcad --no-browser --port " + port,
                    WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true
                });
                bool ready = false;
                for (int i = 0; i < 180; i++) {
                    if (worker.HasExited) throw new Exception("The bundled CAD engine stopped before startup.");
                    try {
                        var request = (HttpWebRequest)WebRequest.Create(url);
                        request.Proxy = null; request.Timeout = 500;
                        using (var response = request.GetResponse())
                        using (var reader = new StreamReader(response.GetResponseStream()))
                            ready = reader.ReadToEnd().Contains("EZ-CAD");
                    } catch (WebException) {}
                    if (ready) break;
                    Thread.Sleep(500);
                }
                if (!ready) throw new Exception("The local CAD engine did not start.");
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
            } catch (Exception e) { MessageBox.Show(e.Message,"EZ-CAD startup error",MessageBoxButtons.OK,MessageBoxIcon.Error); }
            finally { if (worker != null) { try { if (!worker.HasExited) {worker.Kill();worker.WaitForExit(5000);} } catch {} worker.Dispose(); } }
        }
    }
}
