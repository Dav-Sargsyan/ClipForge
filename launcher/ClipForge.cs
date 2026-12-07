// ClipForge.exe: one program for every job, picked by what lies next to it.
//   main.py next to it          a source folder: start main.py with the Python it finds
//   app\main.py next to it      installed: put a downloaded update in place, add what is missing, start
//   nothing (ClipForge-Setup)   the installer (app.zip is built into the exe as a resource)
// Arguments:
//   debug            the program with a console and the page's developer tools
//   /repair          check and download again whatever is missing in an installation
//   /uninstall       remove the installation (clips and settings stay)
//   --after <pid>    wait for that process to end first (the program restarting after an update)
//   /cpu, /gpu       install PyTorch for the processor or for an NVIDIA card regardless of what is found
// Built by launcher\build.ps1 with the C# compiler that comes with Windows (.NET Framework 4, C# 5).
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Management;
using System.Net;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("ClipForge")]
[assembly: AssemblyProduct("ClipForge")]
[assembly: AssemblyDescription("Нарезка стримов в вертикальные клипы")]
[assembly: AssemblyVersion("1.1.0.0")]
[assembly: AssemblyFileVersion("1.1.0.0")]

static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Net.Init();
        string dir = Path.GetDirectoryName(Application.ExecutablePath);
        var opt = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int after = 0;
        for (int i = 0; i < args.Length; i++)
        {
            string a = args[i].Trim();
            if (a == "--after" && i + 1 < args.Length) int.TryParse(args[++i], out after);
            else opt.Add(a.TrimStart('-', '/'));
        }
        bool debug = opt.Contains("debug");
        try
        {
            if (opt.Contains("uninstall"))
                return Setup.Uninstall(dir);
            if (File.Exists(Path.Combine(dir, "main.py")))
                return Launcher.RunSource(dir, debug);
            if (File.Exists(Path.Combine(dir, "app", "main.py")))
                return Launcher.RunInstalled(dir, debug, after, opt.Contains("repair"), Gpu(opt));
            if (!Setup.HasPayload())
            {
                Ui.Error("Это ClipForge.exe без установщика внутри. Скачай ClipForge-Setup.exe со страницы релизов " +
                         "или положи ClipForge.exe в папку программы.");
                return 1;
            }
            var form = new SetupForm(SetupMode.Install, Setup.DefaultDir(), Gpu(opt));
            Application.Run(form);
            return form.Succeeded ? 0 : 1;
        }
        catch (Exception e)
        {
            Ui.Error("Что-то пошло не так:\n" + e.Message);
            return 1;
        }
    }

    // null: find out
    static bool? Gpu(HashSet<string> opt)
    {
        if (opt.Contains("cpu")) return false;
        if (opt.Contains("gpu")) return true;
        return null;
    }
}

// ============================================================================ starting the program
static class Launcher
{
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);

    // a source folder: Python of its own (python\), of an installation next to it, or of Клиппер
    public static int RunSource(string dir, bool debug)
    {
        if (!debug && BringForward(null))
            return 0;
        string parent = Path.GetDirectoryName(dir) ?? dir;
        string py = FirstFile(new[]
        {
            Path.Combine(dir, "python", "pythonw.exe"),
            Path.Combine(parent, "runtime", "python", "pythonw.exe"),
            Path.Combine(parent, "Клиппер", "python", "pythonw.exe"),
        });
        if (py == null)
        {
            Ui.Error("Не найден Python для ClipForge.\n\nНужна папка «python» внутри папки программы или папка " +
                     "«Клиппер» рядом с ней. Проще всего поставить программу через ClipForge-Setup.exe.\n\n" + dir);
            return 1;
        }
        return Start(py, dir, debug);
    }

    public static int RunInstalled(string dir, bool debug, int afterPid, bool repair, bool? gpu)
    {
        if (afterPid > 0)
            WaitExit(afterPid, 30000);
        else if (!debug && !repair && BringForward(Path.Combine(dir, "runtime")))
            return 0;

        Setup.TryDelete(Path.Combine(dir, "app.old"));
        Setup.TryDelete(Application.ExecutablePath + ".old");
        string err = ApplyUpdate(dir);
        if (err != null)
            Ui.Warn("Обновление не встало, открываю прежнюю версию.\n\n" + err);

        if (repair || Setup.Missing(dir).Count > 0)
        {
            var form = new SetupForm(SetupMode.Repair, dir, gpu);
            Application.Run(form);
            if (!form.Succeeded)
                return 1;
        }
        return Start(Path.Combine(dir, "runtime", "python", "pythonw.exe"), Path.Combine(dir, "app"), debug);
    }

    static int Start(string pythonw, string appDir, bool debug)
    {
        string main = Path.Combine(appDir, "main.py");
        var si = new ProcessStartInfo { WorkingDirectory = appDir, UseShellExecute = debug };
        if (debug)
        {
            si.FileName = Path.Combine(Path.GetDirectoryName(pythonw), "python.exe");
            si.Arguments = "-X utf8 \"" + main + "\" --debug";
        }
        else
        {
            si.FileName = pythonw;
            si.Arguments = "-X utf8 \"" + main + "\"";
            si.CreateNoWindow = true;
        }
        try
        {
            Process.Start(si);
            return 0;
        }
        catch (Exception e)
        {
            Ui.Error("Не получилось запустить ClipForge:\n" + e.Message);
            return 1;
        }
    }

    // update\app (unpacked by the running program) becomes app; the old one is kept until it is in place
    static string ApplyUpdate(string dir)
    {
        string upd = Path.Combine(dir, "update");
        string fresh = Path.Combine(upd, "app");
        if (!File.Exists(Path.Combine(upd, "ready")) || !File.Exists(Path.Combine(fresh, "main.py")))
            return null;
        string app = Path.Combine(dir, "app"), old = Path.Combine(dir, "app.old");
        try
        {
            Setup.TryDelete(old);
            Exception last = null;
            for (int i = 0; i < 20; i++)   // the closing program may hold its folder for a moment
            {
                try { Directory.Move(app, old); last = null; break; }
                catch (IOException e) { last = e; Thread.Sleep(500); }
                catch (UnauthorizedAccessException e) { last = e; Thread.Sleep(500); }
            }
            if (last != null)
                throw new Exception("Папка программы занята: " + last.Message);
            try
            {
                Directory.Move(fresh, app);
            }
            catch
            {
                Directory.Move(old, app);
                throw;
            }
            Setup.TryDelete(upd);
            Setup.TryDelete(old);
            SelfUpdate(Path.Combine(app, "ClipForge.exe"));
            Setup.WriteUninstallEntry(dir);
            return null;
        }
        catch (Exception e)
        {
            Setup.TryDelete(upd);
            return e.Message;
        }
    }

    // a running exe can be renamed but not overwritten: the new launcher takes its name for the next start
    static void SelfUpdate(string fresh)
    {
        string me = Application.ExecutablePath;
        try
        {
            if (!File.Exists(fresh) || Setup.Sha256(fresh) == Setup.Sha256(me))
                return;
            File.Move(me, me + ".old");
            File.Copy(fresh, me);
        }
        catch (Exception)
        {
            if (!File.Exists(me) && File.Exists(me + ".old"))
                File.Move(me + ".old", me);
        }
    }

    static void WaitExit(int pid, int ms)
    {
        try
        {
            using (var p = Process.GetProcessById(pid))
                p.WaitForExit(ms);
        }
        catch (ArgumentException)
        {
            // already gone
        }
        catch (InvalidOperationException)
        {
        }
    }

    static string FirstFile(string[] files)
    {
        foreach (string f in files)
            if (File.Exists(f))
                return f;
        return null;
    }

    // a Python of this installation still running (the window or a worker cutting a stream)
    public static bool Running(string dir)
    {
        string prefix = Path.GetFullPath(dir).TrimEnd('\\') + "\\";
        foreach (string name in new[] { "pythonw", "python" })
        foreach (Process p in Process.GetProcessesByName(name))
        {
            try
            {
                if (p.MainModule.FileName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    return true;
            }
            catch (Exception)
            {
            }
        }
        return false;
    }

    // the open ClipForge window (of this installation when python is given) comes forward
    static bool BringForward(string pythonDir)
    {
        foreach (Process p in Process.GetProcessesByName("pythonw"))
        {
            try
            {
                IntPtr h = p.MainWindowHandle;
                if (h != IntPtr.Zero && p.MainWindowTitle == "ClipForge" &&
                    (pythonDir == null || p.MainModule.FileName.StartsWith(Path.GetFullPath(pythonDir) + "\\", StringComparison.OrdinalIgnoreCase)))
                {
                    if (IsIconic(h))
                        ShowWindow(h, 9);   // SW_RESTORE
                    SetForegroundWindow(h);
                    return true;
                }
            }
            catch (Exception)
            {
                // a process that ended meanwhile, or of another user
            }
        }
        return false;
    }
}

