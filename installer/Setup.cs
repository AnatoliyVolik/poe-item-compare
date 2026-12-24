using System;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: System.Reflection.AssemblyTitle("PoE Item Compare Setup")]

static class SetupProgram
{
    public const string AppName = "PoE Item Compare";
    public const string ExeName = "PoE Item Compare.exe";
    public const string MutexName = @"Local\PoEItemCompareTray";
    public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PoEItemCompare";
    public const string Disclaimer = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.";

    [STAThread]
    static int Main(string[] args)
    {
        bool silent = args.Any(a => a.Equals("/S", StringComparison.OrdinalIgnoreCase));
        string target = args.Where(a => a.StartsWith("/D=", StringComparison.OrdinalIgnoreCase))
            .Select(a => a.Substring(3)).FirstOrDefault();
        if (args.Any(a => a.Equals("/U", StringComparison.OrdinalIgnoreCase)) && target != null) return Update(target);
        if (silent)
        {
            try
            {
                string folder = target ?? Installer.DefaultFolder();
                Installer.CheckClosed();
                Installer.Install(Application.ExecutablePath, folder, delegate(int percent) { });
                Installer.Register(folder, false);
                return 0;
            }
            catch (Exception error)
            {
                WriteLog(error);
                return 1;
            }
        }
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new SetupForm());
        return 0;
    }

    static void WriteLog(Exception error)
    {
        try { File.WriteAllText(Path.Combine(Path.GetTempPath(), "PoEItemCompareSetup.log"), error.ToString()); }
        catch (IOException) { }
    }

    // Started by the running program: wait for it to close, replace the changed files and start it again.
    static int Update(string folder)
    {
        Lang.Load(Path.Combine(folder, "app", ".pob-user", "ui.json"));
        int result = 0;
        try
        {
            for (int tries = 0; Installer.IsRunning() && tries < 100; tries++) Thread.Sleep(200);
            Installer.CheckClosed();
            Installer.Install(Application.ExecutablePath, folder, delegate(int percent) { });
            Installer.Register(folder, false);
        }
        catch (Exception error)
        {
            WriteLog(error);
            MessageBox.Show(error.Message, AppName, MessageBoxButtons.OK, MessageBoxIcon.Error);
            result = 1;
        }
        string exe = Path.Combine(folder, ExeName);
        if (File.Exists(exe)) Process.Start(new ProcessStartInfo(exe) { WorkingDirectory = folder });
        return result;
    }
}

