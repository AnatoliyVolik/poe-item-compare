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

[assembly: System.Reflection.AssemblyTitle("PoE Item Compare")]

static class Program
{
    public const string AppName = "PoE Item Compare";
    public const string MutexName = @"Local\PoEItemCompareTray";
    public const string ShowEvent = @"Local\PoEItemCompareShow";
    public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PoEItemCompare";
    public const string Disclaimer = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.";

    public static string BaseDir { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\'); } }

    public static string SettingsPath { get { return Path.Combine(BaseDir, "app", ".pob-user", "ui.json"); } }

    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int processId);

    [STAThread]
    static int Main(string[] args)
    {
        Lang.Load(SettingsPath);
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        bool uninstall = args.Length > 0 && args[0] == "--uninstall";
        bool quiet = args.Length > 1 && args[1] == "--yes";
        bool created;
        using (Mutex mutex = new Mutex(true, MutexName, out created))
        {
            if (!created)
            {
                if (uninstall)
                {
                    if (!quiet) MessageBox.Show(Lang.T("Спочатку закрий програму.", "Close the program first.", "Сначала закрой программу."), AppName);
                    return 1;
                }
                // Already running: show its window instead of starting a second copy.
                EventWaitHandle show;
                if (EventWaitHandle.TryOpenExisting(ShowEvent, out show))
                {
                    AllowSetForegroundWindow(-1);
                    show.Set();
                    show.Dispose();
                }
                return 0;
            }
            if (uninstall) return Uninstaller.Run(quiet);
            Application.Run(new Host());
            GC.KeepAlive(mutex);
        }
        return 0;
    }
}