// ============================================================================ what an installation consists of
enum SetupMode { Install, Repair }

class Cancelled : Exception { }

class Ctx
{
    public volatile bool Cancel;
    public Action<string, string> Text;      // headline, detail
    public Action<double> Progress;          // 0..1, below 0: unknown
    public Action<string> Log;
    public void Check() { if (Cancel) throw new Cancelled(); }
}

class Step
{
    public string Name;
    public Func<bool> Done;
    public Action<Ctx> Run;
}

static class Setup
{
    public const string PyVersion = "3.13.17";
    public const string Torch = "2.11.0";
    const string RegKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\ClipForge";

    // the models the program uses: folder → (Hugging Face repository, files)
    static readonly string[][] Models =
    {
        new[] { "whisper-large-v3-turbo", "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
                "config.json", "preprocessor_config.json", "tokenizer.json", "vocabulary.json", "model.bin" },
        new[] { "ast", "MIT/ast-finetuned-audioset-10-10-0.4593",
                "config.json", "preprocessor_config.json", "model.safetensors" },
    };

    public static string DefaultDir()
    {
        using (var k = Registry.CurrentUser.OpenSubKey(RegKey))
        {
            string loc = k == null ? null : k.GetValue("InstallLocation") as string;
            if (!string.IsNullOrEmpty(loc))
                return loc;
        }
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "ClipForge");
    }

    static string Py(string dir) { return Path.Combine(dir, "runtime", "python", "python.exe"); }
    static string Site(string dir) { return Path.Combine(dir, "runtime", "python", "Lib", "site-packages"); }
    static string Bin(string dir) { return Path.Combine(dir, "runtime", "bin"); }
    static string Downloads(string dir) { return Path.Combine(dir, "runtime", "downloads"); }

    static string KlipperModels()
    {
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Klipper", "models");
    }

    // a model is there when all its files are, in our folder or in Клиппер's (the program reads both)
    static bool ModelPresent(string dir, string[] m)
    {
        foreach (string root in new[] { Path.Combine(dir, "models"), KlipperModels() })
        {
            bool all = true;
            for (int i = 2; i < m.Length && all; i++)
                all = File.Exists(Path.Combine(root, m[0], m[i]));
            if (all)
                return true;
        }
        return false;
    }

    static string ReqHash(string dir)
    {
        string req = Path.Combine(dir, "app", "requirements.txt");
        return File.Exists(req) ? Sha256(req) : "";
    }

    static string ReqMark(string dir) { return Path.Combine(dir, "runtime", "requirements.sha256"); }

    // every part of an installation, in order; each knows whether it is already there
    public static List<Step> Steps(string dir, SetupMode mode, bool gpu)
    {
        var s = new List<Step>();
        if (mode == SetupMode.Install)
            s.Add(new Step { Name = "Программа", Done = () => false, Run = c => InstallApp(dir, c) });
        s.Add(new Step
        {
            Name = "Python",
            Done = () => File.Exists(Py(dir)),
            Run = c => InstallPython(dir, c),
        });
        s.Add(new Step
        {
            Name = "Установщик пакетов",
            Done = () => Directory.Exists(Path.Combine(Site(dir), "pip")) && Directory.Exists(Path.Combine(Site(dir), "setuptools")),
            Run = c => InstallPip(dir, c),
        });
        s.Add(new Step
        {
            Name = gpu ? "PyTorch для видеокарты" : "PyTorch",
            Done = () => File.Exists(Path.Combine(Site(dir), "torch", "__init__.py")),
            Run = c => Pip(dir, c, "install torch==" + Torch + " --index-url https://download.pytorch.org/whl/" +
                                   (gpu ? "cu128" : "cpu"), "PyTorch"),
        });
        s.Add(new Step
        {
            Name = "Библиотеки",
            Done = () => File.Exists(ReqMark(dir)) && File.ReadAllText(ReqMark(dir)).Trim() == ReqHash(dir),
            Run = c =>
            {
                Pip(dir, c, "install --no-build-isolation -r \"" + Path.Combine(dir, "app", "requirements.txt") + "\"", "библиотеки");
                File.WriteAllText(ReqMark(dir), ReqHash(dir));
            },
        });
        s.Add(new Step
        {
            Name = "ffmpeg",
            Done = () => File.Exists(Path.Combine(Bin(dir), "ffmpeg.exe")) && File.Exists(Path.Combine(Bin(dir), "ffprobe.exe")),
            Run = c => FromZip(dir, c, "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
                               "ffmpeg", new[] { "ffmpeg.exe", "ffprobe.exe" }),
        });
        s.Add(new Step
        {
            Name = "Deno (для YouTube)",
            Done = () => File.Exists(Path.Combine(Bin(dir), "deno.exe")),
            Run = c => FromZip(dir, c, "https://github.com/denoland/deno/releases/latest/download/deno-x86_64-pc-windows-msvc.zip",
                               "Deno", new[] { "deno.exe" }),
        });
        foreach (string[] m in Models)
        {
            string[] model = m;
            s.Add(new Step
            {
                Name = model[0] == "ast" ? "Нейросеть звуков (смех, крики, выстрелы)" : "Нейросеть распознавания речи",
                Done = () => ModelPresent(dir, model),
                Run = c => InstallModel(dir, c, model),
            });
        }
        if (mode == SetupMode.Install)
            s.Add(new Step { Name = "Ярлыки", Done = () => false, Run = c => { } });   // done by the form (needs its checkbox)
        return s;
    }

    // what an installed program lacks (the launcher opens the repair window for it)
    public static List<string> Missing(string dir)
    {
        var out_ = new List<string>();
        foreach (Step s in Steps(dir, SetupMode.Repair, true))
            if (!s.Done())
                out_.Add(s.Name);
        return out_;
    }

    // ---------------------------------------------------------------- the parts
    public static bool HasPayload()
    {
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
            return s != null;
    }

    public static string PayloadVersion()
    {
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
        {
            if (s == null)
                return "";
            using (var z = new ZipArchive(s, ZipArchiveMode.Read))
            {
                ZipArchiveEntry e = z.GetEntry("version.txt");
                if (e == null)
                    return "";
                using (var r = new StreamReader(e.Open()))
                    return r.ReadToEnd().Trim();
            }
        }
    }

    public static string InstalledVersion(string dir)
    {
        string f = Path.Combine(dir, "app", "version.txt");
        return File.Exists(f) ? File.ReadAllText(f).Trim() : "";
    }

    static void InstallApp(string dir, Ctx c)
    {
        string app = Path.Combine(dir, "app");
        string have = InstalledVersion(dir), mine = PayloadVersion();
        if (have != "" && CompareVersions(have, mine) > 0)
        {
            c.Log("Установлена более новая версия " + have + ": оставляю её");
        }
        else
        {
            c.Text("Распаковываю программу", "");
            Directory.CreateDirectory(dir);
            string tmp = app + ".new";
            TryDelete(tmp);
            using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("app.zip"))
            using (var z = new ZipArchive(s, ZipArchiveMode.Read))
                z.ExtractToDirectory(tmp);
            TryDelete(app);
            Directory.Move(tmp, app);
        }
        // the launcher that stays in the installation: the plain one from app\, or this one
        string launcher = Path.Combine(dir, "ClipForge.exe");
        string plain = Path.Combine(app, "ClipForge.exe");
        string me = Application.ExecutablePath;
        if (!string.Equals(Path.GetFullPath(launcher), Path.GetFullPath(me), StringComparison.OrdinalIgnoreCase))
        {
            if (File.Exists(launcher))
            {
                TryDelete(launcher + ".old");
                File.Move(launcher, launcher + ".old");   // may be running: rename, don't overwrite
            }
            File.Copy(File.Exists(plain) ? plain : me, launcher);
        }
    }

    static void InstallPython(string dir, Ctx c)
    {
        string zip = Path.Combine(Downloads(dir), "python-" + PyVersion + ".zip");
        Net.Download("https://www.python.org/ftp/python/" + PyVersion + "/python-" + PyVersion + "-embed-amd64.zip",
                     zip, "Python", c);
        string target = Path.Combine(dir, "runtime", "python");
        string tmp = target + ".new";
        TryDelete(tmp);
        ZipFile.ExtractToDirectory(zip, tmp);
        // the embedded Python reads its module paths from this file; "import site" turns on site-packages
        string pth = Directory.GetFiles(tmp, "python*._pth")[0];
        string zipName = Path.GetFileNameWithoutExtension(pth) + ".zip";
        File.WriteAllText(pth, zipName + "\r\n.\r\nLib\\site-packages\r\nimport site\r\n");
        TryDelete(target);
        Directory.Move(tmp, target);
        File.Delete(zip);
    }

    static void InstallPip(string dir, Ctx c)
    {
        string gp = Path.Combine(Downloads(dir), "get-pip.py");
        Net.Download("https://bootstrap.pypa.io/get-pip.py", gp, "pip", c);
        c.Text("Ставлю pip", "");
        c.Progress(-1);
        Proc.Run(Py(dir), "\"" + gp + "\" --no-warn-script-location --progress-bar raw", Downloads(dir), c, null);
        File.Delete(gp);
        // the embedded Python can't build packages in pip's isolated environment (its ._pth hides it):
        // setuptools goes into the runtime itself, and source packages (proxy_tools) build with --no-build-isolation
        Pip(dir, c, "install setuptools wheel", "setuptools");
    }

    static readonly Regex RxProgress = new Regex(@"^Progress (\d+) of (\d+)");
    static readonly Regex RxDownloading = new Regex(@"^\s*Downloading (\S+?)(?:-\d[^ ]*)? \(([^)]+)\)");
    static readonly Regex RxCollecting = new Regex(@"^\s*Collecting (\S+)");

    static void Pip(string dir, Ctx c, string args, string what)
    {
        c.Text("Скачиваю " + what, "Ищу пакеты…");
        c.Progress(-1);
        string current = "";
        long lastTotal = 0;
        Proc.Run(Py(dir), "-m pip " + args + " --no-warn-script-location --progress-bar raw --disable-pip-version-check",
                 Path.Combine(dir, "runtime"), c, line =>
        {
            Match m = RxProgress.Match(line);
            if (m.Success)
            {
                long done = long.Parse(m.Groups[1].Value), total = long.Parse(m.Groups[2].Value);
                if (total > 0)
                {
                    lastTotal = total;
                    c.Progress((double)done / total);
                    c.Text("Скачиваю " + what, current + ": " + Ui.Size(done) + " из " + Ui.Size(total));
                }
                return;
            }
            m = RxDownloading.Match(line);
            if (m.Success)
            {
                current = m.Groups[1].Value;
                c.Text("Скачиваю " + what, current + " (" + m.Groups[2].Value + ")");
                return;
            }
            m = RxCollecting.Match(line);
            if (m.Success)
            {
                c.Text("Скачиваю " + what, "Пакет " + m.Groups[1].Value);
                return;
            }
            if (line.StartsWith("Installing collected packages"))
            {
                c.Progress(-1);
                c.Text("Устанавливаю " + what, "Распаковка на диск, это пара минут");
            }
        });
    }

    static void FromZip(string dir, Ctx c, string url, string what, string[] names)
    {
        string zip = Path.Combine(Downloads(dir), what + ".zip");
        Net.Download(url, zip, what, c);
        c.Text("Распаковываю " + what, "");
        c.Progress(-1);
        Directory.CreateDirectory(Bin(dir));
        using (ZipArchive z = ZipFile.OpenRead(zip))
        {
            foreach (string n in names)
            {
                ZipArchiveEntry hit = null;
                foreach (ZipArchiveEntry e in z.Entries)
                    if (string.Equals(e.Name, n, StringComparison.OrdinalIgnoreCase))
                        hit = e;
                if (hit == null)
                    throw new Exception("В архиве " + what + " нет " + n);
                hit.ExtractToFile(Path.Combine(Bin(dir), n), true);
            }
        }
        File.Delete(zip);
    }

    static void InstallModel(string dir, Ctx c, string[] m)
    {
        string folder = Path.Combine(dir, "models", m[0]);
        Directory.CreateDirectory(folder);
        for (int i = 2; i < m.Length; i++)
        {
            string dest = Path.Combine(folder, m[i]);
            if (File.Exists(dest))
                continue;
            Net.Download("https://huggingface.co/" + m[1] + "/resolve/main/" + m[i], dest, "нейросеть " + m[0], c);
        }
    }

    // ---------------------------------------------------------------- Windows bits
    public static void Shortcuts(string dir, bool desktop)
    {
        string exe = Path.Combine(dir, "ClipForge.exe");
        string menu = Environment.GetFolderPath(Environment.SpecialFolder.Programs);
        MakeShortcut(Path.Combine(menu, "ClipForge.lnk"), exe, dir);
        string desk = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "ClipForge.lnk");
        if (desktop)
            MakeShortcut(desk, exe, dir);
    }

    static void MakeShortcut(string lnkPath, string target, string workDir)
    {
        Type t = Type.GetTypeFromProgID("WScript.Shell");
        object shell = Activator.CreateInstance(t);
        try
        {
            object lnk = t.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { lnkPath });
            Type lt = lnk.GetType();
            lt.InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { target });
            lt.InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { workDir });
            lt.InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { target + ",0" });
            lt.InvokeMember("Description", BindingFlags.SetProperty, null, lnk, new object[] { "Нарезка стримов в вертикальные клипы" });
            lt.InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
            Marshal.FinalReleaseComObject(lnk);
        }
        finally
        {
            Marshal.FinalReleaseComObject(shell);
        }
    }

    public static void WriteUninstallEntry(string dir)
    {
        string exe = Path.Combine(dir, "ClipForge.exe");
        using (RegistryKey k = Registry.CurrentUser.CreateSubKey(RegKey))
        {
            k.SetValue("DisplayName", "ClipForge");
            k.SetValue("DisplayVersion", InstalledVersion(dir));
            k.SetValue("Publisher", "ClipForge");
            k.SetValue("DisplayIcon", exe + ",0");
            k.SetValue("InstallLocation", dir);
            k.SetValue("UninstallString", "\"" + exe + "\" /uninstall");
            k.SetValue("NoModify", 1, RegistryValueKind.DWord);
            k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            k.SetValue("EstimatedSize", (int)Math.Min(int.MaxValue, FolderSize(dir) / 1024), RegistryValueKind.DWord);
        }
    }

    public static int Uninstall(string dir)
    {
        if (!File.Exists(Path.Combine(dir, "app", "main.py")) && !Directory.Exists(Path.Combine(dir, "runtime")))
        {
            Ui.Error("Здесь нет установленного ClipForge:\n" + dir);
            return 1;
        }
        if (Launcher.Running(dir))
        {
            Ui.Warn("Сначала закрой ClipForge, потом удаляй.");
            return 1;
        }
        string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "ClipForge");
        if (MessageBox.Show("Удалить ClipForge вместе с Python и нейросетями?\n\nГотовые клипы останутся, настройки тоже " +
                            "(" + data + ").", "ClipForge", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
            return 1;
        TryDeleteFile(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "ClipForge.lnk"));
        TryDeleteFile(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "ClipForge.lnk"));
        try { Registry.CurrentUser.DeleteSubKeyTree(RegKey, false); } catch (Exception) { }
        foreach (string d in new[] { "app", "app.old", "app.new", "update", "runtime", "models" })
            TryDelete(Path.Combine(dir, d));
        TryDeleteFile(Path.Combine(dir, "setup.log"));
        // this exe is still running: a hidden console removes it and the folder a moment after it ends
        Process.Start(new ProcessStartInfo("cmd.exe", "/c ping 127.0.0.1 -n 3 >nul & rmdir /s /q \"" + dir + "\"")
        {
            CreateNoWindow = true,
            UseShellExecute = false,
            WorkingDirectory = Path.GetTempPath(),
        });
        MessageBox.Show("ClipForge удалён.", "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Information);
        return 0;
    }

    public static bool DetectNvidia()
    {
        try
        {
            using (var q = new ManagementObjectSearcher("SELECT Name FROM Win32_VideoController"))
                foreach (ManagementBaseObject o in q.Get())
                {
                    string n = Convert.ToString(o["Name"]);
                    if (n.IndexOf("NVIDIA", StringComparison.OrdinalIgnoreCase) >= 0)
                        return true;
                }
        }
        catch (Exception)
        {
        }
        return File.Exists(Path.Combine(Environment.SystemDirectory, "nvidia-smi.exe"));
    }

    public static string NvidiaName()
    {
        try
        {
            using (var q = new ManagementObjectSearcher("SELECT Name FROM Win32_VideoController"))
                foreach (ManagementBaseObject o in q.Get())
                {
                    string n = Convert.ToString(o["Name"]);
                    if (n.IndexOf("NVIDIA", StringComparison.OrdinalIgnoreCase) >= 0)
                        return n;
                }
        }
        catch (Exception)
        {
        }
        return "";
    }

    // ---------------------------------------------------------------- helpers
    public static int CompareVersions(string a, string b)
    {
        string[] x = a.Split('.'), y = b.Split('.');
        for (int i = 0; i < Math.Max(x.Length, y.Length); i++)
        {
            int p = 0, q = 0;
            if (i < x.Length) int.TryParse(Regex.Replace(x[i], @"\D", ""), out p);
            if (i < y.Length) int.TryParse(Regex.Replace(y[i], @"\D", ""), out q);
            if (p != q)
                return p.CompareTo(q);
        }
        return 0;
    }

    public static string Sha256(string file)
    {
        using (var h = SHA256.Create())
        using (FileStream f = File.OpenRead(file))
            return BitConverter.ToString(h.ComputeHash(f)).Replace("-", "").ToLowerInvariant();
    }

    public static long FolderSize(string dir)
    {
        long n = 0;
        try
        {
            foreach (string f in Directory.EnumerateFiles(dir, "*", SearchOption.AllDirectories))
                try { n += new FileInfo(f).Length; } catch (Exception) { }
        }
        catch (Exception)
        {
        }
        return n;
    }

    public static void TryDelete(string dir)
    {
        try
        {
            if (Directory.Exists(dir))
                Directory.Delete(dir, true);
            else if (File.Exists(dir))
                File.Delete(dir);
        }
        catch (Exception)
        {
        }
    }

    static void TryDeleteFile(string f)
    {
        try { if (File.Exists(f)) File.Delete(f); } catch (Exception) { }
    }
}

