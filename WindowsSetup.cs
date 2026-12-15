// CaptionKadr online installer for 64-bit Windows. No elevation or system PATH edits.
using System;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Drawing;
using System.Windows.Forms;
using System.Diagnostics;
using System.Reflection;
using System.Net;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Collections.Generic;

[assembly: AssemblyTitle("CaptionKadr Setup")]
[assembly: AssemblyProduct("CaptionKadr")]
[assembly: AssemblyVersion("11.15.2.0")]

class Installer {
    public volatile bool Cancel;
    public Action<int,string> Report;
    readonly string root;
    readonly string mode;
    readonly string cache;
    public readonly string target;
    const string Build = "11.15.2";
    public Installer(string folder, string profile, Action<int,string> progress) {
        root = Path.GetFullPath(folder);
        cache = Path.Combine(root, "downloads");
        mode = profile;
        target = Path.Combine(root, Build + "-" + mode);
        Report = progress;
    }

    void Check() { if (Cancel) throw new OperationCanceledException(); }

    static string Hash(string path) {
        using (var file = File.OpenRead(path))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant();
    }

    string Download(string[] row, int index, int count) {
        Uri uri = new Uri(row[2]);
        string name = Path.GetFileName(uri.LocalPath);
        string label = row[0] == "ffmpeg" ? "Video tools" :
            row[0] == "python" ? "Private runtime" :
            name.EndsWith(".whl") ? name.Split('-')[0] : "Whisper " + mode + " / " + name;
        string file = Path.Combine(cache, row[1].Substring(0,12) + "-" + name);
        int progress = 2 + index * 71 / count;
        string title = String.Format("{0} of {1}    {2}", index+1, count, label);
        Report(progress, title);
        if (File.Exists(file)) {
            if (Hash(file) == row[1]) return file;
            File.Delete(file);
        }
        for (int attempt = 0; ; attempt++) {
            Check();
            string temp = file + ".part";
            try {
                var req = (HttpWebRequest)WebRequest.Create(uri);
                req.UserAgent = "CaptionKadr-Setup/11.15.2";
                req.Timeout = 35000;
                req.ReadWriteTimeout = 35000;
                req.AllowAutoRedirect = true;
                using (var response = (HttpWebResponse)req.GetResponse()) {
                    if (response.ResponseUri.Scheme != "https" || response.StatusCode != HttpStatusCode.OK)
                        throw new IOException("Unexpected download response");
                    using (var stream = response.GetResponseStream())
                    using (var output = File.Create(temp)) {
                        byte[] buf = new byte[131072];
                        int length;
                        long total = 0, last = 0;
                        while ((length = stream.Read(buf,0,buf.Length)) > 0) {
                            Check();
                            output.Write(buf,0,length);
                            total += length;
                            if (total > 512L*1024*1024) throw new IOException("Unexpected download size");
                            if (total - last > 2000000) {
                                Report(progress, title + "    " + total/1000000 + " MB");
                                last = total;
                            }
                        }
                    }
                }
                if (Hash(temp) != row[1]) throw new IOException("SHA-256 mismatch");
                File.Move(temp,file);
                return file;
            } catch (Exception ex) {
                if (File.Exists(temp)) File.Delete(temp);
                Check();
                if (attempt >= 2) throw new IOException(label + " from " + uri.Host + " — " + ex.Message, ex);
                Report(progress,"Reconnecting to " + uri.Host);
                Thread.Sleep(1000*(attempt+1));
            }
        }
    }

    void Extract(ZipArchive archive, string prefix, string destination) {
        string basePath = Path.GetFullPath(destination) + Path.DirectorySeparatorChar;
        foreach (var item in archive.Entries) {
            Check();
            if (!item.FullName.StartsWith(prefix,StringComparison.Ordinal) || item.Name.Length==0) continue;
            string path = Path.GetFullPath(Path.Combine(basePath, item.FullName.Substring(prefix.Length)));
            if (!path.StartsWith(basePath,StringComparison.OrdinalIgnoreCase)) throw new IOException("Invalid archive path");
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            item.ExtractToFile(path);
        }
    }