// Starts the overlay process, which has the main window, and keeps the program up to date. Its tray icon has the same functions as the window.
sealed class Host : ApplicationContext
{
    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int processId);

    [DllImport("user32.dll")]
    static extern bool SetForegroundWindow(IntPtr hWnd);

    readonly NotifyIcon icon = new NotifyIcon();
    readonly ToolStripMenuItem status = new ToolStripMenuItem();
    readonly ToolStripMenuItem poe1Item = new ToolStripMenuItem("PoE 1");
    readonly ToolStripMenuItem poe2Item = new ToolStripMenuItem("PoE 2");
    const int ClosedByPlayer = 10;  // The same number is in overlay.py.

    readonly Control ui = new Control();
    readonly EventWaitHandle show = new EventWaitHandle(false, EventResetMode.AutoReset, Program.ShowEvent);
    readonly string appDir = Path.Combine(Program.BaseDir, "app");
    readonly string overlay = Path.Combine(Program.BaseDir, "app", "PoE Item Compare Overlay.exe");
    readonly string logPath = Path.Combine(Program.BaseDir, "overlay.log");
    readonly string gamePath = Path.Combine(Program.BaseDir, "game.txt");
    readonly string updateDir = Path.Combine(Program.BaseDir, "update");
    UpdateForm window;
    UpdateOffer offer;
    bool downloading;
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

    public Host()
    {
        IntPtr handle = ui.Handle;
        GC.KeepAlive(handle);
        status.Enabled = false;
        poe1Item.Click += delegate { SwitchGame("poe1", false); };
        poe2Item.Click += delegate { SwitchGame("poe2", false); };
        BuildMenu();
        icon.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        icon.Text = Program.AppName;
        icon.Visible = true;
        icon.MouseClick += delegate(object s, MouseEventArgs e) { if (e.Button == MouseButtons.Left) ShowWindow(); };
        ThreadPool.RegisterWaitForSingleObject(show, delegate { OnUi(ShowWindow); }, null, Timeout.Infinite, false);
        try
        {
            string saved = File.Exists(gamePath) ? File.ReadAllText(gamePath).Trim() : "";
            if ((saved == "poe1" || saved == "poe2") && HasPob(saved)) game = saved;
            else if (!HasPob(game)) game = "poe2";
        }
        catch (IOException) { }
        DeleteOldUpdate();
        StartOverlay("gear");
        CheckForUpdate(false);
    }

    void BuildMenu()
    {
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add(Lang.T("Відкрити вікно", "Open the window", "Открыть окно"), null, delegate { ShowWindow(); });
        menu.Items.Add(status);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Lang.T("Спорядження", "Gear", "Снаряжение"), null, delegate { OpenTab("gear"); });
        menu.Items.Add(Lang.T("Ціни", "Prices", "Цены"), null, delegate { OpenTab("prices"); });
        menu.Items.Add(Lang.T("Оцінка речі", "Price check", "Оценка вещи"), null, delegate { OpenTab("trade"); });
        menu.Items.Add(Lang.T("Налаштування", "Settings", "Настройки"), null, delegate { OpenTab("settings"); });
        menu.Items.Add(new ToolStripSeparator());
        ToolStripMenuItem games = new ToolStripMenuItem(Lang.T("Гра", "Game", "Игра"));
        games.DropDownItems.Add(poe1Item);
        games.DropDownItems.Add(poe2Item);
        menu.Items.Add(games);
        menu.Items.Add(Lang.T("Відкрити Path of Building", "Open Path of Building", "Открыть Path of Building"), null, delegate { OpenPob(); });
        menu.Items.Add(Lang.T("Перезапустити", "Restart", "Перезапустить"), null, delegate { StartOverlay("gear"); });
        menu.Items.Add(Lang.T("Журнал", "Log", "Журнал"), null, delegate { OpenLog(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Lang.T("Перевірити оновлення", "Check for updates", "Проверить обновления"), null, delegate { CheckForUpdate(true); });
        menu.Items.Add(Lang.T("Про програму", "About", "О программе"), null, delegate { ShowAbout(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Lang.T("Вихід", "Exit", "Выход"), null, delegate { Quit(); });
        DarkMenu.Apply(menu);
        icon.ContextMenuStrip = menu;
    }

    // One look at the latest release on GitHub per launch (or click in the settings).
    // An update is downloaded and installed only after the user clicks it.
    void CheckForUpdate(bool manual)
    {
        string installed = "";
        try { installed = Components.Read(Program.BaseDir); }
        catch (IOException) { }
        Thread worker = new Thread(delegate()
        {
            UpdateOffer found = null;
            string error = null;
            try { found = Updater.Check(installed); }
            catch (WebException exception) { error = exception.Message; }
            catch (IOException exception) { error = exception.Message; }
            catch (ArgumentException exception) { error = exception.Message; }
            OnUi(delegate { ShowUpdateResult(found, error, manual); });
        });
        worker.IsBackground = true;
        worker.Start();
    }

    void OnUi(MethodInvoker action)
    {
        try { ui.BeginInvoke(action); }
        catch (InvalidOperationException) { }
    }

    void ShowUpdateResult(UpdateOffer found, string error, bool manual)
    {
        if (downloading) { if (manual) ShowUpdateWindow(); return; }
        if (found != null && found.Latest != null && found.Latest > new Version(AppInfo.Version))
        {
            offer = found;
            Say(string.Format(Lang.T("Доступна версія {0}. Оновити можна в налаштуваннях: «Перевірити оновлення».",
                "Version {0} is available. To update, choose \"Check for updates\" in the settings.",
                "Доступна версия {0}. Обновить можно в настройках: «Проверить обновления»."), found.Latest));
            if (window == null) window = new UpdateForm(StartUpdate);
            window.Offer(found);
            ShowUpdateWindow();
        }
        else if (manual)
        {
            Message(error != null
                ? Lang.T("Не вдалося перевірити оновлення: ", "Could not check for updates: ", "Не удалось проверить обновления: ") + error
                : Lang.T("У тебе остання версія", "You have the latest version", "У тебя последняя версия") + " (" + AppInfo.Version + ").",
                MessageBoxButtons.OK, error != null ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
        }
    }

    void StartUpdate()
    {
        if (offer == null || downloading) return;
        if (offer.Url == null)
        {
            OpenReleases();
            if (window != null) window.Hide();
            return;
        }
        downloading = true;
        if (window != null) window.Progress(0);
        string path = Path.Combine(updateDir, Updater.PackageName);
        Thread worker = new Thread(delegate()
        {
            string error = null;
            try
            {
                Updater.Download(offer, path, delegate(int percent)
                {
                    OnUi(delegate { window.Progress(percent); });
                });
            }
            catch (Exception exception) { error = exception.Message; }
            OnUi(delegate { FinishUpdate(path, error); });
        });
        worker.IsBackground = true;
        worker.Start();
    }

    void FinishUpdate(string path, string error)
    {
        if (error == null)
        {
            try
            {
                // The package waits until this program closes, installs itself and starts the new version.
                Process.Start(path, "/U \"/D=" + Program.BaseDir + "\"");
                Quit();
                return;
            }
            catch (System.ComponentModel.Win32Exception exception) { error = exception.Message; }
        }
        downloading = false;
        offer.Url = null;  // The next click opens the download page instead.
        window.Failed(error);
        ShowUpdateWindow();
    }

    void DeleteOldUpdate()
    {
        try { if (Directory.Exists(updateDir)) Directory.Delete(updateDir, true); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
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

    // Texts for the player go to the main window.
    void Say(string text)
    {
        SendToOverlay("say " + text.Replace("\r", " ").Replace("\n", " "));
    }

    // This process has no window of its own, so its messages need an owner that is above the others.
    static DialogResult Message(string text, MessageBoxButtons buttons, MessageBoxIcon kind)
    {
        using (Form owner = new Form { TopMost = true, ShowInTaskbar = false })
        {
            return MessageBox.Show(owner, text, Program.AppName, buttons, kind);
        }
    }

    // On top of the other windows once, but without staying there and without taking the keyboard.
    void ShowUpdateWindow()
    {
        window.Show();
        window.TopMost = true;
        window.TopMost = false;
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
            Say(Lang.T("Встановлено версію лише для PoE 2. Для PoE 1 завантаж повний інсталятор.", "Only the PoE 2 version is installed. For PoE 1 download the full installer.", "Установлена версия только для PoE 2. Для PoE 1 скачай полный установщик."));
            return;
        }
        if (key == game && process != null) return;
        game = key;
        openedPob = false;
        try { File.WriteAllText(gamePath, game); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        // The player is in the game when the switch is automatic, so the window must not come up.
        StartOverlay(automatic ? "minimized" : "settings");
    }

    void StartOverlay(string view)
    {
        StopOverlay();
        stopping = false;
        poe1Item.Checked = game == "poe1";
        poe2Item.Checked = game == "poe2";
        SetStatus(GameName + Lang.T(": запуск...", ": starting...", ": запуск..."));
        try
        {
            lock (logLock)
            {
                log = new StreamWriter(logPath, false, new UTF8Encoding(false));
                log.AutoFlush = true;
            }
            ProcessStartInfo info = new ProcessStartInfo();
            info.FileName = overlay;
            info.Arguments = "-I -X utf8 \"" + Path.Combine(appDir, "src", "overlay.py") + "\" --game " + game + " --window " + view + " --parent-pid "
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
            process = null;
            Message(Lang.T("Не вдалося запустити програму: ", "Could not start the program: ", "Не удалось запустить программу: ") + error.Message,
                MessageBoxButtons.OK, MessageBoxIcon.Error);
            ui.BeginInvoke((MethodInvoker)Quit);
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
        if (line.StartsWith("SWITCH_GAME ")) SwitchGame(line.Substring("SWITCH_GAME ".Length).Trim(), true);
        else if (line.StartsWith("GAME ")) SwitchGame(line.Substring("GAME ".Length).Trim(), false);
        else if (line.StartsWith("READY ") || line.StartsWith("RELOADED ")) SetStatus(GameName + Lang.T(": працює", ": running", ": работает"));
        else if (line == "NEED_BUILD")
        {
            SetStatus(GameName + Lang.T(": немає білду", ": no build", ": нет билда"));
            if (!openedPob) { openedPob = true; OpenPob(); }
        }
        else if (line == "OPEN_POB") OpenPob();
        else if (line == "UPDATE") CheckForUpdate(true);
        else if (line == "LOG") OpenLog();
        else if (line == "ABOUT") ShowAbout();
        else if (line == "LANGUAGE")
        {
            Lang.Load(Program.SettingsPath);
            BuildMenu();
            StartOverlay("settings");
        }
    }

    void OnExited(Process finished)
    {
        if (stopping || finished != process) return;
        process = null;
        if (finished.ExitCode == ClosedByPlayer)
        {
            Quit();
            return;
        }
        if (Message(Lang.T("Програма зупинилася. Запустити її знову?", "The program has stopped. Start it again?", "Программа остановилась. Запустить её снова?")
            + "\n\n" + lastLine, MessageBoxButtons.YesNo, MessageBoxIcon.Warning) == DialogResult.Yes) StartOverlay("gear");
        else Quit();
    }

    // From the tray icon, or the shortcut was started again while the program is running.
    void ShowWindow()
    {
        AllowSetForegroundWindow(-1);
        SendToOverlay("show");
    }

    void OpenTab(string name)
    {
        AllowSetForegroundWindow(-1);
        SendToOverlay("open " + name);
    }

    void SendToOverlay(string command)
    {
        try
        {
            if (process == null || process.HasExited) return;
            byte[] line = new UTF8Encoding(false).GetBytes(command + "\n");
            process.StandardInput.BaseStream.Write(line, 0, line.Length);
            process.StandardInput.BaseStream.Flush();
        }
        catch (IOException) { }
        catch (InvalidOperationException) { }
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
            Say(Lang.T("Не вдалося відкрити Path of Building: ", "Could not open Path of Building: ", "Не удалось открыть Path of Building: ") + error.Message);
        }
    }

    void OpenLog()
    {
        if (File.Exists(logPath)) Process.Start("notepad.exe", "\"" + logPath + "\"");
    }

    void ShowAbout()
    {
        string[] uk = {
            "Порівняння предметів Path of Exile 1 і Path of Exile 2 через Path of Building.",
            "Програма сама перемикається на гру, вікно якої активне. Гра може бути англійською або російською. " +
            "Російський текст перекладається словниками Awakened PoE Trade та Exiled Exchange 2 (ліцензія MIT).", "",
            "Клавіші, якщо їх не змінено в налаштуваннях:",
            "F8: коротка картка речі або небезпеки мапи", "F9: детальна картка", "F10: додати вдягнуту річ у «Спорядження»",
            "F7: ціни предметів на екрані і найдорожчий з них", "F6: ціна речі або пошук схожих на торговому сайті у твоєму браузері",
            "F5: що варто скрафтити на речі", "F4: додати здобич у лічильник фарму", "F3: показати або сховати нотатку", "",
            "Клавіші діють лише в активному вікні гри. Одне натискання: один Ctrl+C і одне читання буфера. " +
            "Клавіша цін ще раз читає текст з вікна гри засобами Windows; знімок не зберігається і нікуди не надсилається. " +
            "Лог Client.txt читається лише для нагадування про застарілі дані.", "",
            "При запуску програма один раз питає api.github.com, чи є новіша версія, і оновлюється лише після твого кліку. " +
            "Ціни з poe.ninja оновлюються через сховище програми на GitHub.", "", "Версія " + AppInfo.Version };
        string[] en = {
            "Item comparison for Path of Exile 1 and Path of Exile 2, calculated by Path of Building.",
            "The program switches to the game whose window is active. The game can be in English or Russian. " +
            "Russian text is translated with the dictionaries of Awakened PoE Trade and Exiled Exchange 2 (MIT license).", "",
            "Keys, unless changed in the settings:",
            "F8: short card of an item or the dangers of a map", "F9: detailed card", "F10: add an equipped item to \"Gear\"",
            "F7: prices of the items on screen and the most valuable one", "F6: item price or a search for similar ones on the trade site in your browser",
            "F5: what is worth crafting on an item", "F4: add loot to the farm counter", "F3: show or hide the note", "",
            "The keys work only while the game window is active. One press: one Ctrl+C and one clipboard read. " +
            "The price key also reads the text of the game window with Windows tools; the picture is not saved or sent anywhere. " +
            "Client.txt is read only to remind you about outdated data.", "",
            "At start the program asks api.github.com once whether there is a newer version and updates only after your click. " +
            "Prices from poe.ninja come through the program's GitHub storage.", "", "Version " + AppInfo.Version };
        string[] ru = {
            "Сравнение предметов Path of Exile 1 и Path of Exile 2 через Path of Building.",
            "Программа сама переключается на игру, окно которой активно. Игра может быть на английском или русском. " +
            "Русский текст переводится словарями Awakened PoE Trade и Exiled Exchange 2 (лицензия MIT).", "",
            "Клавиши, если они не изменены в настройках:",
            "F8: короткая карточка вещи или опасности карты", "F9: подробная карточка", "F10: добавить надетую вещь в «Снаряжение»",
            "F7: цены предметов на экране и самый дорогой из них", "F6: цена вещи или поиск похожих на торговом сайте в твоём браузере",
            "F5: что стоит скрафтить на вещи", "F4: добавить добычу в счётчик фарма", "F3: показать или скрыть заметку", "",
            "Клавиши действуют только в активном окне игры. Одно нажатие: один Ctrl+C и одно чтение буфера. " +
            "Клавиша цен ещё читает текст из окна игры средствами Windows; снимок не сохраняется и никуда не отправляется. " +
            "Лог Client.txt читается только для напоминания об устаревших данных.", "",
            "При запуске программа один раз спрашивает api.github.com, есть ли новая версия, и обновляется только после твоего клика. " +
            "Цены с poe.ninja обновляются через хранилище программы на GitHub.", "", "Версия " + AppInfo.Version };
        string text = Lang.T(string.Join("\n", uk), string.Join("\n", en), string.Join("\n", ru));
        Message(text + "\n" + AppInfo.ReleasesUrl + "\n\n" + Program.Disclaimer, MessageBoxButtons.OK, MessageBoxIcon.None);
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
                string.Format(Lang.T(
                    "Видалити {0} з папки\n{1}?\n\nРазом із програмою буде видалено збережені в ній білди та вхід Path of Building. Це не можна скасувати.",
                    "Remove {0} from the folder\n{1}?\n\nThe builds saved in it and the Path of Building login are removed too. This cannot be undone.",
                    "Удалить {0} из папки\n{1}?\n\nВместе с программой будут удалены сохранённые в ней билды и вход Path of Building. Это нельзя отменить."),
                    Program.AppName, baseDir),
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
            string update = Path.Combine(baseDir, "update");
            if (Directory.Exists(update)) Directory.Delete(update, true);
            foreach (string file in new[] { "overlay.log", "game.txt", Components.FileName })
            {
                string path = Path.Combine(baseDir, file);
                if (File.Exists(path)) File.Delete(path);
            }
        }
        catch (Exception error)
        {
            if (!quiet) MessageBox.Show(Lang.T("Не вдалося видалити всі файли. Закрий Path of Building і спробуй ще раз.\n\n", "Could not delete every file. Close Path of Building and try again.\n\n", "Не удалось удалить все файлы. Закрой Path of Building и попробуй ещё раз.\n\n") + error.Message, Program.AppName);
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
