using System;
using System.Diagnostics;
using System.IO;
using System.Globalization;
using System.Speech.Recognition;
using System.Speech.Synthesis;
using System.Windows.Forms;
using System.Drawing;

class JarvisVoice : ApplicationContext {
    static readonly string home = AppDomain.CurrentDomain.BaseDirectory;
    static readonly string root = Path.GetFullPath(Path.Combine(home, ".."));
    static readonly string batch = Path.Combine(root, "Start.bat");
    static readonly string status = Path.Combine(home, "status.txt");
    readonly NotifyIcon tray = new NotifyIcon();
    readonly Timer timer = new Timer { Interval = 10000 };
    readonly ToolStripMenuItem pause = new ToolStripMenuItem("Pause listening");
    class KeyWindow : Control {
        [System.Runtime.InteropServices.DllImport("user32.dll")]
        public static extern bool RegisterHotKey(IntPtr hwnd, int id, uint modifiers, uint key);
        public Action<int> Wake;
        protected override void WndProc(ref Message m) {
            if(m.Msg==0x0312 && Wake!=null) Wake(m.WParam.ToInt32());
            base.WndProc(ref m);
        }
    }
    readonly KeyWindow ui = new KeyWindow();
    readonly Form badge = new Form { FormBorderStyle=FormBorderStyle.None,ShowInTaskbar=false,TopMost=true,
        StartPosition=FormStartPosition.Manual,Size=new Size(300,52),BackColor=Color.FromArgb(10,27,40) };
    readonly Label note = new Label {Dock=DockStyle.Fill, ForeColor=Color.Aquamarine, TextAlign=ContentAlignment.MiddleCenter,
        Font=new Font("Segoe UI",11,FontStyle.Bold)};
    void ShowBadge(string msg) {
        note.Text="JARVIS   /   "+msg;
        var b=Screen.PrimaryScreen.WorkingArea;
        badge.Location=new Point(b.Right-320,b.Bottom-75);
        if(!badge.Visible) ShowWindow(badge.Handle,4);
    }
    [System.Runtime.InteropServices.DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr hwnd,int how);