    static string Q(string s) { return "\"" + s + "\""; }
    void Run(string home, string args) {
        var info = new ProcessStartInfo(Path.Combine(home,"runtime","python.exe"),"-I -B " + args);
        info.WorkingDirectory = home;
        info.CreateNoWindow = true;
        info.UseShellExecute = false;
        info.RedirectStandardError = true;
        info.RedirectStandardOutput = true;
        info.EnvironmentVariables["HF_HUB_OFFLINE"] = "1";
        info.EnvironmentVariables["PIP_CONFIG_FILE"] = "nul";
        using (var proc = Process.Start(info)) {
            var err = proc.StandardError.ReadToEndAsync();
            var output = proc.StandardOutput.ReadToEndAsync();
            while (!proc.WaitForExit(250)) {
                if (Cancel) {
                    if (!proc.HasExited) proc.Kill();
                    proc.WaitForExit();
                    Check();
                }
            }
            if (proc.ExitCode != 0) {
                var details = (output.Result + "\n" + err.Result).Trim();
                if (details.Length > 350) details = details.Substring(details.Length-350);
                throw new IOException("Component check failed (" + proc.ExitCode + ") " + details);
            }
        }
    }

    void Verify(string home) {
        Report(95,"Checking video, audio and editor components");
        Run(home,@"app\installed.py --verify-runtime " + mode);
    }

    void Activate(string home) {
        // Windows can retain a file handle briefly after the final process exits.
        // Retry the rename only. Never replace a directory that already exists.
        Report(98,"Finishing installation");
        for (int attempt = 0; ; attempt++) {
            Check();
            try {
                Directory.Move(home,target);
                return;
            } catch (Exception ex) {
                int code = ex.HResult & 0xffff;
                if (!(ex is IOException || ex is UnauthorizedAccessException) ||
                    (code != 5 && code != 32 && code != 33) ||
                    attempt >= 20 || Directory.Exists(target) || !Directory.Exists(home)) throw;
                if (attempt == 2) Report(98, "Waiting for Windows to release the installation folder");
                Thread.Sleep(Math.Min(1000, 150*(attempt+1)));
            }
        }
    }

