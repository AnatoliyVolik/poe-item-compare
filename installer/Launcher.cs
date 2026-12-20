using System;
using System.Diagnostics;
using System.Drawing;
using System.Net;
using System.Text.RegularExpressions;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

static class Program
{
    public const string AppName = "PoE Item Compare";
    public const string MutexName = @"Local\PoEItemCompareTray";
    public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PoEItemCompare";
    public const string Disclaimer = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.";

    public static string BaseDir { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\'); } }

    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool uninstall = args.Length > 0 && args[0] == "--uninstall";
        bool quiet = args.Length > 1 && args[1] == "--yes";
        bool created;
        using (Mutex mutex = new Mutex(true, MutexName, out created))
        {
            if (!created)
            {
                if (!quiet)
                {
                    MessageBox.Show(uninstall
                        ? "Спочатку закрий програму через значок у треї."
                        : "Програма вже працює. Її значок є в треї біля годинника.", AppName);
                }
                return 1;
            }
            if (uninstall) return Uninstaller.Run(quiet);
            Application.Run(new Tray());
            GC.KeepAlive(mutex);
        }
        return 0;
    }
}

sealed class Tray : ApplicationContext
{
    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    readonly NotifyIcon icon = new NotifyIcon();
    readonly Control ui = new Control();
    readonly ToolStripMenuItem status = new ToolStripMenuItem("Запуск...");
    readonly string appDir = Path.Combine(Program.BaseDir, "app");
    readonly string python = Path.Combine(Program.BaseDir, "runtime", "python.exe");
    readonly string logPath = Path.Combine(Program.BaseDir, "overlay.log");
    readonly string gamePath = Path.Combine(Program.BaseDir, "game.txt");
    readonly ToolStripMenuItem updateItem = new ToolStripMenuItem("Доступне оновлення");
    bool balloonOpensReleases;
    readonly ToolStripMenuItem poe1Item = new ToolStripMenuItem("PoE 1");
    readonly ToolStripMenuItem poe2Item = new ToolStripMenuItem("PoE 2");
    string game = "poe1";
    readonly object logLock = new object();
    Process process;
    StreamWriter log;
    string lastLine = "";
    bool stopping;
    bool openedPob;

    string GameName { get { return game == "poe2" ? "PoE 2" : "PoE 1"; } }

    string PobExe
    {
        get
        {
            return game == "poe2"
                ? Path.Combine(appDir, "vendor", "pob2", "Path of Building-PoE2.exe")
                : Path.Combine(appDir, "vendor", "pob", "Path of Building.exe");
        }
    }

    bool HasPob(string key)
    {
        return File.Exists(Path.Combine(appDir, "vendor", key == "poe2" ? "pob2" : "pob", "lua51.dll"));
    }

