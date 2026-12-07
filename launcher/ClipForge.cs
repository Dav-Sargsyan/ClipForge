// ClipForge.exe: starts the program (main.py) with the Python it finds, without a console window.
// If ClipForge is already open, brings its window forward instead of opening a second one.
//   ClipForge.exe          the program
//   ClipForge.exe debug    with a console and the page's developer tools
// Built by launcher\build.ps1 with the C# compiler that comes with Windows (.NET Framework 4).
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

[assembly: AssemblyTitle("ClipForge")]
[assembly: AssemblyProduct("ClipForge")]
[assembly: AssemblyDescription("Нарезка стримов в вертикальные клипы")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class Launcher
{
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr h);

    [STAThread]
    static int Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        bool debug = args.Length > 0 && args[0].Trim('-', '/').ToLowerInvariant() == "debug";

        if (!debug && BringForward())
            return 0;

        string py = FindPython(dir);
        if (py == null)
        {
            MessageBox.Show(
                "Не найден Python для ClipForge.\n\n" +
                "Нужна папка «Клиппер» рядом с папкой ClipForge (из неё берутся Python, нейросети и ffmpeg) " +
                "или своя папка «python» внутри папки ClipForge.\n\nПапка ClipForge: " + dir,
                "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        string main = Path.Combine(dir, "main.py");
        if (!File.Exists(main))
        {
            MessageBox.Show("Рядом с ClipForge.exe нет main.py. Положи ClipForge.exe в папку программы.\n\n" + dir,
                            "ClipForge", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }

        var si = new ProcessStartInfo
        {
            WorkingDirectory = dir,
            UseShellExecute = debug,   // debug: python.exe gets a console of its own
        };
        if (debug)
        {
            si.FileName = Path.Combine(Path.GetDirectoryName(py), "python.exe");
            si.Arguments = "-X utf8 \"" + main + "\" --debug";
        }
        else
        {
            si.FileName = py;
            si.Arguments = "-X utf8 \"" + main + "\"";
            si.CreateNoWindow = true;
        }
        try
        {
            Process.Start(si);
        }
        catch (Exception e)
        {
            MessageBox.Show("Не получилось запустить ClipForge:\n" + e.Message, "ClipForge",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
        return 0;
    }

    // a Python next to the program (dir\python) or the one of Клиппер (..\Клиппер\python)
    static string FindPython(string dir)
    {
        string[] places =
        {
            Path.Combine(dir, "python"),
            Path.Combine(Path.GetDirectoryName(dir) ?? dir, "Клиппер", "python"),
        };
        foreach (string p in places)
        {
            string exe = Path.Combine(p, "pythonw.exe");
            if (File.Exists(exe))
                return exe;
        }
        return null;
    }

    static bool BringForward()
    {
        foreach (Process p in Process.GetProcessesByName("pythonw"))
        {
            try
            {
                IntPtr h = p.MainWindowHandle;
                if (h != IntPtr.Zero && p.MainWindowTitle == "ClipForge")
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
