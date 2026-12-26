// R15 portable bootstrap. No network dependency, command shell or elevation.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

[assembly:AssemblyTitle("Ω 制造工程工作台")]
[assembly:AssemblyProduct("Omega Manufacturing R15")]
[assembly:AssemblyVersion("0.2.15.0")]

internal static class Launcher {
    static readonly bool Headless = Environment.GetEnvironmentVariable("OMEGA_HEADLESS") == "1";
    static string Root;
    static string Stage = "启动";
    static string Hex(byte[] bytes) { return BitConverter.ToString(bytes).Replace("-","").ToLowerInvariant(); }
    static string Digest(Stream s) { using (var h=SHA256.Create()) return Hex(h.ComputeHash(s)); }
    static void Failure(string msg) {
        if (!Headless) MessageBox.Show(msg, "Ω 制造工程工作台 R15", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }
    static void Require(bool ok) { if (!ok) throw new InvalidDataException(); }
    static bool Plain(string path) { return (File.GetAttributes(path) & FileAttributes.ReparsePoint)==0; }
    static void Ensure(string path) { Directory.CreateDirectory(path); Require(Plain(path)); }

    static bool Verify(string baseDir, Dictionary<string,string> expected) {
        if (!Directory.Exists(baseDir)) return false;
        var todo=new Stack<string>();
        todo.Push(baseDir);
        int n=0;
        while(todo.Count>0) {
            string dir=todo.Pop();
            if (!Plain(dir)) return false;
            foreach(var p in Directory.GetFileSystemEntries(dir)) {
                if(!Plain(p)) return false;
                if(Directory.Exists(p)) { todo.Push(p); continue; }
                string name=p.Substring(baseDir.Length+1).Replace('\\','/');
                string sha;
                if (!expected.TryGetValue(name, out sha)) return false;
                using(var f=File.OpenRead(p)) if (Digest(f)!=sha) return false;
                n++;
            }
        }
        return n==expected.Count;
    }

    static string Install() {
        Stage="完整性检查";
        string dir=Path.Combine(Root,"app-"+Build.SHA.Substring(0,16));
        using(var payload=Assembly.GetExecutingAssembly().GetManifestResourceStream("omega.r15"))
        using(var z=new MemoryStream()) {
            Require(Digest(payload)==Build.SHA);
            payload.Position=0;
            payload.CopyTo(z);
            z.Position=0;
            using(var zip=new ZipArchive(z,ZipArchiveMode.Read)) {
                var expected=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
                using(var reader=new StreamReader(zip.GetEntry("files.sha256").Open(),Encoding.UTF8)) {
                    string line;
                    while((line=reader.ReadLine())!=null)
                        expected.Add(line.Substring(66),line.Substring(0,64));
                }
                Require(expected.Count+1==zip.Entries.Count);
                if(Verify(dir,expected)) return dir;
                Stage="展开程序";
                string tmp=Path.Combine(Root,"stage-"+Guid.NewGuid().ToString("N"));
                Ensure(tmp);
                foreach(var item in zip.Entries) {
                    if(item.FullName=="files.sha256") continue;
                    string name=item.FullName;
                    Require(expected.ContainsKey(name) && name.IndexOfAny(new char[]{':','\\'})<0);
                    string path=Path.GetFullPath(Path.Combine(tmp,name));
                    Require(path.StartsWith(tmp+"\\",StringComparison.OrdinalIgnoreCase));
                    Directory.CreateDirectory(Path.GetDirectoryName(path));
                    using(var src=item.Open())
                    using(var dst=new FileStream(path,FileMode.CreateNew,FileAccess.Write)) src.CopyTo(dst);
                }
                Require(Verify(tmp,expected));
                if(Directory.Exists(dir)) {
                    Require(Plain(dir));
                    Directory.Move(dir,Path.Combine(Root,"damaged-"+Guid.NewGuid().ToString("N")));
                }
                Directory.Move(tmp,dir);
                return dir;
            }
        }
    }

    // Authenticate a duplicate launch against a live, user-private session.
    // Never send a token to a port to find out which program owns it.
    static string Ready() {
        string path=Path.Combine(Root,"session.json");
        if(!File.Exists(path)) return null;
        try {
            if(!Plain(path) || new FileInfo(path).Length>1024) return null;
            var info=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
            int port=(int)info["port"];
            string token=(string)info["ticket"];
            if (port<1024 || port>65535 || token.Length!=64 || token.Trim("0123456789abcdef".ToCharArray())!="")
                return null;
            using(var process=Process.GetProcessById((int)info["pid"])) {
                if(!process.MainModule.FileName.StartsWith(Root+"\\app-",StringComparison.OrdinalIgnoreCase)) return null;
            }
            string origin="http://127.0.0.1:"+port;
            var request=(HttpWebRequest)WebRequest.Create(origin+"/desktop-health");
            request.Proxy=null; request.Timeout=1200; request.ReadWriteTimeout=1200;
            request.KeepAlive=false; request.AllowAutoRedirect=false;
            using(var response=request.GetResponse()) {
                if(response.ContentLength!=64) return null;
                using(var input=new StreamReader(response.GetResponseStream()))
                using(var proof=new MemoryStream(Encoding.ASCII.GetBytes(token))) {
                    if (input.ReadToEnd()==Digest(proof)) return origin+"/__omega/"+token;
                }
            }
        } catch(Exception) { }
        return null;
    }

    static void Show(string address) {
        if(Headless) return;
        Stage="打开工作台";
        foreach(var folder in new[]{Environment.SpecialFolder.ProgramFilesX86,Environment.SpecialFolder.ProgramFiles}) {
            string msedge=Path.Combine(Environment.GetFolderPath(folder),@"Microsoft\Edge\Application\msedge.exe");
            if(!File.Exists(msedge)) continue;
            try {
                Process.Start(new ProcessStartInfo(msedge,"--app="+address+" --window-size=1440,960"){UseShellExecute=false});
                return;
            } catch(Exception) { }
        }
        Process.Start(new ProcessStartInfo(address){UseShellExecute=true});
    }
    static Process Start(string appdir) {
        var cfg=new ProcessStartInfo(Path.Combine(appdir,"python.exe"),"-I -B -X utf8 desktop.py"){
            UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=appdir
        };
        var env=cfg.EnvironmentVariables;
        env.Clear();
        foreach(var key in new[]{"SystemRoot","WINDIR","TEMP","TMP","COMSPEC","LOCALAPPDATA","APPDATA","USERPROFILE",
                                  "PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS"}) {
            string val=Environment.GetEnvironmentVariable(key);
            if(!String.IsNullOrEmpty(val)) env[key]=val;
        }
        env["PATH"]=Environment.SystemDirectory+";"+Environment.GetEnvironmentVariable("SystemRoot");
        env["OMEGA_DATA"]=Path.Combine(Root,"data");
        env["MFG_BILLING_HOME"]=Path.Combine(Root,"data","billing");
        env["OPENBLAS_NUM_THREADS"]="1";
        return Process.Start(cfg);
    }
    [STAThread] static int Main() {
        try {
            string local=Environment.GetEnvironmentVariable("LOCALAPPDATA");
            Require(!String.IsNullOrWhiteSpace(local) && Path.IsPathRooted(local));
            string parent=Path.Combine(Path.GetFullPath(local),"ZYD");
            Ensure(parent);
            Root=Path.Combine(parent,"OmegaR15");
            Ensure(Root); Ensure(Path.Combine(Root,"data"));
            string id;
            using(var seed=new MemoryStream(Encoding.UTF8.GetBytes(Root.ToUpperInvariant()))) id=Digest(seed);
            Process child;
            using(var gate=new Mutex(false,@"Local\OmegaR15-"+id)) {
                try { Require(gate.WaitOne(TimeSpan.FromSeconds(120))); }
                catch(AbandonedMutexException) { }
                try {
                    string running=Ready();
                    if(running!=null) { Show(running); return 0; }
                    string dir=Install();
                    Stage="启动离线引擎";
                    child=Start(dir);
                    for(int i=0; i<360; i++) {
                        if(child.WaitForExit(250)) throw new InvalidOperationException();
                        string url=Ready();
                        if(url!=null) { Show(url); break; }
                        if(i==359) throw new TimeoutException();
                    }
                } finally { gate.ReleaseMutex(); }
            }
            child.WaitForExit();
            if(child.ExitCode!=0) { Failure("本地服务异常结束。请重新打开，已保存的数据仍保留。"); return 3; }
            return 0;
        } catch(Exception e) {
            Failure(Stage+"失败，请检查磁盘空间、当前用户写入权限和文件摘要后重试。错误类型 "+e.GetType().Name);
            return 2;
        }
    }
}

