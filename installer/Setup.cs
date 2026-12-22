using System;
using System.Drawing;
using System.Diagnostics;
using System.Windows.Forms;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Threading.Tasks;

[assembly: AssemblyTitle("Jarvis Student Assistant Setup")]
[assembly: AssemblyVersion("1.2.0.0")]

sealed class Setup : Form {
    readonly TextBox nickname = new TextBox();
    readonly CheckBox ai = new CheckBox(), startup = new CheckBox();
    readonly Button browse = new Button(), action = new Button();
    readonly Label path = new Label(), status = new Label(), title = new Label();
    readonly ProgressBar progress = new ProgressBar();
    readonly Color muted = Color.FromArgb(185,189,197);
    string folder = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "JarvisApp");
    bool busy, installed;

    [STAThread]
    static void Main() {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        using (var mutex = new System.Threading.Mutex(true, "Local\\JarvisStudentSetup", out created)) {
            if (!created) { MessageBox.Show("Jarvis setup is already open."); return; }
            Application.Run(new Setup());
        }
    }
    static bool created;

    T Place<T>(T item, string caption, int x, int y, int w, int h) where T : Control {
        item.Text = caption;
        item.SetBounds(x,y,w,h);
        Controls.Add(item);
        return item;
    }

    public Setup() {
        Text = "Jarvis Student Assistant";
        Icon = Icon.ExtractAssociatedIcon(Assembly.GetExecutingAssembly().Location);
        Font = new Font("Segoe UI", 10);
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96,96);
        ClientSize = new Size(534,540);
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        BackColor = Color.FromArgb(18,19,22);
        ForeColor = Color.White;
        Place(new Label(),"J A R V I S    /    S T U D E N T   A S S I S T A N T",30,24,470,22).ForeColor = muted;
        Place(title,"What should I call you?",28,57,480,48).Font = new Font("Segoe UI",21,FontStyle.Bold);
        Place(nickname,"",32,113,470,36).Font = new Font("Segoe UI",15);
        nickname.MaxLength = 12;
        Place(new Label(),"First name or nickname, up to 12 characters",31,154,470,24).ForeColor = muted;
        Place(ai,"  Include AI study answers with Ollama (larger download)",32,193,476,28).Checked = true;
        Place(startup,"  Start Jarvis when I sign in to Windows",32,226,476,28);
        Place(path,folder,31,280,360,26).AutoEllipsis = true;
        Place(browse,"Change...",398,274,104,34).FlatStyle = FlatStyle.Flat;
        browse.Click += delegate {
            using (var picker = new FolderBrowserDialog()) {
                picker.Description = "Choose a location. Setup will create a JarvisApp folder inside it.";
                if (picker.ShowDialog(this) == DialogResult.OK)
                    path.Text = folder = Path.Combine(picker.SelectedPath,"JarvisApp");
            }
        };
        Place(new Label(),"Setup downloads packages and models and installs missing tools via Windows Package Manager (Git, Python and optional Ollama). Jarvis listens for “Hey Jarvis” and can run desktop commands.",31,327,477,81).ForeColor = muted;
        Place(progress,"",32,409,470,6).Visible = false;
        Place(status,"Connect to the internet and quit any running copy of Jarvis.",31,422,478,46);
        Place(action,"Install && start",32,477,470,42).FlatStyle = FlatStyle.Flat;
        action.BackColor = Color.White;
        action.ForeColor = Color.Black;
        action.Font = new Font("Segoe UI",11,FontStyle.Bold);
        AcceptButton = action;
        action.Click += Install;
        FormClosing += delegate(object sender, FormClosingEventArgs e) {
            if (busy && e.CloseReason == CloseReason.UserClosing) {
                e.Cancel = true;
                MessageBox.Show(this,"Please let setup finish before closing this window.");
            }
        };
    }

    static void Extract(string root) {
        string marker = Path.Combine(root,".jarvis-setup-v1");
        Directory.CreateDirectory(root);
        if (Directory.GetFileSystemEntries(root).Length != 0 && !File.Exists(marker))
            throw new IOException("This folder already contains files. Choose a different location.");
        File.WriteAllText(marker,"Jarvis Student Assistant");
        using (var zip = new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))) {
            foreach (var entry in zip.Entries) {
                string dest = Path.GetFullPath(Path.Combine(root,entry.FullName));
                if (!dest.StartsWith(root + Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))
                    throw new IOException("Invalid setup archive.");
                if (entry.Name.Length == 0) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                entry.ExtractToFile(dest,true);
            }
        }
    }

    static ProcessStartInfo Script(string root, string script) {
        var info = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe"),
            "-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File " + script);
        info.WorkingDirectory = root;
        info.UseShellExecute = false;
        info.CreateNoWindow = true;
        return info;
    }

    bool RunSetup(string root,string name,bool full,bool signIn) {
        Extract(root);
        var info = Script(root,"Install.ps1 -Wizard");
        info.EnvironmentVariables["JARVIS_SETUP_NAME"] = name;
        info.EnvironmentVariables["JARVIS_SETUP_AI"] = full ? "1" : "0";
        info.EnvironmentVariables["JARVIS_SETUP_STARTUP"] = signIn ? "1" : "0";
        info.RedirectStandardOutput = info.RedirectStandardError = true;
        bool ready = false;
        using (var log = new StreamWriter(Path.Combine(root,"setup.log"),false))
        using (var proc = new Process { StartInfo = info }) {
            log.AutoFlush = true;
            DataReceivedEventHandler report = delegate(object s, DataReceivedEventArgs e) {
                string line = e.Data;
                if (String.IsNullOrWhiteSpace(line) || line.Contains("\x1b")) return;
                lock (log) {
                    log.WriteLine(line);
                    if (line.StartsWith("Ready,")) ready = true;
                    if (line.StartsWith("[") || line.StartsWith("Installing ") || line.StartsWith("Preparing ") || line.StartsWith("Downloading the AI"))
                        BeginInvoke((Action)delegate { if (busy) status.Text = line; });
                }
            };
            proc.OutputDataReceived += report;
            proc.ErrorDataReceived += report;
            proc.Start();
            proc.BeginOutputReadLine();
            proc.BeginErrorReadLine();
            while (!proc.WaitForExit(500)) { }
            // A background launcher can inherit the pipes. Never wait indefinitely for EOF.
            System.Threading.Thread.Sleep(350);
            proc.CancelOutputRead();
            proc.CancelErrorRead();
            if (proc.ExitCode != 0) throw new IOException("Setup stopped. Check your connection and review setup.log in the installation folder. If AI setup failed, try again with AI unchecked.");
        }
        return ready;
    }

    async void Install(object sender, EventArgs args) {
        if (installed) {
            try { Process.Start(Script(folder,"Open-MyWorkspace.ps1")); Close(); }
            catch (Exception error) { MessageBox.Show(this,error.Message); }
            return;
        }
        string name = nickname.Text.Trim();
        if (name.Length == 0) { status.Text = "Please enter a name first."; nickname.Focus(); return; }
        bool full = ai.Checked, signIn = startup.Checked;
        busy = progress.Visible = true;
        action.Enabled = ai.Enabled = startup.Enabled = browse.Enabled = nickname.Enabled = false;
        title.Text = "Setting up Jarvis";
        action.Text = "Please wait...";
        progress.Style = ProgressBarStyle.Marquee;
        status.Text = "Preparing files. Approve any expected Windows prompts.";
        try {
            bool ready = await Task.Run(() => RunSetup(folder,name,full,signIn));
            installed = true;
            title.Text = "Welcome, " + name.Replace("&","&&");
            status.Text = ready ? "Say “Hey Jarvis, open my workspace” or click below." :
                "Installed. Voice is still starting or needs microphone access. You can open your workspace now.";
            action.Text = "Open My Workspace";
        } catch (Exception error) {
            title.Text = "Let's try again";
            status.Text = "Check the installation folder or choose a different location.";
            action.Text = "Retry installation";
            ai.Enabled = startup.Enabled = browse.Enabled = nickname.Enabled = true;
            MessageBox.Show(this,error.Message,"Jarvis setup",MessageBoxButtons.OK,MessageBoxIcon.Warning);
        } finally {
            busy = progress.Visible = false;
            action.Enabled = true;
        }
    }
}