    public void Install() {
        ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
        Directory.CreateDirectory(root);
        using (new FileStream(Path.Combine(root, "install.lock"), FileMode.OpenOrCreate,
                             FileAccess.ReadWrite, FileShare.None)) {
            Check();
            if (Directory.Exists(target)) {
                Verify(target);
                return;
            }
            if (new DriveInfo(Path.GetPathRoot(root)).AvailableFreeSpace < 2700000000L)
                throw new IOException("Free at least 2.7 GB on the Windows drive and retry");
            Directory.CreateDirectory(cache);
            string home = Path.Combine(root, "new-" + Guid.NewGuid().ToString("N").Substring(0,10));
            string app = Path.Combine(home,"app");
            string runtime = Path.Combine(home,"runtime");
            try {
                Report(1, "Preparing CaptionKadr");
                using (var file = Assembly.GetExecutingAssembly().GetManifestResourceStream("editor.zip"))
                using (var zip = new ZipArchive(file,ZipArchiveMode.Read)) Extract(zip, "", app);
                var rows = File.ReadAllLines(Path.Combine(app,"setup.lock")).Select(l => l.Split('|'))
                    .Where(r => r[0]=="python" || r[0]=="qt" || r[0]=="ffmpeg" ||
                             (mode!="editor" && (r[0]=="speech" || r[0]==mode))).ToArray();
                var wheels = new List<string>();
                for (int i=0;i<rows.Length;i++) {
                    Check();
                    var row = rows[i];
                    string path = Download(row,i,rows.Length);
                    string name = Path.GetFileName(new Uri(row[2]).LocalPath);
                    if (row[0]=="python") {
                        using (var zip = ZipFile.OpenRead(path)) Extract(zip, "tools/",runtime);
                    } else if (row[0]=="ffmpeg") {
                        using (var zip = ZipFile.OpenRead(path)) Extract(zip, "ffmpeg-9.1-essentials_build/",Path.Combine(home,"media"));
                    } else if (name.EndsWith(".whl")) {
                        Directory.CreateDirectory(Path.Combine(home,"wheels"));
                        File.Copy(path,Path.Combine(home,"wheels",name));
                        wheels.Add("wheels\\"+name);
                    } else {
                        string model = Path.Combine(app,"motiontype","models",mode);
                        Directory.CreateDirectory(model);
                        File.Copy(path,Path.Combine(model,name));
                    }
                }
                Report(76, "Installing the editor and local tools");
                string prefix = Q(@"\\?\" + runtime);
                Run(home, "-m pip --isolated install --no-cache-dir --disable-pip-version-check --no-index --no-deps --only-binary=:all: --no-compile --no-warn-script-location --prefix " + prefix + " " + String.Join(" ", wheels));
                Directory.Delete(Path.Combine(home,"wheels"),true);
                Report(91, "Verifying dependencies");
                Run(home, "-m pip --isolated --disable-pip-version-check check");
                Verify(home);
                Check();
                Activate(home);
                foreach (var row in rows) {
                    string name = Path.GetFileName(new Uri(row[2]).LocalPath);
                    try { File.Delete(Path.Combine(cache,row[1].Substring(0,12)+"-"+name)); }
                    catch (IOException) {}
                }
            } finally {
                if (Directory.Exists(home)) {
                    try { Directory.Delete(home,true); }
                    catch (IOException) {}
                    catch (UnauthorizedAccessException) {}
                }
            }
        }
    }

    public void Shortcut(string folder) {
        Directory.CreateDirectory(folder);
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic link;
        for (int i = 0; ; i++) {
            string suffix = i == 0 ? "" : (i == 1 ? " (Windows)" : " (Windows " + i + ")");
            string path = Path.Combine(folder,"CaptionKadr" + suffix + ".lnk");
            link = shell.CreateShortcut(path);
            if (!File.Exists(path) || ((string)link.TargetPath).StartsWith(root+"\\",StringComparison.OrdinalIgnoreCase)) break;
        }
        link.TargetPath = Path.Combine(target,@"runtime\pythonw.exe");
        link.Arguments = "-I -B " + Q(Path.Combine(target,@"app\installed.py"));
        link.WorkingDirectory = target;
        link.IconLocation = Path.Combine(target,@"app\docs\app.ico") + ",0";
        link.Description = "CaptionKadr 11.15";
        link.Save();
    }

    public void Open() {
        Process.Start(new ProcessStartInfo(Path.Combine(target,@"runtime\pythonw.exe"),
            "-I -B " + Q(Path.Combine(target,@"app\installed.py"))) { WorkingDirectory = target });
    }
}

class Setup : Form {
    readonly Color mint = Color.FromArgb(94,234,204);
    ComboBox mode;
    Button action;
    Button cancel;
    CheckBox desktop;
    Label status;
    Label detail;
    ProgressBar progress;
    Installer worker;
    bool busy, complete;
    static string[] modes = {"base","tiny","editor"};
    static string Desk = Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory);

