using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class DesktopWindow : Form {
    readonly WebView2 workspace = new WebView2();
    readonly Uri origin;
    readonly Process worker;
    readonly bool smoke;
    readonly Action<string> log;
    readonly System.Windows.Forms.Timer watchdog = new System.Windows.Forms.Timer { Interval = 500 };
    bool initialized, failed;
    public int Result { get; private set; }

    public DesktopWindow(string url, string root, Process worker, bool smoke, Action<string> log) {
        this.origin = new Uri(url);
        this.worker = worker;
        this.smoke = smoke;
        this.log = log;
        Result = smoke ? 1 : 0;
        Text = "EZ-CAD";
        StartPosition = FormStartPosition.CenterScreen;
        MinimumSize = new Size(800, 550);
        Size = new Size(1400, 900);
        WindowState = FormWindowState.Maximized;
        BackColor = Color.FromArgb(23, 28, 32);
        var iconPath = Path.Combine(root, "ezcad.ico");
        if (File.Exists(iconPath)) Icon = new Icon(iconPath);
        workspace.Dock = DockStyle.Fill;
        workspace.DefaultBackgroundColor = BackColor;
        Controls.Add(workspace);
        Shown += async (_, __) => await Initialize();
        watchdog.Tick += (_, __) => {
            if (worker.HasExited) Fail("The local CAD engine stopped (exit " + worker.ExitCode + ").");
        };
        watchdog.Start();
        FormClosed += (_, __) => { watchdog.Stop(); watchdog.Dispose(); };
    }

    bool IsLocal(string address) {
        return Uri.TryCreate(address, UriKind.Absolute, out var target)
            && target.Scheme == origin.Scheme && target.Host == origin.Host
            && target.Port == origin.Port && String.IsNullOrEmpty(target.UserInfo);
    }

    async Task Initialize() {
        try {
            var profile = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "EZ-CAD", "desktop-webview");
            Directory.CreateDirectory(profile);
            var env = await CoreWebView2Environment.CreateAsync(null, profile);
            if (IsDisposed) return;
            await workspace.EnsureCoreWebView2Async(env);
            if (IsDisposed) return;
            var core = workspace.CoreWebView2;
            core.Settings.AreBrowserAcceleratorKeysEnabled = false;
            core.Settings.AreDefaultContextMenusEnabled = false;
            core.Settings.AreDevToolsEnabled = false;
            core.Settings.IsStatusBarEnabled = false;
            core.Settings.IsZoomControlEnabled = false;
            core.Settings.IsSwipeNavigationEnabled = false;
            core.Settings.AreHostObjectsAllowed = false;
            core.Settings.IsWebMessageEnabled = false;
            core.Settings.IsPasswordAutosaveEnabled = false;
            core.Settings.IsGeneralAutofillEnabled = false;
            core.NavigationStarting += (_, e) => { if (!IsLocal(e.Uri)) { e.Cancel = true; log("Blocked external navigation."); } };
            core.NewWindowRequested += (_, e) => { e.Handled = true; log("Blocked new browser window."); };
            core.ProcessFailed += (_, e) => Fail("Desktop rendering process failed: " + e.ProcessFailedKind);
            core.NavigationCompleted += async (_, e) => {
                if (failed || IsDisposed) return;
                if (!e.IsSuccess) { Fail("Embedded workspace navigation failed: " + e.WebErrorStatus); return; }
                if (initialized) return;
                initialized = true;
                log("Embedded CAD window loaded.");
                if (smoke) await Smoke();
            };
            core.Navigate(origin.AbsoluteUri);
            if (smoke) {
                await Task.Delay(TimeSpan.FromSeconds(60));
                if (!IsDisposed && Result != 0) Fail("Embedded desktop acceptance timed out.");
            }
        } catch (Exception ex) { Fail("Cannot initialize desktop workspace: " + ex.Message); }
    }

    async Task Smoke() {
        try {
            // The actual served CAD workspace must be in this embedded control.
            string ready = await workspace.CoreWebView2.ExecuteScriptAsync(
                "Boolean(document.querySelector('#canvas') && document.querySelector('#form') && typeof window.ezcadDecodeSpaceMouseReport==='function')");
            if (ready != "true") throw new Exception("CAD interface or packaged viewport script missing.");
            // Exercise real geometry in the same webview via DevTools' awaitPromise.
            string expression = "(async()=>{const r=await fetch('/api/rebuild',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({model:{version:1,features:[{id:'s',type:'sketch',kind:'rectangle',x:0,y:0,w:20,h:30},{id:'e',type:'extrude',sketch:'s',distance:10}]}})});const x=await r.json();return r.ok&&Math.abs(x.properties.volume-6000)<1e-6&&x.properties.solids===1})()";
            string parameters = System.Text.Json.JsonSerializer.Serialize(new { expression, awaitPromise = true, returnByValue = true });
            string result = await workspace.CoreWebView2.CallDevToolsProtocolMethodAsync("Runtime.evaluate", parameters);
            using (var json = System.Text.Json.JsonDocument.Parse(result)) {
                if (!json.RootElement.GetProperty("result").TryGetProperty("value", out var value) ||
                    value.ValueKind != System.Text.Json.JsonValueKind.True)
                    throw new Exception("Embedded geometry smoke failed: " + result);
            }
            log("Desktop smoke passed: embedded workspace and exact 6000 mm3 geometry.");
            Result = 0;
            Close();
        } catch (Exception ex) { Fail(ex.Message); }
    }

    void Fail(string reason) {
        if (failed || IsDisposed) return;
        failed = true;
        Result = 1;
        log(reason);
        if (!smoke) MessageBox.Show(this, reason, "EZ-CAD", MessageBoxButtons.OK, MessageBoxIcon.Error);
        Close();
    }
}
