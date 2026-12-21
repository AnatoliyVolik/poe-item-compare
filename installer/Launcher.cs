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
    public const string UninstallKey = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PoEItemCompare";
    public const string Disclaimer = "This product isn't affiliated with or endorsed by Grinding Gear Games in any way.";

    public static string BaseDir { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\'); } }

    public static string SettingsPath { get { return Path.Combine(BaseDir, "app", ".pob-user", "ui.json"); } }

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
                if (!quiet)
                {
                    MessageBox.Show(uninstall
                        ? Lang.T("Спочатку закрий програму через значок у треї.", "Close the program from its tray icon first.", "Сначала закрой программу через значок в трее.")
                        : Lang.T("Програма вже працює. Її значок є в треї біля годинника.", "The program is already running. Its icon is in the tray near the clock.", "Программа уже работает. Её значок в трее возле часов."), AppName);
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
    readonly ToolStripMenuItem status = new ToolStripMenuItem(Lang.T("Запуск...", "Starting...", "Запуск..."));
    readonly string appDir = Path.Combine(Program.BaseDir, "app");
    readonly string overlay = Path.Combine(Program.BaseDir, "app", "PoE Item Compare Overlay.exe");
    readonly string logPath = Path.Combine(Program.BaseDir, "overlay.log");
    readonly string gamePath = Path.Combine(Program.BaseDir, "game.txt");
    readonly ToolStripMenuItem updateItem = new ToolStripMenuItem(Lang.T("Доступне оновлення", "Update available", "Доступно обновление"));
    readonly string updateDir = Path.Combine(Program.BaseDir, "update");
    bool balloonOpensUpdate;
    UpdateOffer offer;
    bool downloading;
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
        updateItem.Visible = false;
        updateItem.Click += delegate { StartUpdate(); };
        poe1Item.Click += delegate { SwitchGame("poe1", false); };
        poe2Item.Click += delegate { SwitchGame("poe2", false); };
        BuildMenu();
        icon.Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        icon.Text = Program.AppName;
        icon.Visible = true;
        icon.DoubleClick += delegate { SendToOverlay("open_gear"); };
        icon.BalloonTipClicked += delegate { if (balloonOpensUpdate) StartUpdate(); };
        try
        {
            string saved = File.Exists(gamePath) ? File.ReadAllText(gamePath).Trim() : "";
            if ((saved == "poe1" || saved == "poe2") && HasPob(saved)) game = saved;
        }
        catch (IOException) { }
        DeleteOldUpdate();
        StartOverlay();
        CheckForUpdate(false);
    }

    void BuildMenu()
    {
        ContextMenuStrip menu = new ContextMenuStrip();
        menu.Items.Add(status);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Lang.T("Спорядження", "Gear", "Снаряжение"), null, delegate { SendToOverlay("open_gear"); });
        menu.Items.Add(Lang.T("Ціни", "Prices", "Цены"), null, delegate { SendToOverlay("open_prices"); });
        menu.Items.Add(Lang.T("Оцінка речі", "Price check", "Оценка вещи"), null, delegate { SendToOverlay("open_trade"); });
        menu.Items.Add(Lang.T("Налаштування", "Settings", "Настройки"), null, delegate { SendToOverlay("open_settings"); });
        menu.Items.Add(new ToolStripSeparator());
        ToolStripMenuItem games = new ToolStripMenuItem(Lang.T("Гра", "Game", "Игра"));
        games.DropDownItems.Add(poe1Item);
        games.DropDownItems.Add(poe2Item);
        menu.Items.Add(games);
        menu.Items.Add(Lang.T("Відкрити Path of Building", "Open Path of Building", "Открыть Path of Building"), null, delegate { OpenPob(); });
        menu.Items.Add(Lang.T("Перезапустити оверлей", "Restart overlay", "Перезапустить оверлей"), null, delegate { StartOverlay(); });
        menu.Items.Add(Lang.T("Журнал", "Log", "Журнал"), null, delegate { OpenLog(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(updateItem);
        menu.Items.Add(Lang.T("Перевірити оновлення", "Check for updates", "Проверить обновления"), null, delegate { CheckForUpdate(true); });
        menu.Items.Add(Lang.T("Про програму", "About", "О программе"), null, delegate { ShowAbout(); });
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add(Lang.T("Вихід", "Exit", "Выход"), null, delegate { Quit(); });
        DarkMenu.Apply(menu);
        icon.ContextMenuStrip = menu;
    }

    // One look at the latest release on GitHub per launch (or menu click).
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
        if (downloading) return;
        if (found != null && found.Latest != null && found.Latest > new Version(AppInfo.Version))
        {
            offer = found;
            string size = Math.Max(1, found.Size / 1048576) + Lang.T(" МБ", " MB", " МБ");
            updateItem.Text = found.Url != null
                ? Lang.T("Оновити до ", "Update to ", "Обновить до ") + found.Latest + " (" + size + ")"
                : Lang.T("Доступна версія ", "New version ", "Доступна версия ") + found.Latest + Lang.T(": завантажити", ": download", ": скачать");
            updateItem.Visible = true;
            Balloon(string.Format(found.Url != null
                ? Lang.T("Доступна нова версія {0} (у тебе {1}). Клацни, щоб оновити: {2}.",
                    "Version {0} is available (you have {1}). Click to update: {2}.",
                    "Доступна новая версия {0} (у тебя {1}). Нажми, чтобы обновить: {2}.")
                : Lang.T("Доступна нова версія {0} (у тебе {1}). Клацни, щоб відкрити сторінку завантаження.",
                    "Version {0} is available (you have {1}). Click to open the download page.",
                    "Доступна новая версия {0} (у тебя {1}). Нажми, чтобы открыть страницу загрузки."),
                found.Latest, AppInfo.Version, size), ToolTipIcon.Info);
            balloonOpensUpdate = true;
        }
        else if (manual)
        {
            Balloon(error != null
                ? Lang.T("Не вдалося перевірити оновлення: ", "Could not check for updates: ", "Не удалось проверить обновления: ") + error
                : Lang.T("У тебе остання версія", "You have the latest version", "У тебя последняя версия") + " (" + AppInfo.Version + ").",
                error != null ? ToolTipIcon.Warning : ToolTipIcon.Info);
        }
    }

    void StartUpdate()
    {
        if (offer == null || downloading) return;
        if (offer.Url == null) { OpenReleases(); return; }
        downloading = true;
        balloonOpensUpdate = false;
        updateItem.Enabled = false;
        string path = Path.Combine(updateDir, Updater.PackageName);
        Thread worker = new Thread(delegate()
        {
            string error = null;
            try
            {
                Updater.Download(offer, path, delegate(int percent)
                {
                    OnUi(delegate { updateItem.Text = Lang.T("Завантаження: ", "Downloading: ", "Загрузка: ") + percent + "%"; });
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
        updateItem.Enabled = true;
        updateItem.Text = Lang.T("Відкрити сторінку завантаження", "Open the download page", "Открыть страницу загрузки");
        Balloon(Lang.T("Не вдалося оновити: ", "Could not update: ", "Не удалось обновить: ") + error, ToolTipIcon.Warning);
        balloonOpensUpdate = true;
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

    void Balloon(string text, ToolTipIcon kind)
    {
        balloonOpensUpdate = false;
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
            if (!automatic) Balloon(Lang.T("Path of Building для цієї гри не встановлено.", "Path of Building for this game is not installed.", "Path of Building для этой игры не установлен."), ToolTipIcon.Warning);
            return;
        }
        if (key == game && process != null) return;
        game = key;
        openedPob = false;
        try { File.WriteAllText(gamePath, game); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        if (automatic) Balloon(Lang.T("Перемикаюся на ", "Switching to ", "Переключаюсь на ") + GameName + "...", ToolTipIcon.Info);
        StartOverlay();
    }

    void StartOverlay()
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
            SetStatus(Lang.T("Помилка запуску", "Start failed", "Ошибка запуска"));
            Balloon(Lang.T("Не вдалося запустити оверлей: ", "Could not start the overlay: ", "Не удалось запустить оверлей: ") + error.Message, ToolTipIcon.Error);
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
        if (line.StartsWith("READY "))
        {
            SetStatus(GameName + Lang.T(": працює", ": running", ": работает"));
            Balloon(GameName + ": " + line.Substring("READY ".Length), ToolTipIcon.Info);
        }
        else if (line.StartsWith("SWITCH_GAME "))
        {
            SwitchGame(line.Substring("SWITCH_GAME ".Length).Trim(), true);
        }
        else if (line == "NEED_BUILD")
        {
            SetStatus(GameName + Lang.T(": немає білду", ": no build", ": нет билда"));
            Balloon(string.Format(Lang.T("Імпортуй персонажа {0} в Path of Building і натисни Save.",
                "Import your {0} character in Path of Building and press Save.",
                "Импортируй персонажа {0} в Path of Building и нажми Save."), GameName), ToolTipIcon.Info);
            if (!openedPob) { openedPob = true; OpenPob(); }
        }
        else if (line.StartsWith("KEYS_BUSY "))
        {
            Balloon(string.Format(Lang.T("Клавішу {0} зайняла інша програма. Вибери іншу: меню «Налаштування».",
                "Another program already uses {0}. Choose another key in \"Settings\".",
                "Клавишу {0} заняла другая программа. Выбери другую: меню «Настройки»."), line.Substring("KEYS_BUSY ".Length)), ToolTipIcon.Warning);
        }
        else if (line == "OPEN_POB")
        {
            OpenPob();
        }
        else if (line == "LANGUAGE")
        {
            Lang.Load(Program.SettingsPath);
            BuildMenu();
            StartOverlay();
            SendToOverlay("open_settings");
        }
        else if (line.StartsWith("RELOADED "))
        {
            SetStatus(GameName + Lang.T(": працює", ": running", ": работает"));
        }
    }

    void OnExited(Process finished)
    {
        if (stopping || finished != process) return;
        process = null;
        SetStatus(Lang.T("Зупинено", "Stopped", "Остановлено"));
        Balloon(Lang.T("Оверлей зупинився. ", "The overlay has stopped. ", "Оверлей остановился. ") + lastLine, ToolTipIcon.Warning);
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
        Balloon(Lang.T("Оверлей не працює. Натисни «Перезапустити оверлей».", "The overlay is not running. Choose \"Restart overlay\".", "Оверлей не работает. Нажми «Перезапустить оверлей»."), ToolTipIcon.Warning);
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
            Balloon(Lang.T("Не вдалося відкрити Path of Building: ", "Could not open Path of Building: ", "Не удалось открыть Path of Building: ") + error.Message, ToolTipIcon.Error);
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
        MessageBox.Show(text + "\n" + AppInfo.ReleasesUrl + "\n\n" + Program.Disclaimer, Program.AppName);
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
