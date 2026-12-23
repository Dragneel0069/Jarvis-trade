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
    readonly Control ui = new Control();
    SpeechRecognitionEngine engine;
    bool paused;
    DateTime last = DateTime.MinValue;
    static SpeechRecognitionEngine Build() {
        var culture = new CultureInfo("en-US");
        var e = new SpeechRecognitionEngine(culture);
        try {
            var g = new GrammarBuilder { Culture = culture };
            g.Append(new Choices("Jarvis", "service", "Travis", "harvest", "jars", "Java", "charters", "purpose", "office", "just", "Jacques", "Jared", "Jarrett"));
            e.LoadGrammar(new Grammar(g));
            e.EndSilenceTimeout = TimeSpan.FromMilliseconds(380);
            return e;
        } catch { e.Dispose(); throw; }
    }
    static bool Match(RecognitionResult r) {
        return r != null && r.Text.Equals("Jarvis",StringComparison.OrdinalIgnoreCase) && r.Confidence >= 0.75f;
    }
    void State(string msg) {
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
    void StopMic() {
        var old=engine; engine=null;
        if (old==null) return;
        try { old.RecognizeAsyncCancel(); } catch(Exception) {}
        old.Dispose();
    }
    void Listen() {
        if(paused || engine!=null) return;
        try {
            var e=engine=Build();
            e.SpeechRecognized += (s,a) => {
                if(Match(a.Result)) ui.BeginInvoke((Action)(()=> { if(engine==e && !paused) Launch(); }));
            };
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
        var menu = new ContextMenuStrip();
        menu.Items.Add("Open Trading Jarvis",null,(s,a)=>Launch());
        menu.Items.Add(pause);
        pause.Click += (s,a)=> {
            paused=!paused;
            pause.Text=paused?"Resume listening":"Pause listening";
            if(paused) { StopMic(); State("Paused"); } else Listen();
        };
        menu.Items.Add("Exit listener",null,(s,a)=>ExitThread());
        tray.Icon=SystemIcons.Application;
        tray.ContextMenuStrip=menu;
        tray.DoubleClick+=(s,a)=>Launch();
        tray.Visible=true;
        timer.Tick+=(s,a)=>Listen();
        timer.Start();
        Listen();
    }
    protected override void ExitThreadCore() {
        timer.Stop(); StopMic(); State("Stopped"); tray.Visible=false; tray.Dispose(); ui.Dispose();
        base.ExitThreadCore();
    }
    [STAThread] static int Main(string[] args) {
        if(args.Length==1 && args[0]=="--check") {
            using(var e=Build())
            using(var synth=new SpeechSynthesizer()) {
                foreach(string word in new[]{"Jarvis","Travis","service","Good morning"}) {
                    using(var wav=new MemoryStream()) {
                        synth.SetOutputToWaveStream(wav);
                        synth.Speak(word);
                        synth.SetOutputToNull();
                        wav.Position=0;
                        e.SetInputToWaveStream(wav);
                        var r=e.Recognize();
                        Console.WriteLine(word+" => "+(r==null?"rejected":r.Text+" "+r.Confidence)+" launch="+Match(r));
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