// ============================================================================ downloads and processes
static class Net
{
    public static void Init()
    {
        try { ServicePointManager.SecurityProtocol = (SecurityProtocolType)(3072 | 12288); }   // TLS 1.2 + 1.3
        catch (NotSupportedException) { ServicePointManager.SecurityProtocol = (SecurityProtocolType)3072; }
        ServicePointManager.DefaultConnectionLimit = 8;
    }

    // resumable: a broken download goes on from where it stopped (.part file + Range)
    public static void Download(string url, string dest, string what, Ctx c)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(dest));
        string part = dest + ".part";
        for (int attempt = 1; ; attempt++)
        {
            c.Check();
            try
            {
                long have = File.Exists(part) ? new FileInfo(part).Length : 0;
                var req = (HttpWebRequest)WebRequest.Create(url);
                req.UserAgent = "ClipForge-Setup";
                req.Timeout = 30000;
                req.ReadWriteTimeout = 60000;
                if (have > 0)
                    req.AddRange(have);
                HttpWebResponse resp;
                try
                {
                    resp = (HttpWebResponse)req.GetResponse();
                }
                catch (WebException e)
                {
                    var r = e.Response as HttpWebResponse;
                    if (r != null && (int)r.StatusCode == 416)   // the .part is already whole
                    {
                        r.Close();
                        break;
                    }
                    throw;
                }
                using (resp)
                {
                    bool resumed = resp.StatusCode == HttpStatusCode.PartialContent;
                    if (!resumed)
                        have = 0;
                    long total = resp.ContentLength >= 0 ? resp.ContentLength + have : -1;
                    using (Stream s = resp.GetResponseStream())
                    using (var f = new FileStream(part, resumed ? FileMode.Append : FileMode.Create, FileAccess.Write))
                    {
                        var buf = new byte[1 << 16];
                        long done = have, mark = have;
                        var sw = Stopwatch.StartNew();
                        long lastUi = -1000;
                        int n;
                        while ((n = s.Read(buf, 0, buf.Length)) > 0)
                        {
                            c.Check();
                            f.Write(buf, 0, n);
                            done += n;
                            long ms = sw.ElapsedMilliseconds;
                            if (ms - lastUi > 200)
                            {
                                lastUi = ms;
                                double speed = (done - mark) / Math.Max(0.5, ms / 1000.0);
                                c.Progress(total > 0 ? (double)done / total : -1);
                                c.Text("Скачиваю " + what, Ui.Size(done) + (total > 0 ? " из " + Ui.Size(total) : "") +
                                       "   ·   " + Ui.Size((long)speed) + "/с" +
                                       (total > 0 && speed > 0 ? "   ·   " + Ui.Eta((total - done) / speed) : ""));
                            }
                        }
                        if (total > 0 && done < total)
                            throw new IOException("связь оборвалась на " + Ui.Size(done) + " из " + Ui.Size(total));
                    }
                }
                break;
            }
            catch (Cancelled)
            {
                throw;
            }
            catch (Exception e)
            {
                if (attempt >= 6)
                    throw new Exception("Не скачалось: " + what + "\n" + e.Message);
                c.Log("Повтор (" + attempt + "): " + e.Message);
                c.Text("Связь прервалась, продолжаю…", e.Message);
                for (int i = 0; i < attempt * 10; i++) { c.Check(); Thread.Sleep(300); }
            }
        }
        if (File.Exists(dest))
            File.Delete(dest);
        File.Move(part, dest);
    }
}