    T Add<T>(T c, string text, int x, int y, int width, int height) where T : Control {
        c.Text = text;
        c.SetBounds(x,y,width,height);
        Controls.Add(c);
        return c;
    }
    public Setup() {
        Text = "CaptionKadr Setup";
        Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        Font = new Font("Segoe UI",10);
        ForeColor = Color.White;
        BackColor = Color.FromArgb(16,23,36);
        ClientSize = new Size(566,455);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        StartPosition = FormStartPosition.CenterScreen;
        MaximizeBox = false;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96,96);
        Add(new PictureBox { Image = new Icon(Icon,48,48).ToBitmap(), SizeMode=PictureBoxSizeMode.Zoom }, "",32,27,46,46);
        Add(new Label { Font=new Font("Segoe UI",20,FontStyle.Bold) }, "CaptionKadr",92,28,260,45);
        Add(new Label { ForeColor=mint,TextAlign=ContentAlignment.MiddleRight }, "11.15   /   WINDOWS",346,31,186,38);
        Add(new Label(), "Install for this account",32,93,496,24);
        Add(new Label { ForeColor=Color.LightSteelBlue }, "Includes a private Python runtime, Qt, FFmpeg and FFprobe",32,118,505,24);
        mode = Add(new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList,
            FlatStyle=FlatStyle.Flat, BackColor=Color.FromArgb(37,49,69), ForeColor=Color.White },"",32,160,501,36);
        mode.AccessibleName = "Speech recognition";
        mode.Items.AddRange(new object[]{"Balanced    /    Whisper Base    (recommended)",
            "Lightweight    /    Whisper Tiny","Editor only    /    Skip speech recognition"});
        detail = Add(new Label { ForeColor=Color.LightSteelBlue },"",32,197,503,47);
        mode.SelectedIndexChanged += delegate {
            detail.Text = new [] {"Transcribe speech on this PC, even offline after setup",
                "Faster on smaller PCs, with less accurate transcription",
                "Edit, style and export captions without a speech model"}[mode.SelectedIndex] +
                "\n" + new [] {"616", "546", "375"}[mode.SelectedIndex] +
                " MB download   ·   Allow 2.7 GB free space";
        };
        mode.SelectedIndex=0;
        desktop = Add(new CheckBox { Checked=!File.Exists(Path.Combine(Desk,"CaptionKadr.lnk")) },
            "Add a desktop shortcut",32,248,496,28);
        progress = Add(new ProgressBar(),"",32,297,501,8);
        status = Add(new Label { ForeColor=mint },"Ready to install   ·   Open later from the Start menu",32,319,501,54);
        cancel = Add(new Button {FlatStyle=FlatStyle.Flat}, "Cancel",191,384,104,43);
        cancel.FlatAppearance.BorderColor = Color.SlateGray;
        action = Add(new Button { FlatStyle=FlatStyle.Flat,BackColor=mint, ForeColor=BackColor,
            Font=new Font("Segoe UI",10,FontStyle.Bold) }, "Install CaptionKadr",309,384,224,43);
        action.FlatAppearance.BorderSize=0;
        action.Click += Start;
        cancel.Click += delegate { Close(); };
        FormClosing += delegate(object s,FormClosingEventArgs e) {
            if (busy) {
                e.Cancel = true;
                worker.Cancel = true;
                status.Text = "Cancelling setup…";
                cancel.Enabled=false;
            }
        };
        AcceptButton=action;
        CancelButton=cancel;
    }

    async void Start(object sender, EventArgs e) {
        if (busy) return;
        if (complete) {
            try { worker.Open(); Close(); }
            catch (Exception ex) { MessageBox.Show(this,ex.Message,Text); }
            return;
        }
        busy=true;
        mode.Enabled=desktop.Enabled=action.Enabled=false;
        action.Text="Installing…";
        worker = new Installer(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    @"Programs\CaptionKadr"), modes[mode.SelectedIndex], delegate(int p,string label) {
            BeginInvoke(new Action(delegate { if (!worker.Cancel) { progress.Value=p; status.Text=label; } }));
        });
        try {
            await Task.Run(new Action(worker.Install));
            if (worker.Cancel) throw new OperationCanceledException();
            worker.Shortcut(Environment.GetFolderPath(Environment.SpecialFolder.Programs));
            if (desktop.Checked) worker.Shortcut(Desk);
            complete=true;
            progress.Value=100;
            status.Text="Ready   ·   Choose Examples to try a practice project";
            action.Text="Open CaptionKadr";
            cancel.Text="Finish";
        } catch (OperationCanceledException) {
            busy=false;
            Close();
            return;
        } catch (Exception ex) {
            status.Text = "Setup paused   ·   Retry to reuse verified downloads";
            action.Text = "Retry";
            MessageBox.Show(this, ex.Message, Text, MessageBoxButtons.OK, MessageBoxIcon.Warning);
        } finally {
            busy=false;
            cancel.Enabled=action.Enabled=true;
            desktop.Enabled=mode.Enabled=!complete;
        }
    }

    [STAThread]
    static int Main(string[] args) {
        if (args.Length==2 && args[0]=="--verify-install" && modes.Contains(args[1])) {
            // Isolated integration tests only. No Start menu, desktop or user configuration.
            string folder = Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"Sandbox");
            Directory.CreateDirectory(folder);
            using (var log = new StreamWriter(Path.Combine(folder,"verify-"+args[1]+".log"))) {
                log.AutoFlush=true;
                try {
                    var w=new Installer(folder,args[1],(p,s)=>log.WriteLine(p+" "+s));
                    w.Install();
                    w.Shortcut(folder);
                    log.WriteLine("PASS");
                    return 0;
                } catch(Exception ex) { log.WriteLine(ex); return 1; }
            }
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Setup());
        return 0;
    }
}