    public Tray()
    {
        IntPtr handle = ui.Handle;
        GC.KeepAlive(handle);
        status.Enabled = false;
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add(status);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Спорядження", null, delegate { SendToOverlay("open_gear"); });
        menu.Items.Add("Ціни", null, delegate { SendToOverlay("open_prices"); });
        menu.Items.Add("Оцінка речі", null, delegate { SendToOverlay("open_trade"); });
        menu.Items.Add("Налаштування", null, delegate { SendToOverlay("open_settings"); });
        menu.Items.Add(new ToolStripSeparator());
        ToolStripMenuItem games = new ToolStripMenuItem("Гра");
        poe1Item.Click += delegate { SwitchGame("poe1", false); };
        poe2Item.Click += delegate { SwitchGame("poe2", false); };
        games.DropDownItems.Add(poe1Item);
        games.DropDownItems.Add(poe2Item);
        menu.Items.Add(games);
        menu.Items.Add("Відкрити Path of Building", null, delegate { OpenPob(); });
        menu.Items.Add("Перезапустити оверлей", null, delegate { StartOverlay(); });
        menu.Items.Add("Журнал", null, delegate { OpenLog(); });
        menu.Items.Add(new ToolStripSeparator());
        updateItem.Visible = false;
        updateItem.Click += delegate { OpenReleases(); };
        menu.Items.Add(updateItem);
        menu.Items.Add("Перевірити оновлення", null, delegate { CheckForUpdate(true); });
        menu.Items.Add("Про програму", null, delegate { ShowAbout(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Вихід", null, delegate { Quit(); });
        DarkMenu.Apply(menu);
        icon.ContextMenuStrip = menu;
        icon.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        icon.Text = Program.AppName;
        icon.Visible = true;
        icon.DoubleClick += delegate { SendToOverlay("open_gear"); };
        icon.BalloonTipClicked += delegate { if (balloonOpensReleases) OpenReleases(); };
        try
        {
            string saved = File.Exists(gamePath) ? File.ReadAllText(gamePath).Trim() : "";
            if ((saved == "poe1" || saved == "poe2") && HasPob(saved)) game = saved;
        }
        catch (IOException) { }
        StartOverlay();
        CheckForUpdate(false);
    }

    // One request to the public GitHub Releases API per launch (or menu click).
    // Nothing is downloaded or installed automatically.
    void CheckForUpdate(bool manual)
    {
        Thread worker = new Thread(delegate()
        {
            string tag = null, error = null;
            try { tag = LatestReleaseTag(); }
            catch (WebException exception) { error = exception.Message; }
            catch (IOException exception) { error = exception.Message; }
            try { ui.BeginInvoke((MethodInvoker)delegate { ShowUpdateResult(tag, error, manual); }); }
            catch (InvalidOperationException) { }
        });
        worker.IsBackground = true;
        worker.Start();
    }

    static string LatestReleaseTag()
    {
        ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
        HttpWebRequest request = (HttpWebRequest)WebRequest.Create("https://api.github.com/repos/" + AppInfo.Repo + "/releases/latest");
        request.UserAgent = "PoE-Item-Compare/" + AppInfo.Version;
        request.Accept = "application/vnd.github+json";
        request.Timeout = 10000;
        request.ReadWriteTimeout = 10000;
        try
        {
            using (WebResponse response = request.GetResponse())
            using (StreamReader reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            {
                Match match = Regex.Match(reader.ReadToEnd(), "\"tag_name\"\\s*:\\s*\"([^\"]+)\"");
                return match.Success ? match.Groups[1].Value : null;
            }
        }
        catch (WebException exception)
        {
            HttpWebResponse response = exception.Response as HttpWebResponse;
            if (response != null && response.StatusCode == HttpStatusCode.NotFound) return null;
            throw;
        }
    }

    static Version ParseVersion(string tag)
    {
        Match match = Regex.Match(tag ?? "", "(\\d+(?:\\.\\d+){1,3})");
        Version version;
        return match.Success && Version.TryParse(match.Groups[1].Value, out version) ? version : null;
    }

    void ShowUpdateResult(string tag, string error, bool manual)
    {
        Version latest = ParseVersion(tag);
        if (latest != null && latest > new Version(AppInfo.Version))
        {
            updateItem.Text = "Доступна версія " + latest + ": завантажити";
            updateItem.Visible = true;
            Balloon("Доступна нова версія " + latest + " (у тебе " + AppInfo.Version + "). Клацни, щоб відкрити сторінку завантаження.", ToolTipIcon.Info);
            balloonOpensReleases = true;
        }
        else if (manual)
        {
            Balloon(error != null ? "Не вдалося перевірити оновлення: " + error : "У тебе остання версія (" + AppInfo.Version + ").",
                error != null ? ToolTipIcon.Warning : ToolTipIcon.Info);
        }
    }

    void OpenReleases()
    {
        try { Process.Start(AppInfo.ReleasesUrl + "/latest"); }
        catch (System.ComponentModel.Win32Exception) { }
    }

    void SetStatus(string text)
    {
        status.Text = text;
        icon.Text = (Program.AppName + ": " + text).Substring(0, Math.Min(63, (Program.AppName + ": " + text).Length));
    }

    void Balloon(string text, ToolTipIcon kind)
    {
        balloonOpensReleases = false;
        icon.ShowBalloonTip(5000, Program.AppName, text, kind);
    }

    void StopOverlay()
    {
        stopping = true;
        Process old = process;
        process = null;
        if (old != null)
        {
            try { if (!old.HasExited) { old.Kill(); old.WaitForExit(2000); } }
            catch (InvalidOperationException) { }
            catch (System.ComponentModel.Win32Exception) { }
        }
        lock (logLock)
        {
            if (log != null) { log.Dispose(); log = null; }
        }
    }

    void SwitchGame(string key, bool automatic)
    {
        if (!HasPob(key))
        {
            if (!automatic) Balloon("Path of Building для цієї гри не встановлено.", ToolTipIcon.Warning);
            return;
        }
        if (key == game && process != null) return;
        game = key;
        openedPob = false;
        try { File.WriteAllText(gamePath, game); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        if (automatic) Balloon("Перемикаюся на " + GameName + "...", ToolTipIcon.Info);
        StartOverlay();
    }

    void StartOverlay()
    {
        StopOverlay();
        stopping = false;
        poe1Item.Checked = game == "poe1";
        poe2Item.Checked = game == "poe2";
        SetStatus(GameName + ": запуск...");
        try
        {
            lock (logLock)
            {
                log = new StreamWriter(logPath, false, new UTF8Encoding(false));
                log.AutoFlush = true;
            }
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = python;
            info.Arguments = "-I -X utf8 \"" + Path.Combine(appDir, "src", "overlay.py") + "\" --game " + game + " --parent-pid "
                + Process.GetCurrentProcess().Id;
            info.WorkingDirectory = appDir;
            info.UseShellExecute = false;
            info.CreateNoWindow = true;
            info.RedirectStandardInput = true;
            info.RedirectStandardOutput = true;
            info.RedirectStandardError = true;
            info.StandardOutputEncoding = Encoding.UTF8;
            info.StandardErrorEncoding = Encoding.UTF8;
            info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            Process started = new Process();
            started.StartInfo = info;
            started.EnableRaisingEvents = true;
            started.OutputDataReceived += delegate(object s, DataReceivedEventArgs e) { OnLine(e.Data); };
            started.ErrorDataReceived += delegate(object s, DataReceivedEventArgs e) { OnLine(e.Data); };
            started.Exited += delegate { ui.BeginInvoke((MethodInvoker)delegate { OnExited(started); }); };
            started.Start();
            process = started;
            started.BeginOutputReadLine();
            started.BeginErrorReadLine();
        }
        catch (Exception error)
        {
            SetStatus("Помилка запуску");
            Balloon("Не вдалося запустити оверлей: " + error.Message, ToolTipIcon.Error);
        }
    }

    void OnLine(string line)
    {
        if (line == null) return;
        lock (logLock)
        {
            if (log != null) log.WriteLine(line);
        }
        ui.BeginInvoke((MethodInvoker)delegate { HandleLine(line); });
    }

    void HandleLine(string line)
    {
        lastLine = line;
        if (line.StartsWith("Готово"))
        {
            SetStatus(GameName + ": працює");
            int hint = line.IndexOf("Наведи курсор");
            Balloon(GameName + " готово. " + (hint < 0 ? "" : line.Substring(hint)), ToolTipIcon.Info);
        }
        else if (line.StartsWith("SWITCH_GAME "))
        {
            SwitchGame(line.Substring("SWITCH_GAME ".Length).Trim(), true);
        }
        else if (line == "NEED_BUILD")
        {
            SetStatus(GameName + ": немає білду");
            Balloon("Імпортуй персонажа " + GameName + " в Path of Building і натисни Save.", ToolTipIcon.Info);
            if (!openedPob) { openedPob = true; OpenPob(); }
        }
        else if (line.StartsWith("KEYS_BUSY "))
        {
            Balloon("Клавішу " + line.Substring("KEYS_BUSY ".Length) + " зайняла інша програма. Вибери іншу: меню «Налаштування».", ToolTipIcon.Warning);
        }
        else if (line == "OPEN_POB")
        {
            OpenPob();
        }
        else if (line.StartsWith("Білд оновлено"))
        {
            SetStatus(GameName + ": працює");
        }
    }

    void OnExited(Process finished)
    {
        if (stopping || finished != process) return;
        process = null;
        SetStatus("Зупинено");
        Balloon("Оверлей зупинився. " + lastLine, ToolTipIcon.Warning);
    }

    void SendToOverlay(string command)
    {
        try
        {
            if (process != null && !process.HasExited)
            {
                process.StandardInput.WriteLine(command);
                process.StandardInput.Flush();
                return;
            }
        }
        catch (IOException) { }
        catch (InvalidOperationException) { }
        Balloon("Оверлей не працює. Натисни «Перезапустити оверлей».", ToolTipIcon.Warning);
    }

    void OpenPob()
    {
        try
        {
            foreach (Process running in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(PobExe)))
            {
                try
                {
                    if (string.Equals(running.MainModule.FileName, PobExe, StringComparison.OrdinalIgnoreCase))
                    {
                        SetForegroundWindow(running.MainWindowHandle);
                        return;
                    }
                }
                catch (System.ComponentModel.Win32Exception) { }
                catch (InvalidOperationException) { }
            }
            ProcessStartInfo info = new ProcessStartInfo(PobExe);
            info.WorkingDirectory = Path.GetDirectoryName(PobExe);
            Process.Start(info);
        }
        catch (Exception error)
        {
            Balloon("Не вдалося відкрити Path of Building: " + error.Message, ToolTipIcon.Error);
        }
    }

    void OpenLog()
    {
        if (File.Exists(logPath)) Process.Start("notepad.exe", "\"" + logPath + "\"");
    }

    void ShowAbout()
    {
        MessageBox.Show(
            "Порівняння предметів Path of Exile 1 і Path of Exile 2 через Path of Building.\n" +
            "Програма сама перемикається на гру, вікно якої активне.\n" +
            "Гра може бути англійською або російською. Російський текст перекладається словниками " +
            "Awakened PoE Trade та Exiled Exchange 2 (ліцензія MIT).\n\n" +
            "Клавіші, якщо їх не змінено в налаштуваннях:\nF8: коротка картка\nF9: детальна картка\nF10: додати вдягнуту річ у «Спорядження»\nF7: ціни предметів на екрані і найдорожчий з них\nF6: ціна речі або пошук схожих на торговому сайті у твоєму браузері\n\n" +
            "Клавіші діють лише в активному вікні гри. Одне натискання: один Ctrl+C і одне читання буфера. " +
            "Клавіша цін ще раз читає текст з вікна гри засобами Windows; знімок не зберігається і нікуди не надсилається. " +
            "Лог Client.txt читається лише для нагадування про застарілі дані.\n\n" +
            "Версія " + AppInfo.Version + ". При запуску програма один раз питає api.github.com, чи є новіша версія; " +
            "оновлень сама не ставить. Ціни з poe.ninja оновлюються через сховище програми на GitHub.\n" + AppInfo.ReleasesUrl + "\n\n" + Program.Disclaimer,
            Program.AppName);
    }

    void Quit()
    {
        StopOverlay();
        icon.Visible = false;
        icon.Dispose();
        ExitThread();
    }
}

// The tray menu in the colours of the main window.
sealed class DarkMenu : ProfessionalColorTable
{
    static readonly Color Back = Color.FromArgb(26, 23, 20), Hover = Color.FromArgb(61, 53, 43), Line = Color.FromArgb(61, 53, 43);
    static readonly Color Text = Color.FromArgb(236, 228, 214), Muted = Color.FromArgb(168, 156, 138);

    public override Color ToolStripDropDownBackground { get { return Back; } }
    public override Color ImageMarginGradientBegin { get { return Back; } }
    public override Color ImageMarginGradientMiddle { get { return Back; } }
    public override Color ImageMarginGradientEnd { get { return Back; } }
    public override Color MenuBorder { get { return Line; } }
    public override Color MenuItemBorder { get { return Hover; } }
    public override Color MenuItemSelected { get { return Hover; } }
    public override Color SeparatorDark { get { return Line; } }
    public override Color SeparatorLight { get { return Back; } }
    public override Color CheckBackground { get { return Color.FromArgb(211, 174, 98); } }
    public override Color CheckSelectedBackground { get { return Color.FromArgb(230, 196, 125); } }
    public override Color CheckPressedBackground { get { return Color.FromArgb(230, 196, 125); } }
    public override Color ButtonSelectedBorder { get { return Line; } }

    sealed class Renderer : ToolStripProfessionalRenderer
    {
        public Renderer() : base(new DarkMenu()) { RoundedEdges = false; }

        protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
        {
            e.TextColor = e.Item.Enabled ? Text : Muted;
            if (e.Item.Enabled) { base.OnRenderItemText(e); return; }
            // The base class always draws disabled text in system grey.
            TextRenderer.DrawText(e.Graphics, e.Text, e.TextFont, e.TextRectangle, Muted, e.TextFormat);
        }

        protected override void OnRenderArrow(ToolStripArrowRenderEventArgs e)
        {
            e.ArrowColor = Text;
            base.OnRenderArrow(e);
        }
    }

    public static void Apply(ContextMenuStrip menu)
    {
        menu.Renderer = new Renderer();
    }
}

static class Uninstaller
{
    public static int Run(bool quiet)
    {
        string baseDir = Program.BaseDir;
        if (!quiet)
        {
            DialogResult answer = MessageBox.Show(
                "Видалити " + Program.AppName + " з папки\n" + baseDir + "?\n\n" +
                "Разом із програмою буде видалено збережені в ній білди та вхід Path of Building. Це не можна скасувати.",
                Program.AppName, MessageBoxButtons.YesNo, MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2);
            if (answer != DialogResult.Yes) return 0;
        }
        try
        {
            RemoveRegistration(baseDir);
            string app = Path.Combine(baseDir, "app");
            string runtime = Path.Combine(baseDir, "runtime");
            if (Directory.Exists(app)) Directory.Delete(app, true);
            if (Directory.Exists(runtime)) Directory.Delete(runtime, true);
            foreach (string file in new[] { "overlay.log", "game.txt" })
            {
                string path = Path.Combine(baseDir, file);
                if (File.Exists(path)) File.Delete(path);
            }
        }
        catch (Exception error)
        {
            if (!quiet) MessageBox.Show("Не вдалося видалити всі файли. Закрий Path of Building і спробуй ще раз.\n\n" + error.Message, Program.AppName);
            return 1;
        }
        ProcessStartInfo cleanup = new ProcessStartInfo("cmd.exe",
            "/c ping -n 3 127.0.0.1 >nul & del /f /q \"" + Application.ExecutablePath + "\" & rmdir \"" + baseDir + "\"");
        cleanup.CreateNoWindow = true;
        cleanup.UseShellExecute = false;
        Process.Start(cleanup);
        return 0;
    }

    static void RemoveRegistration(string baseDir)
    {
        using (RegistryKey key = Registry.CurrentUser.OpenSubKey(Program.UninstallKey))
        {
            if (key == null) return;
            string location = key.GetValue("InstallLocation") as string;
            if (!string.Equals(location, baseDir, StringComparison.OrdinalIgnoreCase)) return;
        }
        Registry.CurrentUser.DeleteSubKeyTree(Program.UninstallKey, false);
        string name = Program.AppName + ".lnk";
        foreach (Environment.SpecialFolder folder in new[] { Environment.SpecialFolder.DesktopDirectory, Environment.SpecialFolder.Programs })
        {
            string link = Path.Combine(Environment.GetFolderPath(folder), name);
            if (File.Exists(link)) File.Delete(link);
        }
    }
}