static class Proc
{
    public static void Run(string exe, string args, string cwd, Ctx c, Action<string> onLine)
    {
        Directory.CreateDirectory(cwd);
        var si = new ProcessStartInfo(exe, args)
        {
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true,
            WorkingDirectory = cwd,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        si.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
        si.EnvironmentVariables["PYTHONUTF8"] = "1";
        si.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
        si.EnvironmentVariables["PIP_NO_INPUT"] = "1";
        var tail = new Queue<string>();
        DataReceivedEventHandler h = (s, e) =>
        {
            if (e.Data == null)
                return;
            lock (tail)
            {
                tail.Enqueue(e.Data);
                while (tail.Count > 12)
                    tail.Dequeue();
            }
            c.Log(e.Data);
            if (onLine != null)
            {
                try { onLine(e.Data); } catch (Exception) { }
            }
        };
        using (Process p = Process.Start(si))
        {
            p.OutputDataReceived += h;
            p.ErrorDataReceived += h;
            p.BeginOutputReadLine();
            p.BeginErrorReadLine();
            while (!p.WaitForExit(250))
            {
                if (c.Cancel)
                {
                    KillTree(p.Id);
                    throw new Cancelled();
                }
            }
            p.WaitForExit();
            if (p.ExitCode != 0)
            {
                var lines = new List<string>();
                lock (tail)
                    foreach (string l in tail)
                        if (l.Trim() != "" && !l.StartsWith("Progress "))
                            lines.Add(l.Trim());
                if (lines.Count > 4)
                    lines.RemoveRange(0, lines.Count - 4);
                throw new Exception(Path.GetFileNameWithoutExtension(exe) + " завершился с ошибкой " + p.ExitCode + "\n" +
                                    string.Join("\n", lines.ToArray()));
            }
        }
    }

    static void KillTree(int pid)
    {
        try
        {
            using (Process k = Process.Start(new ProcessStartInfo("taskkill", "/PID " + pid + " /T /F")
                   { CreateNoWindow = true, UseShellExecute = false }))
                k.WaitForExit(5000);
        }
        catch (Exception)
        {
        }
    }
}

// ============================================================================ the window
static class Ui
{
    public static readonly Color Bg = Color.FromArgb(0x14, 0x16, 0x1B);
    public static readonly Color Surface = Color.FromArgb(0x1C, 0x1F, 0x26);
    public static readonly Color Raised = Color.FromArgb(0x26, 0x2A, 0x33);
    public static readonly Color Line = Color.FromArgb(0x2C, 0x30, 0x3A);
    public static readonly Color Text = Color.FromArgb(0xEC, 0xEA, 0xE4);
    public static readonly Color Muted = Color.FromArgb(0x8E, 0x93, 0x9E);
    public static readonly Color Gold = Color.FromArgb(0xD6, 0xB6, 0x75);
    public static readonly Color GoldHi = Color.FromArgb(0xE6, 0xCB, 0x92);
    public static readonly Color GoldInk = Color.FromArgb(0x1C, 0x17, 0x0D);
    public static readonly Color Danger = Color.FromArgb(0xE5, 0x8A, 0x7E);

