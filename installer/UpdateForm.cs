using System;
using System.Drawing;
using System.Windows.Forms;

// Tells about a new version. A window and not a tray balloon, because Windows hides balloons in "Do not disturb".
sealed class UpdateForm : Form
{
    static readonly Color Back = Color.FromArgb(16, 14, 12), Raised = Color.FromArgb(42, 37, 31), Line = Color.FromArgb(61, 53, 43);
    static readonly Color Ink = Color.FromArgb(236, 228, 214), Muted = Color.FromArgb(168, 156, 138), Gold = Color.FromArgb(211, 174, 98);

    readonly Label title = new Label(), text = new Label();
    readonly Panel track = new Panel(), bar = new Panel();
    readonly Button yes = new Button(), later = new Button();
    readonly Action accept;

    public UpdateForm(Action accept)
    {
        this.accept = accept;
        SuspendLayout();
        AutoScaleDimensions = new SizeF(96F, 96F);
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 9.75F);
        Text = "PoE Item Compare";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = MinimizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Back;
        ForeColor = Ink;
        ClientSize = new Size(450, 178);

        PictureBox logo = new PictureBox { Image = Icon.ToBitmap(), SizeMode = PictureBoxSizeMode.Zoom, Location = new Point(20, 20), Size = new Size(48, 48) };
        title.Font = new Font("Segoe UI Semibold", 13F);
        title.Location = new Point(82, 16);
        title.Size = new Size(350, 28);
        text.ForeColor = Muted;
        text.Location = new Point(83, 48);
        text.Size = new Size(349, 58);
        track.BackColor = Raised;
        track.Location = new Point(20, 112);
        track.Size = new Size(410, 4);
        track.Visible = false;
        bar.BackColor = Gold;
        bar.Size = new Size(0, 4);
        track.Controls.Add(bar);
        Style(yes, Gold, Color.FromArgb(23, 18, 10), new Rectangle(182, 130, 124, 32));
        Style(later, Raised, Ink, new Rectangle(316, 130, 114, 32));
        yes.Click += delegate { this.accept(); };
        later.Click += delegate { Hide(); };
        Controls.AddRange(new Control[] { logo, title, text, track, yes, later });
        CancelButton = later;
        ResumeLayout(false);
        PerformLayout();
    }

    // Must not take the keyboard from the game.
    protected override bool ShowWithoutActivation { get { return true; } }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (e.CloseReason == CloseReason.UserClosing) { e.Cancel = true; Hide(); }
        base.OnFormClosing(e);
    }

    static void Style(Button button, Color back, Color ink, Rectangle place)
    {
        button.FlatStyle = FlatStyle.Flat;
        button.FlatAppearance.BorderColor = back == Gold ? Gold : Line;
        button.BackColor = back;
        button.ForeColor = ink;
        button.Bounds = place;
        button.Cursor = Cursors.Hand;
    }

    public void Offer(UpdateOffer offer)
    {
        bool small = offer.Url != null;
        title.Text = Lang.T("Доступна версія ", "Version ", "Доступна версия ") + offer.Latest + Lang.T("", " is available", "");
        string yours = Lang.T("У тебе зараз ", "You have ", "У тебя сейчас ") + AppInfo.Version + ". ";
        text.Text = yours + (small
            ? string.Format(Lang.T("Завантажиться {0} МБ, програма перезапуститься сама. Білд і налаштування залишаться.",
                "It downloads {0} MB and restarts the program. Your build and settings stay.",
                "Загрузится {0} МБ, программа перезапустится сама. Билд и настройки останутся."), Math.Max(1, offer.Size / 1048576))
            : Lang.T("Для цього оновлення потрібен повний інсталятор зі сторінки завантаження.",
                "This update needs the full installer from the download page.",
                "Для этого обновления нужен полный установщик со страницы загрузки."));
        Buttons(small ? Lang.T("Оновити", "Update", "Обновить") : Lang.T("Завантажити", "Download", "Скачать"), Lang.T("Пізніше", "Later", "Позже"));
    }

    public void Progress(int percent)
    {
        text.Text = Lang.T("Завантаження: ", "Downloading: ", "Загрузка: ") + percent + "%";
        yes.Visible = false;
        later.Text = Lang.T("Сховати", "Hide", "Скрыть");
        track.Visible = true;
        bar.Size = new Size(track.Width * percent / 100, track.Height);
    }

    public void Failed(string error)
    {
        title.Text = Lang.T("Не вдалося оновити", "Could not update", "Не удалось обновить");
        text.Text = error;
        Buttons(Lang.T("Завантажити", "Download", "Скачать"), Lang.T("Пізніше", "Later", "Позже"));
    }

    void Buttons(string accept, string close)
    {
        track.Visible = false;
        yes.Text = accept;
        yes.Visible = true;
        later.Text = close;
    }
}
