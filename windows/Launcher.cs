using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly: AssemblyTitle("DouAI")]
[assembly: AssemblyProduct("DouAI")]
[assembly: AssemblyVersion("3.0.0.0")]

internal sealed class Launcher : Form {
    static readonly string Home = Environment.GetEnvironmentVariable("DOUAI_HOME") ??
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "DouAI");
    static readonly string Runtime = Path.Combine(Home, "runtime-3.0.0");
    static readonly Color Gold = Color.FromArgb(255, 208, 126);
    static readonly Color Pine = Color.FromArgb(8, 55, 45);
    static readonly Color Mint = Color.FromArgb(194, 220, 206);
    readonly Label status, detail;
    readonly Button open, change;
    readonly ComboBox mode, address;
    readonly ProgressBar bar;
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    Process child;
    string url, errors = "";
    bool busy, stopping, preparing;
    volatile bool closing;
    int percent;

    [STAThread]
    static void Main() {
        bool first;
        using (var guard = new Mutex(true, @"Local\DouAI-v3-desktop", out first))
        using (var focus = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\DouAI-v3-focus")) {
            if (!first) { focus.Set(); return; }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new Launcher(focus));
        }
    }

    Label Caption(string text, int x, int y, int width, int height, float size, Color color, bool bold) {
        var label = new Label { Text=text, Left=x, Top=y, Width=width, Height=height, ForeColor=color,
            Font=new Font("Microsoft YaHei UI",size,bold?FontStyle.Bold:FontStyle.Regular),
            TextAlign=ContentAlignment.MiddleLeft, AutoEllipsis=true, UseMnemonic=false };
        Controls.Add(label);
        return label;
    }

    Button ActionButton(string text, int x, int y, int w, bool primary) {
        var b = new Button { Text=text, Left=x, Top=y, Width=w, Height=42, Cursor=Cursors.Hand,
            FlatStyle=FlatStyle.Flat, BackColor=primary?Gold:Color.FromArgb(24,80,64),
            ForeColor=primary?Pine:Color.White, UseVisualStyleBackColor=false };
        b.FlatAppearance.BorderSize=0;
        Controls.Add(b);
        return b;
    }

    ComboBox Selector(int x, int width) {
        var box = new ComboBox { Left=x, Top=202, Width=width, DropDownStyle=ComboBoxStyle.DropDownList };
        Controls.Add(box);
        return box;
    }

    Launcher(EventWaitHandle focus) {
        Text="DouAI   ·   斗地主出牌助手";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle=FormBorderStyle.FixedSingle;
        MaximizeBox=false;
        StartPosition=FormStartPosition.CenterScreen;
        AutoScaleMode=AutoScaleMode.None;
        Font=new Font("Microsoft YaHei UI",10);
        BackColor=Pine;
        ClientSize=new Size(528,352);
        Caption("♠  DouAI",26,12,300,56,24,Gold,true);
        Caption("3.0.0   /   Windows x64",312,24,200,30,10,Mint,false);
        status=Caption("正在准备应用…",30,75,470,30,13,Color.White,true);
        detail=Caption("",30,106,470,42,10,Mint,false);
        bar=new ProgressBar {Left=32,Top=154,Width=462,Height=6};
        Controls.Add(bar);
        Caption("访问方式",30,170,180,26,9,Mint,false);
        Caption("手机连接地址",246,170,220,26,9,Mint,false);
        mode=Selector(32,198);
        mode.Items.AddRange(new object[]{"仅本机","局域网 · HTTP","局域网 · HTTPS"});
        mode.SelectedIndex=0;
        address=Selector(246,248);
        foreach (string ip in NetworkAddresses()) address.Items.Add(ip);
        if (address.Items.Count>0) address.SelectedIndex=0;
        address.Enabled=false;
        change=ActionButton("应用设置",32,248,132,false);
        Button data=ActionButton("数据目录",176,248,128,false);
        open=ActionButton("打开牌桌",316,248,178,true);
        Caption("保持此窗口运行。关闭窗口会停止服务，牌局自动保存。",30,300,470,32,9,Mint,false);
        open.Enabled=change.Enabled=false;
        open.Click+=delegate { OpenBoard(); };
        data.Click+=delegate { Directory.CreateDirectory(Home); Shell(Home); };
        mode.SelectedIndexChanged+=delegate { address.Enabled=mode.SelectedIndex!=0 && !busy; };
        change.Click+=async delegate { await StartServer(); };
        Shown+=async delegate { await StartServer(); };
        FormClosing+=delegate(object sender, FormClosingEventArgs e) {
            closing=true;
            if (preparing) { e.Cancel=true; status.Text="正在取消解压…"; return; }
            timer.Stop(); StopServer();
        };
        timer.Interval=200;
        timer.Tick+=delegate {
            bar.Value=percent;
            if (focus.WaitOne(0)) {
                WindowState=FormWindowState.Normal;
                Activate();
                if (url!=null) OpenBoard();
            }
            if (!stopping && child!=null && child.HasExited) {
                child.Dispose(); child=null;
                Fail(String.IsNullOrWhiteSpace(errors)?"本地服务已停止。":errors);
            }
        };
        timer.Start();
    }

    static IEnumerable<string> NetworkAddresses() {
        var list=new List<string>();
        foreach (var nic in NetworkInterface.GetAllNetworkInterfaces()) {
            if(nic.OperationalStatus!=OperationalStatus.Up || nic.NetworkInterfaceType==NetworkInterfaceType.Loopback) continue;
            var props=nic.GetIPProperties();
            foreach(var entry in props.UnicastAddresses) {
                if(entry.Address.AddressFamily!=AddressFamily.InterNetwork) continue;
                string ip=entry.Address.ToString();
                if(ip.StartsWith("169.254.")) continue;
                if(props.GatewayAddresses.Count>0) list.Insert(0,ip); else list.Add(ip);
            }
        }
        return list;
    }

    void Shell(string value) {
        try { Process.Start(new ProcessStartInfo(value) {UseShellExecute=true}); }
        catch { detail.Text="请手动打开  "+value; }
    }
    void OpenBoard() { if(url!=null) Shell(url); }

    void Enable(bool enabled) {
        busy=!enabled;
        mode.Enabled=change.Enabled=enabled;
        address.Enabled=enabled && mode.SelectedIndex!=0;
        open.Enabled=enabled && url!=null;
    }

    void Fail(string message) {
        url=null;
        status.Text="启动失败，请检查后重试";
        detail.Text=message.Length>150 ? message.Substring(message.Length-150) : message;
        Enable(true);
        change.Text="重试";
    }

    void ExtractRuntime() {
        Directory.CreateDirectory(Home);
        if (File.Exists(Path.Combine(Runtime,"complete"))) return;
        string tmp=Path.Combine(Home, "install-"+Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(tmp);
        try {
            using (var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("DouAI.runtime"))
            using (var archive=new ZipArchive(stream,ZipArchiveMode.Read)) {
                long total=0, copied=0;
                foreach(var entry in archive.Entries) total+=entry.Length;
                foreach(var entry in archive.Entries) {
                    if(closing) throw new OperationCanceledException();
                    var dest=Path.GetFullPath(Path.Combine(tmp,entry.FullName));
                    if(!dest.StartsWith(tmp+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("无效的运行文件路径");
                    Directory.CreateDirectory(Path.GetDirectoryName(dest));
                    entry.ExtractToFile(dest);
                    copied+=entry.Length;
                    percent=(int)(copied*85/total);
                }
            }
            File.WriteAllText(Path.Combine(tmp,"complete"),"DouAI 3.0.0");
            Directory.Move(tmp,Runtime);
        } finally {
            if(Directory.Exists(tmp)) Directory.Delete(tmp,true);
        }
    }

    async Task StartServer() {
        if(busy) return;
        int m=mode.SelectedIndex;
        if(m>0 && address.SelectedItem==null) {detail.Text="未检测到可用的局域网地址";return;}
        string ip=(string)address.SelectedItem;
        Enable(false);
        StopServer();
        url=null; errors="";
        string scheme=m==2?"https":"http";
        try {
            status.Text="正在准备运行环境";
            detail.Text="首次启动需解压本地文件，请稍候。";
            preparing=true;
            try { await Task.Run((Action)ExtractRuntime); }
            finally { preparing=false; if (closing) Close(); }
            if(closing)return;
            percent=90;
            status.Text="正在加载模型";
            detail.Text="DouZero ResNet 2.0   ·   CPU";
            var start=new ProcessStartInfo(Path.Combine(Runtime,"python.exe"),
                "-B -X utf8 app\\desktop.py"+(m==2?" --https "+ip:m==1?" --lan":""));
            start.WorkingDirectory=Runtime;
            start.CreateNoWindow=true;
            start.UseShellExecute=false;
            start.RedirectStandardInput=start.RedirectStandardOutput=start.RedirectStandardError=true;
            start.StandardOutputEncoding=start.StandardErrorEncoding=System.Text.Encoding.UTF8;
            start.EnvironmentVariables["PATH"]=Runtime+";"+Environment.SystemDirectory+";"+Environment.GetEnvironmentVariable("SystemRoot");
            foreach(string key in new []{"PYTHONHOME","PYTHONPATH","VIRTUAL_ENV","CONDA_PREFIX","DOUAI_DB","DOUAI_DEVICE"})
                start.EnvironmentVariables.Remove(key);
            start.EnvironmentVariables["DOUAI_HOME"]=Home;
            var proc=new Process { StartInfo=start };
            proc.ErrorDataReceived+=delegate(object o, DataReceivedEventArgs args) {
                if (!String.IsNullOrWhiteSpace(args.Data) && proc==child) errors=args.Data;
            };
            proc.OutputDataReceived+=delegate(object o, DataReceivedEventArgs args) {
                if (args.Data==null || !args.Data.StartsWith("READY ") || closing) return;
                int port;
                if(!Int32.TryParse(args.Data.Substring(6),out port))return;
                BeginInvoke((Action)delegate {
                    if(closing || child!=proc)return;
                    url=scheme+"://localhost:"+port+"/";
                    status.Text="牌桌已就绪   ·   CPU";
                    detail.Text="电脑   "+url+(m>0?"\n手机   "+scheme+"://"+ip+":"+port+"/":"");
                    change.Text="应用设置";
                    percent=100;
                    Enable(true);
                    if(Environment.GetEnvironmentVariable("DOUAI_NO_BROWSER")!="1")OpenBoard();
                });
            };
            proc.Start();
            child=proc;
            proc.BeginErrorReadLine();
            proc.BeginOutputReadLine();
        } catch(Exception e) {if(!closing) Fail(e.Message);}
    }

    void StopServer() {
        stopping=true;
        var proc=child;
        child=null;
        if(proc!=null) {
            try {
                proc.StandardInput.Close();
                if(!proc.WaitForExit(4000))proc.Kill();
            } catch(InvalidOperationException) {}
            proc.Dispose();
        }
        stopping=false;
    }
}