    public static void Error(string text) { MessageBox.Show(text, "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Error); }
    public static void Warn(string text) { MessageBox.Show(text, "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Warning); }

    public static string Size(long b)
    {
        var ru = CultureInfo.GetCultureInfo("ru-RU");
        if (b >= 1L << 30) return (b / (double)(1L << 30)).ToString("0.00", ru) + " ГБ";
        if (b >= 1L << 20) return (b / (double)(1L << 20)).ToString(b >= 100L << 20 ? "0" : "0.0", ru) + " МБ";
        return Math.Max(1, b / 1024) + " КБ";
    }

    public static string Eta(double sec)
    {
        if (sec < 60) return "меньше минуты";
        if (sec < 3600) return "ещё " + (int)Math.Ceiling(sec / 60) + " мин";
        return "ещё " + (int)(sec / 3600) + " ч " + (int)(sec % 3600 / 60) + " мин";
    }
}

class Bar : Control
{
    double value = -1;
    float phase;
    readonly System.Windows.Forms.Timer anim = new System.Windows.Forms.Timer { Interval = 30 };

    public Bar()
    {
        SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
        anim.Tick += (s, e) => { phase = (phase + 0.012f) % 1.4f; Invalidate(); };
    }

    public double Value
    {
        get { return value; }
        set
        {
            this.value = value;
            anim.Enabled = value < 0 && Visible;
            Invalidate();
        }
    }

    protected override void OnVisibleChanged(EventArgs e)
    {
        base.OnVisibleChanged(e);
        anim.Enabled = value < 0 && Visible;
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        Graphics g = e.Graphics;
        g.Clear(Ui.Bg);
        g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
        using (var track = new SolidBrush(Ui.Raised))
            Fill(g, track, 0, Width);
        using (var gold = new SolidBrush(Ui.Gold))
        {
            if (value >= 0)
                Fill(g, gold, 0, (float)(Width * Math.Min(1, value)));
            else
            {
                float w = Width * 0.28f, x = (phase - 0.3f) * Width;
                Fill(g, gold, Math.Max(0, x), Math.Min(Width, x + w) - Math.Max(0, x));
            }
        }
    }

    void Fill(Graphics g, Brush b, float x, float w)
    {
        if (w <= 0)
            return;
        float r = Height;
        using (var path = new System.Drawing.Drawing2D.GraphicsPath())
        {
            if (w < r) r = w;
            path.AddArc(x, 0, r, Height - 1, 90, 180);
            path.AddArc(x + w - r, 0, r, Height - 1, 270, 180);
            path.CloseFigure();
            g.FillPath(b, path);
        }
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) anim.Dispose();
        base.Dispose(disposing);
    }
}

class FlatButton : Button
{
    public FlatButton(string text, bool primary)
    {
        Text = text;
        FlatStyle = FlatStyle.Flat;
        FlatAppearance.BorderSize = primary ? 0 : 1;
        FlatAppearance.BorderColor = Ui.Line;
        BackColor = primary ? Ui.Gold : Ui.Bg;
        ForeColor = primary ? Ui.GoldInk : Ui.Text;
        FlatAppearance.MouseOverBackColor = primary ? Ui.GoldHi : Ui.Surface;
        FlatAppearance.MouseDownBackColor = primary ? Ui.Gold : Ui.Raised;
        Font = new Font("Segoe UI Semibold", 10f);
        Cursor = Cursors.Hand;
        Height = 40;
        UseVisualStyleBackColor = false;
    }
}

class SetupForm : Form
{
    [DllImport("dwmapi.dll")] static extern int DwmSetWindowAttribute(IntPtr h, int attr, ref int value, int size);

    public bool Succeeded;
    readonly SetupMode mode;
    string dir;
    readonly bool gpu;
    readonly string gpuName;
    readonly Ctx ctx = new Ctx();
    StreamWriter log;
    Thread worker;
    bool running, finished;

    // install page
    readonly Panel pageInstall = new Panel();
    readonly TextBox pathBox = new TextBox();
    readonly CheckBox desktopBox = new CheckBox();
    readonly Label about = new Label();
    // progress page
    readonly Panel pageWork = new Panel();
    readonly Label stepLabel = new Label(), headline = new Label(), detail = new Label(), logLine = new Label();
    readonly Bar bar = new Bar();
    // buttons
    readonly FlatButton primary = new FlatButton("Установить", true);
    readonly FlatButton secondary = new FlatButton("Отмена", false);

    string pendingHead, pendingDetail;
    double pendingProgress = -2;
    readonly System.Windows.Forms.Timer ui = new System.Windows.Forms.Timer { Interval = 80 };

    public SetupForm(SetupMode mode, string dir, bool? gpu)
    {
        this.mode = mode;
        this.dir = dir;
        gpuName = Setup.NvidiaName();
        this.gpu = gpu.HasValue ? gpu.Value : Setup.DetectNvidia();

        Text = mode == SetupMode.Install ? "Установка ClipForge" : "ClipForge";
        try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.Dpi;
        AutoScaleDimensions = new SizeF(96f, 96f);
        ClientSize = new Size(620, 420);
        BackColor = Ui.Bg;
        ForeColor = Ui.Text;
        Font = new Font("Segoe UI", 9.75f);

        var logo = new PictureBox { Location = new Point(32, 30), Size = new Size(48, 48), SizeMode = PictureBoxSizeMode.Zoom };
        try
        {
            using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("logo.png"))
            using (var b = new Bitmap(s))
                logo.Image = new Bitmap(b);
        }
        catch (Exception)
        {
        }
        var title = new Label { Text = "ClipForge", Location = new Point(92, 26), AutoSize = true,
                                Font = new Font("Segoe UI Semibold", 20f), ForeColor = Ui.Text };
        string ver = mode == SetupMode.Install ? Setup.PayloadVersion() : Setup.InstalledVersion(dir);
        var sub = new Label { Text = "Нарезка стримов в вертикальные клипы" + (ver != "" ? "   ·   версия " + ver : ""),
                              Location = new Point(95, 64), AutoSize = true, ForeColor = Ui.Muted };
        Controls.AddRange(new Control[] { logo, title, sub });

        // ---- install page
        pageInstall.SetBounds(0, 104, 620, 230);
        var pathLabel = new Label { Text = "Папка программы", Location = new Point(32, 14), AutoSize = true, ForeColor = Ui.Muted };
        pathBox.SetBounds(32, 38, 438, 30);
        pathBox.Text = dir;
        pathBox.BackColor = Ui.Surface;
        pathBox.ForeColor = Ui.Text;
        pathBox.BorderStyle = BorderStyle.FixedSingle;
        pathBox.Font = new Font("Segoe UI", 10.5f);
        var browse = new FlatButton("Изменить", false) { Location = new Point(480, 35), Width = 108, Height = 32 };
        browse.Font = new Font("Segoe UI", 9.75f);
        browse.Click += (s, e) => Browse();
        desktopBox.Text = "Ярлык на рабочем столе";
        desktopBox.Checked = true;
        desktopBox.Location = new Point(32, 82);
        desktopBox.AutoSize = true;
        desktopBox.ForeColor = Ui.Text;
        desktopBox.FlatStyle = FlatStyle.Flat;
        about.SetBounds(32, 124, 556, 100);
        about.ForeColor = Ui.Muted;
        about.Text = (this.gpu
            ? "Скачается около 5 ГБ: Python с PyTorch для видеокарты" + (gpuName != "" ? " " + gpuName.Replace("NVIDIA GeForce ", "") : " NVIDIA") +
              ", нейросети распознавания речи и звуков и ffmpeg. На диске займёт около 9 ГБ."
            : "Скачается около 2,5 ГБ: Python с PyTorch, нейросети распознавания речи и звуков и ffmpeg. Видеокарты NVIDIA " +
              "не нашлось, поэтому всё будет считаться на процессоре: это медленнее. На диске займёт около 4 ГБ.") +
            "\n\nЭто один раз: дальше обновления весят несколько мегабайт и ставятся из самой программы. " +
            "Если связь оборвётся, установка продолжится с того же места.";
        pageInstall.Controls.AddRange(new Control[] { pathLabel, pathBox, browse, desktopBox, about });

        // ---- progress page
        pageWork.SetBounds(0, 104, 620, 230);
        pageWork.Visible = false;
        stepLabel.SetBounds(32, 22, 556, 20);
        stepLabel.ForeColor = Ui.Gold;
        stepLabel.Font = new Font("Segoe UI Semibold", 9.75f);
        headline.SetBounds(32, 46, 556, 30);
        headline.Font = new Font("Segoe UI Semibold", 13.5f);
        headline.AutoEllipsis = true;
        bar.SetBounds(32, 92, 556, 6);
        detail.SetBounds(32, 108, 556, 22);
        detail.ForeColor = Ui.Muted;
        detail.AutoEllipsis = true;
        logLine.SetBounds(32, 160, 556, 60);
        logLine.ForeColor = Color.FromArgb(0x5F, 0x64, 0x6E);
        logLine.Font = new Font("Segoe UI", 8.5f);
        logLine.AutoEllipsis = true;
        pageWork.Controls.AddRange(new Control[] { stepLabel, headline, bar, detail, logLine });

        Controls.Add(pageInstall);
        Controls.Add(pageWork);
        var rule = new Panel { BackColor = Ui.Line, Bounds = new Rectangle(0, 344, 620, 1) };
        Controls.Add(rule);
        primary.SetBounds(452, 362, 136, 40);
        secondary.SetBounds(332, 362, 110, 40);
        primary.Click += (s, e) => Primary();
        secondary.Click += (s, e) => Close();
        Controls.Add(primary);
        Controls.Add(secondary);
        AcceptButton = primary;
        ActiveControl = primary;

        ui.Tick += (s, e) => Flush();
        ui.Start();
        ctx.Text = (h, d) => { lock (ui) { pendingHead = h; pendingDetail = d; } };
        ctx.Progress = p => { lock (ui) pendingProgress = p; };
        ctx.Log = Log;

        if (mode == SetupMode.Repair)
            Shown += (s, e) => Begin();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        int on = 1;
        try { DwmSetWindowAttribute(Handle, 20, ref on, 4); } catch (Exception) { }   // dark title bar
    }

    void Browse()
    {
        using (var d = new FolderBrowserDialog { Description = "Куда поставить ClipForge (создастся папка ClipForge)" })
        {
            if (d.ShowDialog(this) == DialogResult.OK)
                pathBox.Text = Path.GetFileName(d.SelectedPath).Equals("ClipForge", StringComparison.OrdinalIgnoreCase)
                    ? d.SelectedPath : Path.Combine(d.SelectedPath, "ClipForge");
        }
    }

    void Primary()
    {
        if (finished && Succeeded)
        {
            if (mode == SetupMode.Install)
                Process.Start(new ProcessStartInfo(Path.Combine(dir, "ClipForge.exe")) { WorkingDirectory = dir });
            Close();
            return;
        }
        Begin();
    }

    void Begin()
    {
        if (running)
            return;
        if (mode == SetupMode.Install)
        {
            try
            {
                dir = Path.GetFullPath(pathBox.Text.Trim());
            }
            catch (Exception)
            {
                Ui.Warn("Не похоже на путь к папке: " + pathBox.Text);
                return;
            }
            if (File.Exists(Path.Combine(dir, "main.py")))
            {
                Ui.Warn("В этой папке лежат исходники ClipForge. Выбери другую папку.");
                return;
            }
            if (Launcher.Running(dir))
            {
                Ui.Warn("ClipForge из этой папки сейчас открыт. Закрой его и нажми «Установить» ещё раз.");
                return;
            }
            long need = (gpu ? 9L : 4L) << 30;
            try
            {
                var drive = new DriveInfo(Path.GetPathRoot(dir));
                long have = drive.AvailableFreeSpace + Setup.FolderSize(dir);
                if (have < need && MessageBox.Show(this, "На диске " + drive.Name + " свободно " + Ui.Size(drive.AvailableFreeSpace) +
                        ", а нужно около " + Ui.Size(need) + ". Всё равно ставить?", "ClipForge",
                        MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes)
                    return;
            }
            catch (Exception)
            {
            }
        }
        running = true;
        finished = false;
        ctx.Cancel = false;
        pageInstall.Visible = false;
        pageWork.Visible = true;
        primary.Visible = false;
        secondary.Text = "Отмена";
        secondary.Left = primary.Right - secondary.Width;
        headline.ForeColor = Ui.Text;
        bar.Value = -1;
        bool desktop = desktopBox.Checked;
        worker = new Thread(() => Work(desktop)) { IsBackground = true };
        worker.Start();
    }

    void Work(bool desktop)
    {
        string error = null;
        try
        {
            Directory.CreateDirectory(dir);
            lock (ui)
                log = new StreamWriter(Path.Combine(dir, "setup.log"), true, Encoding.UTF8) { AutoFlush = true };
            Log("==== " + DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss") + " " + mode + " в " + dir + ", gpu " + gpu);
            List<Step> steps = Setup.Steps(dir, mode, gpu);
            var todo = steps.FindAll(s => !s.Done());
            for (int i = 0; i < todo.Count; i++)
            {
                ctx.Check();
                Step s = todo[i];
                string label = "Шаг " + (i + 1) + " из " + todo.Count + "   ·   " + s.Name;
                BeginInvoke((Action)(() => stepLabel.Text = label));
                ctx.Text(s.Name, "");
                ctx.Progress(-1);
                Log("-- " + s.Name);
                if (s.Name == "Ярлыки")
                {
                    ctx.Text("Создаю ярлыки", "");
                    Setup.Shortcuts(dir, desktop);
                }
                else
                    s.Run(ctx);
            }
            Setup.TryDelete(Path.Combine(dir, "runtime", "downloads"));
            if (mode == SetupMode.Install || File.Exists(Path.Combine(dir, "ClipForge.exe")))
                Setup.WriteUninstallEntry(dir);
            Log("ok");
        }
        catch (Cancelled)
        {
            error = "";
            Log("отменено");
        }
        catch (Exception e)
        {
            error = e.Message;
            Log("ОШИБКА: " + e);
        }
        lock (ui)
        {
            if (log != null) { log.Dispose(); log = null; }
        }
        try { BeginInvoke((Action)(() => Done(error))); } catch (InvalidOperationException) { }
    }

    void Done(string error)
    {
        running = false;
        finished = true;
        Succeeded = error == null;
        Flush();
        primary.Visible = true;
        secondary.Left = primary.Left - 10 - secondary.Width;
        if (Succeeded)
        {
            bar.Value = 1;
            stepLabel.Text = "Готово";
            if (mode == SetupMode.Repair)
            {
                Close();
                return;
            }
            headline.Text = "ClipForge установлен";
            detail.Text = "Ярлык есть в меню Пуск" + (desktopBox.Checked ? " и на рабочем столе" : "") +
                          ". Удалить можно в «Параметры → Приложения».";
            logLine.Text = "";
            primary.Text = "Запустить";
            secondary.Text = "Закрыть";
        }
        else if (error == "")
        {
            Close();
        }
        else
        {
            bar.Value = 0;
            headline.ForeColor = Ui.Danger;
            headline.Text = "Установка остановилась";
            detail.Text = error.Split('\n')[0];
            logLine.Text = error.Contains("\n") ? error.Substring(error.IndexOf('\n') + 1) : "Подробности в " + Path.Combine(dir, "setup.log");
            primary.Text = "Продолжить";
            secondary.Text = "Закрыть";
        }
    }

    void Flush()
    {
        string h, d;
        double p;
        lock (ui)
        {
            h = pendingHead; d = pendingDetail; p = pendingProgress;
            pendingHead = pendingDetail = null; pendingProgress = -2;
        }
        if (h != null) headline.Text = h;
        if (d != null) detail.Text = d;
        if (p > -2) bar.Value = p;
    }

    string lastLog;
    void Log(string line)
    {
        lock (ui)
        {
            if (log != null)
                log.WriteLine(line);
        }
        if (line.StartsWith("Progress ") || line.StartsWith("-- ") || line.StartsWith("==== ") || line.Trim() == "")
            return;
        lastLog = line.Trim();
        try { BeginInvoke((Action)(() => logLine.Text = lastLog)); } catch (InvalidOperationException) { }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (running)
        {
            string q = mode == SetupMode.Install
                ? "Прервать установку? Скачанное сохранится, и в следующий раз установка продолжится с того же места."
                : "Прервать? ClipForge не запустится, пока не докачается всё нужное.";
            if (MessageBox.Show(this, q, "ClipForge", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes)
            {
                e.Cancel = true;
                return;
            }
            ctx.Cancel = true;
            secondary.Enabled = false;
            headline.Text = "Останавливаю…";
            if (worker != null && !worker.Join(8000))
                Log("не дождался остановки");
            running = false;
        }
        ui.Stop();
        base.OnFormClosing(e);
    }
}