static class Installer
{
    public static string DefaultFolder()
    {
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(SetupProgram.UninstallKey))
        {
            string existing = key == null ? null : key.GetValue("InstallLocation") as string;
            if (!string.IsNullOrEmpty(existing)) return existing;
        }
        if (Directory.Exists(@"D:\ProgramFiles")) return @"D:\ProgramFiles\PoE Item Compare\App";
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", SetupProgram.AppName);
    }

    public static bool IsRunning()
    {
        Mutex mutex;
        if (!Mutex.TryOpenExisting(SetupProgram.MutexName, out mutex)) return false;
        mutex.Dispose();
        return true;
    }

    public static void CheckClosed()
    {
        if (IsRunning()) throw new InvalidOperationException(Lang.T("Спочатку закрий програму через значок у треї.", "Close the program from its tray icon first.", "Сначала закрой программу через значок в трее."));
    }

    public static void Install(string package, string folder, Action<int> progress)
    {
        string dest = Path.GetFullPath(folder).TrimEnd('\\');
        if (Path.GetPathRoot(dest).TrimEnd('\\') == dest) throw new InvalidOperationException(Lang.T("Вибери папку, а не корінь диска.", "Choose a folder, not the root of a drive.", "Выбери папку, а не корень диска."));
        string marker = Path.Combine(dest, SetupProgram.ExeName);
        if (Directory.Exists(dest) && !File.Exists(marker) && Directory.EnumerateFileSystemEntries(dest).Any())
            throw new InvalidOperationException(Lang.T("Ця папка вже містить інші файли. Вибери порожню або нову папку.", "This folder already has other files. Choose an empty or a new folder.", "В этой папке уже есть другие файлы. Выбери пустую или новую папку."));
        string prefix = dest + Path.DirectorySeparatorChar;
        using (FileStream self = new FileStream(package, FileMode.Open, FileAccess.Read, FileShare.Read))
        using (ZipArchive archive = new ZipArchive(self, ZipArchiveMode.Read))
        {
            Components components = new Components(ReadText(archive, Components.FileName));
            Components installed = new Components(Components.Read(dest));
            if (!components.Fits(installed))
                throw new InvalidOperationException(Lang.T("Це мале оновлення не підходить до встановленої версії. Завантаж повний інсталятор: ",
                    "This small update does not fit the installed version. Download the full installer: ",
                    "Это малое обновление не подходит к установленной версии. Скачай полный установщик: ") + AppInfo.ReleasesUrl);
            Directory.CreateDirectory(dest);
            // Written back last, so an interrupted installation is never taken for a complete one.
            File.Delete(Path.Combine(dest, Components.FileName));
            if (File.Exists(marker))
            {
                if (archive.Entries.Any(e => e.FullName.StartsWith("runtime/"))) DeleteIfExists(Path.Combine(dest, "runtime"));
                DeleteIfExists(Path.Combine(dest, "app", "src"));
            }
            long total = Math.Max(1, archive.Entries.Sum(e => e.Length));
            long done = 0;
            int shown = -1;
            foreach (ZipArchiveEntry entry in archive.Entries)
            {
                string path = Path.GetFullPath(Path.Combine(dest, entry.FullName.Replace('/', '\\')));
                if (!path.StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException(Lang.T("Пошкоджений інсталятор.", "The installer is damaged.", "Установщик повреждён."));
                if (entry.Name.Length == 0 || entry.FullName == Components.FileName) continue;
                if (IsTreeStub(entry) && File.Exists(path) && new FileInfo(path).Length > 10 * entry.Length) continue;
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                using (Stream input = entry.Open())
                using (FileStream output = new FileStream(path, FileMode.Create, FileAccess.Write))
                    input.CopyTo(output);
                done += entry.Length;
                int percent = (int)(done * 100 / total);
                if (percent != shown) { shown = percent; progress(percent); }
            }
            File.WriteAllText(Path.Combine(dest, Components.FileName), components.After(installed));
        }
    }

    // The small script that downloads an old passive tree must not replace a tree that is already there.
    static bool IsTreeStub(ZipArchiveEntry entry)
    {
        return entry.Length < 20000 && entry.FullName.Contains("/TreeData/") && entry.Name == "tree.lua";
    }

    static string ReadText(ZipArchive archive, string name)
    {
        ZipArchiveEntry entry = archive.GetEntry(name);
        if (entry == null) throw new InvalidDataException(Lang.T("Пошкоджений інсталятор.", "The installer is damaged.", "Установщик повреждён."));
        using (StreamReader reader = new StreamReader(entry.Open())) return reader.ReadToEnd();
    }

    static void DeleteIfExists(string path)
    {
        if (Directory.Exists(path)) Directory.Delete(path, true);
    }

    public static void Register(string folder, bool desktop)
    {
        string dest = Path.GetFullPath(folder).TrimEnd('\\');
        string exe = Path.Combine(dest, SetupProgram.ExeName);
        CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), SetupProgram.AppName + ".lnk"), exe, dest);
        if (desktop)
            CreateShortcut(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), SetupProgram.AppName + ".lnk"), exe, dest);
        using (RegistryKey key = Registry.CurrentUser.CreateSubKey(SetupProgram.UninstallKey))
        {
            key.SetValue("DisplayName", SetupProgram.AppName);
            key.SetValue("DisplayVersion", AppInfo.Version);
            key.SetValue("DisplayIcon", exe);
            key.SetValue("InstallLocation", dest);
            key.SetValue("UninstallString", "\"" + exe + "\" --uninstall");
            key.SetValue("NoModify", 1, RegistryValueKind.DWord);
            key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
        }
        SHChangeNotify(0x08000000, 0, IntPtr.Zero, IntPtr.Zero);  // Explorer rereads icons, so an update shows the new logo.
    }

    [System.Runtime.InteropServices.DllImport("shell32.dll")]
    static extern void SHChangeNotify(int change, uint flags, IntPtr first, IntPtr second);

    static void CreateShortcut(string link, string target, string workDir)
    {
        dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell"));
        dynamic shortcut = shell.CreateShortcut(link);
        shortcut.TargetPath = target;
        shortcut.WorkingDirectory = workDir;
        shortcut.IconLocation = target + ",0";
        shortcut.Description = SetupProgram.AppName;
        shortcut.Save();
    }
}

sealed class SetupForm : Form
{
    readonly TextBox folder = new TextBox();
    readonly Button browse = new Button();
    readonly CheckBox desktop = new CheckBox();
    readonly CheckBox launch = new CheckBox();
    readonly ProgressBar bar = new ProgressBar();
    readonly Label state = new Label();
    readonly Button install = new Button();
    readonly Button close = new Button();
    bool working;