    void Log(string msg) {
        try {
            string log=Path.Combine(home,"listener.log");
            if(File.Exists(log) && new FileInfo(log).Length>65536) File.WriteAllText(log,"");
            File.AppendAllText(log,DateTime.Now.ToString("s")+" "+msg+Environment.NewLine);
        } catch(IOException) {}
    }
    SpeechRecognitionEngine engine;
    bool paused, mediaActive, waiting;
    DateTime last = DateTime.MinValue;
    static SpeechRecognitionEngine Build() {
        var culture = new CultureInfo("en-US");
        var e = new SpeechRecognitionEngine(culture);
        try {
            var g = new GrammarBuilder { Culture = culture };
            g.Append(new Choices("Stop music","Stop the music","Pause music","Hey Jarvis stop music",
                "music","play music","start music","stop","Hey Jarvis","talk music","top music","stock music"));
            e.LoadGrammar(new Grammar(g));
            e.EndSilenceTimeout = TimeSpan.FromMilliseconds(380);
            return e;
        } catch { e.Dispose(); throw; }
    }
    static bool StopOnly(RecognitionResult r) {
        if(r==null || r.Confidence<0.75f)return false;
        string t=r.Text.ToLowerInvariant();
        return t=="hey jarvis stop music" || t=="stop music" || t=="stop the music" || t=="pause music";
    }
    void State(string msg) {
        Log(msg);
        if(!busy) ShowWindow(badge.Handle,0);
        tray.Text = "Jarvis Voice - " + msg;
        try { File.WriteAllText(status,DateTime.Now.ToString("s")+" "+msg+Environment.NewLine+
            "Last launch: "+(last==DateTime.MinValue?"none":last.ToString("s"))); } catch(IOException) {}
    }
    void Launch() {
        if ((DateTime.UtcNow - last.ToUniversalTime()).TotalSeconds < 10) return;
        try {
            if (!File.Exists(batch)) { State("Start.bat missing"); return; }
            var p = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"cmd.exe"),"/d /c Start.bat");
            p.WorkingDirectory = root;
            p.UseShellExecute = false;
            p.CreateNoWindow = true;
            p.WindowStyle = ProcessWindowStyle.Hidden;
            using (Process proc = Process.Start(p)) { last = DateTime.Now; }
            State(paused ? "Paused" : "Listening");
        } catch(Exception) { State("Launch failed"); }
    }
    Process detector;
    void Detector(string command) {
        try {
            if(detector==null || detector.HasExited){
                if(command!="resume")return;
                var info=new ProcessStartInfo(Path.Combine(home,@".voice\Scripts\python.exe"),"-u wake.py");
                info.WorkingDirectory=home;
                info.UseShellExecute=false;
                info.CreateNoWindow=true;
                info.RedirectStandardInput=true;
                info.RedirectStandardOutput=true;
                var child=new Process { StartInfo=info };
                detector=child;
                child.OutputDataReceived+=(s,a)=>{
                    if(detector!=child || a.Data==null)return;
                    Log("Verified listener "+a.Data);
                    if(a.Data=="wake" || a.Data=="stop" || a.Data=="launch")
                        ui.BeginInvoke((Action)(()=>{
                            if(!busy && !paused && detector==child)
                                Ask(a.Data=="wake"?"Hey Jarvis":a.Data=="stop"?"stop music":"trading jarvis open");
                        }));
                };
                child.Start();
                child.BeginOutputReadLine();
                return;
            }
            detector.StandardInput.WriteLine(command);
            detector.StandardInput.Flush();
        } catch(Exception) { Log("Wake detector unavailable"); }
    }
    Process worker;
    bool busy;
    DateTime began;
    void CancelWorker() {
        var old=worker; worker=null; busy=false;
        if(old!=null) {
            try { if(!old.HasExited) old.Kill(); } catch(Exception) {}
            old.Dispose();
        }
    }
    void Ask(string text) {
        if(paused || busy) return;
        Detector("pause");
        busy=true;
        ShowBadge("Waking up");
        StopMic();
        began=DateTime.UtcNow;
        State("Processing request");
        try {
            if(worker==null || worker.HasExited) {
                var info=new ProcessStartInfo(Path.Combine(home,@".voice\Scripts\python.exe"),"-u assistant.py");
                info.WorkingDirectory=home;
                info.UseShellExecute=false;
                info.CreateNoWindow=true;
                info.RedirectStandardInput=true;
                info.RedirectStandardOutput=true;
                var proc=new Process { StartInfo=info };
                worker=proc;
                proc.OutputDataReceived+=(sender,a)=>{
                    if(worker!=proc)return;
                    if(a.Data=="media:on" || a.Data=="media:off") {
                        ui.BeginInvoke((Action)(()=>{if(worker==proc)mediaActive=a.Data=="media:on";}));
                        return;
                    }
                    if(a.Data=="Listening" || a.Data=="Thinking" || a.Data=="Speaking") {
                        ui.BeginInvoke((Action)(()=>{if(worker==proc && busy){ ShowBadge(a.Data); State(a.Data); }}));
                        return;
                    }
                    if(a.Data!=null && a.Data!="done" && a.Data!="error") return;
                    Log(a.Data ?? "Worker stopped");
                    ui.BeginInvoke((Action)(()=>{
                        if(worker!=proc)return;
                        busy=false;
                        Listen();
                    }));
                };
                proc.Start();
                proc.BeginOutputReadLine();
            }
            text=text.ToLowerInvariant();
            if(text.StartsWith("hey jarvis ")) text=text.Substring(11);
            string command=(text=="jarvis" || text=="hey jarvis")?"listen":text;
            if(command=="trading jarvis open" || command=="open trading dashboard")command="launch";
            if(command=="launch") last=DateTime.Now;
            worker.StandardInput.WriteLine(command);
            worker.StandardInput.Flush();
        } catch(Exception) { CancelWorker();Listen(); }
    }
    void StopMic() {
        waiting=false;
        var old=engine; engine=null;
        if (old==null) return;
        try { old.RecognizeAsyncCancel(); } catch(Exception) {}
        old.Dispose();
    }
    void Listen() {
        if(paused || busy)return;
        if(detector==null || detector.HasExited || !waiting) Detector("resume");
        if(!waiting) State("Listening");
        waiting=true;
        if(!mediaActive || engine!=null)return;
        try {
            var e=engine=Build();
            e.SpeechRecognized += (s,a) => {
                if(StopOnly(a.Result)) ui.BeginInvoke((Action)(()=> {
                    if(engine!=e || paused || busy || !mediaActive || a.Result.Audio==null)return;
                    try {
                        using(var audio=new MemoryStream()){
                            a.Result.Audio.WriteToWaveStream(audio);
                            Detector("stopcheck "+Convert.ToBase64String(audio.ToArray()));
                        }
                    } catch(Exception){Log("Stop verification unavailable");}
                }));
            };
            e.SpeechRecognitionRejected += (s,a)=>Log("Speech rejected");
            e.RecognizeCompleted += (s,a) => {
                if(engine==e) ui.BeginInvoke((Action)(()=> {
                    if(engine==e) { StopMic(); State("Reconnecting microphone"); }
                }));
            };
            e.SetInputToDefaultAudioDevice();
            e.RecognizeAsync(RecognizeMode.Multiple);
            State("Listening");
        } catch(Exception ex) {
            StopMic(); State("Retrying mic " + ex.HResult.ToString("X"));
        }
    }
    JarvisVoice() {
        var handle = ui.Handle;
        badge.Controls.Add(note);
        ui.Wake=id=>{if(id==2)pause.PerformClick(); else if(id==1)Ask("Jarvis");};
        Log(KeyWindow.RegisterHotKey(handle,2,0x4003,0x4D)?"Ctrl Alt M ready":"Meeting hotkey unavailable");
        Log(KeyWindow.RegisterHotKey(handle,1,0x4003,0x4A)?"Ctrl Alt J ready":"Hotkey unavailable");
        var menu = new ContextMenuStrip();
        menu.Items.Add("Open Trading Jarvis",null,(s,a)=>Launch());
        menu.Items.Add("Set up voice ID",null,(s,a)=>{
            var setup=new ProcessStartInfo(Path.Combine(home,@".voice\Scripts\pythonw.exe"),"enroll.py");
            setup.WorkingDirectory=home;
            setup.UseShellExecute=false;
            Process.Start(setup);
        });
        menu.Items.Add("Ask Jarvis",null,(s,a)=>Ask("Jarvis"));
        menu.Items.Add("Stop music",null,(s,a)=>Ask("stop music"));
        menu.Items.Add(pause);
        pause.Click += (s,a)=> {
            paused=!paused;
            pause.Text=paused?"Resume listening":"Pause listening";
            if(paused) { Detector("pause"); CancelWorker(); mediaActive=false; StopMic(); State("Paused"); } else Listen();
        };
        menu.Items.Add("Exit listener",null,(s,a)=>ExitThread());
        tray.Icon=SystemIcons.Application;
        tray.ContextMenuStrip=menu;
        tray.DoubleClick+=(s,a)=>Launch();
        tray.Visible=true;
        timer.Tick+=(s,a)=>{ if(busy && (DateTime.UtcNow-began).TotalSeconds>180) CancelWorker(); Listen(); };
        timer.Start();
        Listen();
    }
    protected override void ExitThreadCore() {
        timer.Stop();
        if(detector!=null && !detector.HasExited) detector.StandardInput.Close();
        CancelWorker(); StopMic(); State("Stopped"); tray.Visible=false; tray.Dispose(); badge.Dispose(); ui.Dispose();
        base.ExitThreadCore();
    }
    [STAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--check") {
            using(var e=Build())
            using(var synth=new SpeechSynthesizer()) {
                foreach(string word in new[]{"Jarvis","Hey Jarvis","Trading Jarvis open","Hey Jarvis stop music","stop music","Travis","service","Good morning","Let us start the meeting"}) {
                    using(var wav=new MemoryStream()) {
                        synth.SetOutputToWaveStream(wav);
                        synth.Speak(word);
                        synth.SetOutputToNull();
                        wav.Position=0;
                        e.SetInputToWaveStream(wav);
                        var r=e.Recognize();
                        Console.WriteLine(word+" => "+(r==null?"rejected":r.Text+" "+r.Confidence)+" mediaStop="+StopOnly(r));
                        e.SetInputToNull();
                    }
                }
            }
            return 0;
        }
        bool first;
        using(var mutex=new System.Threading.Mutex(true,@"Local\TradingJarvisVoiceListener",out first)) {
            if(!first) return 0;
            Application.EnableVisualStyles();
            Application.Run(new JarvisVoice());
        }
        return 0;
    }
}