    public SetupForm()
    {
        Text = Lang.T("Встановлення ", "Install ", "Установка ") + SetupProgram.AppName;
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleDimensions = new SizeF(96F, 96F);
        AutoScaleMode = AutoScaleMode.Dpi;
        ClientSize = new Size(560, 330);
        Font = new Font("Segoe UI", 9F);

        Label title = new Label { Text = SetupProgram.AppName, Font = new Font("Segoe UI", 15F, FontStyle.Bold), Location = new Point(18, 14), AutoSize = true };
        Label about = new Label { Text = Lang.T("Порівняння предметів Path of Exile 1 і 2. Python і Path of Building уже всередині, окремо нічого встановлювати не треба.", "Item comparison for Path of Exile 1 and 2. Python and Path of Building are inside, nothing else is needed.", "Сравнение предметов Path of Exile 1 и 2. Python и Path of Building уже внутри, отдельно ничего устанавливать не нужно."), Location = new Point(20, 52), Size = new Size(520, 38) };
        Label where = new Label { Text = Lang.T("Папка встановлення:", "Install folder:", "Папка установки:"), Location = new Point(20, 96), AutoSize = true };
        folder.Location = new Point(20, 118);
        folder.Size = new Size(430, 24);
        folder.Text = Installer.DefaultFolder();
        browse.Text = Lang.T("Огляд...", "Browse...", "Обзор...");
        browse.Location = new Point(458, 116);
        browse.Size = new Size(82, 28);
        browse.Click += delegate { ChooseFolder(); };
        desktop.Text = Lang.T("Створити ярлик на робочому столі", "Create a desktop shortcut", "Создать ярлык на рабочем столе");
        desktop.Checked = true;
        desktop.Location = new Point(20, 152);
        desktop.AutoSize = true;
        launch.Text = Lang.T("Запустити після встановлення", "Start after installing", "Запустить после установки");
        launch.Checked = true;
        launch.Location = new Point(20, 176);
        launch.AutoSize = true;
        bar.Location = new Point(20, 208);
        bar.Size = new Size(520, 18);
        state.Location = new Point(20, 230);
        state.Size = new Size(520, 20);
        Label legal = new Label { Text = SetupProgram.Disclaimer, ForeColor = SystemColors.GrayText, Location = new Point(20, 254), Size = new Size(520, 20) };
        install.Text = Lang.T("Встановити", "Install", "Установить");
        install.Location = new Point(344, 284);
        install.Size = new Size(104, 32);
        install.Click += delegate { StartInstall(); };
        close.Text = Lang.T("Закрити", "Close", "Закрыть");
        close.Location = new Point(456, 284);
        close.Size = new Size(84, 32);
        close.Click += delegate { Close(); };
        AcceptButton = install;
        Controls.AddRange(new Control[] { title, about, where, folder, browse, desktop, launch, bar, state, legal, install, close });
        FormClosing += delegate(object s, FormClosingEventArgs e) { if (working) e.Cancel = true; };
    }

    void ChooseFolder()
    {
        using (FolderBrowserDialog dialog = new FolderBrowserDialog())
        {
            dialog.Description = Lang.T("Вибери батьківську папку. Усередині буде створено папку ", "Choose the parent folder. Inside it this folder will be created: ", "Выбери родительскую папку. Внутри будет создана папка ") + SetupProgram.AppName + ".";
            if (dialog.ShowDialog(this) == DialogResult.OK)
                folder.Text = Path.Combine(dialog.SelectedPath, SetupProgram.AppName);
        }
    }

    void SetBusy(bool busy)
    {
        working = busy;
        folder.Enabled = browse.Enabled = desktop.Enabled = launch.Enabled = install.Enabled = close.Enabled = !busy;
    }

    void StartInstall()
    {
        string dest = folder.Text.Trim();
        bool addDesktop = desktop.Checked;
        bool runAfter = launch.Checked;
        SetBusy(true);
        state.Text = Lang.T("Встановлення...", "Installing...", "Установка...");
        Thread thread = new Thread(delegate()
        {
            try
            {
                Installer.CheckClosed();
                Installer.Install(Application.ExecutablePath, dest, delegate(int percent)
                {
                    BeginInvoke((MethodInvoker)delegate { bar.Value = percent; state.Text = Lang.T("Встановлення: ", "Installing: ", "Установка: ") + percent + "%"; });
                });
                Installer.Register(dest, addDesktop);
                BeginInvoke((MethodInvoker)delegate { Finish(dest, runAfter); });
            }
            catch (Exception error)
            {
                BeginInvoke((MethodInvoker)delegate
                {
                    SetBusy(false);
                    state.Text = Lang.T("Не встановлено.", "Not installed.", "Не установлено.");
                    MessageBox.Show(this, error.Message, SetupProgram.AppName, MessageBoxButtons.OK, MessageBoxIcon.Error);
                });
            }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.IsBackground = true;
        thread.Start();
    }

    void Finish(string dest, bool runAfter)
    {
        SetBusy(false);
        bar.Value = 100;
        state.Text = Lang.T("Готово.", "Done.", "Готово.");
        install.Enabled = false;
        if (runAfter)
        {
            string exe = Path.Combine(Path.GetFullPath(dest), SetupProgram.ExeName);
            ProcessStartInfo info = new ProcessStartInfo(exe);
            info.WorkingDirectory = Path.GetDirectoryName(exe);
            Process.Start(info);
            Close();
        }
    }
}
