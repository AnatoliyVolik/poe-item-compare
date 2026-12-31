// Reads text from a screen area with the OCR built into Windows. Nothing leaves this computer and
// no picture is saved. One request per line on standard input: "left top width height";
// one JSON line per answer. "bag left top width height" describes the open inventory instead (Bag.cs);
// "tree left top width height x y kind x y kind ..." finds that shape in the atlas tree (TreeFinder.cs);
// "still left top width height zoom x y" and the same shape tells whether it is still there.
// "--file <image>" reads a picture instead (used by the tests).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Windows.Graphics.Imaging;
using Windows.Media.Ocr;
using Windows.Storage.Streams;

static class ScreenText
{
    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();

    static readonly string[] Tags = { "ru", "en-US" };
    static readonly List<OcrEngine> Engines = new List<OcrEngine>();

    static int Main(string[] args)
    {
        SetProcessDPIAware();
        Console.InputEncoding = Encoding.ASCII;
        Stream stdout = Console.OpenStandardOutput();
        StreamWriter output = new StreamWriter(stdout, new UTF8Encoding(false));
        output.AutoFlush = true;
        foreach (string tag in Tags)
        {
            OcrEngine engine = OcrEngine.TryCreateFromLanguage(new Windows.Globalization.Language(tag));
            if (engine != null) Engines.Add(engine);
        }
        if (args.Length == 5 && args[0] == "--bag")
        {
            CultureInfo plain = CultureInfo.InvariantCulture;
            using (Bitmap picture = new Bitmap(args[1]))
                output.WriteLine(Bag.Read(picture, double.Parse(args[2], plain), double.Parse(args[3], plain), double.Parse(args[4], plain)));
            return 0;
        }
        if (args.Length == 2 && args[0] == "--file")
        {
            using (Bitmap picture = new Bitmap(args[1])) output.WriteLine(Read(picture));
            return 0;
        }
        if (args.Length == 3 && args[0] == "--tree")
        {
            using (Bitmap picture = new Bitmap(args[1])) output.WriteLine(TreeFinder.Find(picture, Numbers(args[2].Split(' '), 0)));
            return 0;
        }
        if (args.Length == 3 && args[0] == "--still")
        {
            using (Bitmap picture = new Bitmap(args[1])) output.WriteLine(TreeFinder.Check(picture, Numbers(args[2].Split(' '), 0)));
            return 0;
        }
        string line;
        while ((line = Console.ReadLine()) != null)
        {
            try
            {
                bool bag = line.StartsWith("bag "), tree = line.StartsWith("tree "), still = line.StartsWith("still ");
                string[] parts = (bag || tree || still ? line.Substring(line.IndexOf(' ') + 1) : line).Split(' ');
                Rectangle area = new Rectangle(int.Parse(parts[0]), int.Parse(parts[1]), int.Parse(parts[2]), int.Parse(parts[3]));
                using (Bitmap picture = new Bitmap(area.Width, area.Height, PixelFormat.Format32bppArgb))
                {
                    using (Graphics graphics = Graphics.FromImage(picture))
                        graphics.CopyFromScreen(area.Location, Point.Empty, area.Size);
                    output.WriteLine(still ? TreeFinder.Check(picture, Numbers(parts, 4)) : tree ? TreeFinder.Find(picture, Numbers(parts, 4)) : bag ? Bag.Read(picture, area.Height, Bag.Left(area.Width, area.Height), Bag.Top(area.Height)) : Read(picture));
                }
            }
            catch (Exception error)
            {
                output.WriteLine("{\"error\":" + Quote(error.Message) + "}");
            }
        }
        return 0;
    }

    static double[] Numbers(string[] parts, int from)
    {
        double[] numbers = new double[parts.Length - from];
        for (int i = 0; i < numbers.Length; i++) numbers[i] = double.Parse(parts[from + i], CultureInfo.InvariantCulture);
        return numbers;
    }

    static string Read(Bitmap picture)
    {
        if (Engines.Count == 0) return "{\"error\":\"no_language\"}";
        double scale = Math.Min(2.0, (double)OcrEngine.MaxImageDimension / Math.Max(picture.Width, picture.Height));
        int width = (int)(picture.Width * scale), height = (int)(picture.Height * scale);
        byte[] pixels = new byte[width * height * 4];
        using (Bitmap big = new Bitmap(width, height, PixelFormat.Format32bppArgb))
        {
            using (Graphics graphics = Graphics.FromImage(big))
            {
                graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                graphics.DrawImage(picture, 0, 0, width, height);
            }
            BitmapData data = big.LockBits(new Rectangle(0, 0, width, height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            Marshal.Copy(data.Scan0, pixels, 0, pixels.Length);
            big.UnlockBits(data);
        }
        // Coloured text on a dark panel becomes dark text on a light page.
        for (int i = 0; i < pixels.Length; i += 4)
        {
            byte value = (byte)(255 - Math.Max(pixels[i], Math.Max(pixels[i + 1], pixels[i + 2])));
            pixels[i] = pixels[i + 1] = pixels[i + 2] = value;
            pixels[i + 3] = 255;
        }
        Task<string>[] tasks = new Task<string>[Engines.Count];
        for (int i = 0; i < tasks.Length; i++)
        {
            OcrEngine engine = Engines[i];
            tasks[i] = Task.Run(delegate
            {
                DataWriter writer = new DataWriter();
                writer.WriteBytes(pixels);
                SoftwareBitmap bitmap = SoftwareBitmap.CreateCopyFromBuffer(writer.DetachBuffer(), BitmapPixelFormat.Bgra8, width, height);
                Windows.Foundation.IAsyncOperation<OcrResult> work = engine.RecognizeAsync(bitmap);
                while (work.Status == Windows.Foundation.AsyncStatus.Started) Thread.Sleep(5);
                return Lines(work.GetResults(), engine.RecognizerLanguage.LanguageTag, scale);
            });
        }
        Task.WaitAll(tasks);
        List<string> all = new List<string>();
        foreach (Task<string> task in tasks) if (task.Result.Length > 0) all.Add(task.Result);
        return "{\"lines\":[" + string.Join(",", all) + "]}";
    }

    static string Lines(OcrResult result, string tag, double scale)
    {
        List<string> lines = new List<string>();
        foreach (OcrLine line in result.Lines)
        {
            List<string> words = new List<string>();
            foreach (OcrWord word in line.Words)
            {
                Windows.Foundation.Rect box = word.BoundingRect;
                words.Add(string.Format(CultureInfo.InvariantCulture, "[{0},{1:0},{2:0},{3:0},{4:0}]", Quote(word.Text),
                    box.X / scale, box.Y / scale, box.Width / scale, box.Height / scale));
            }
            lines.Add("{\"lang\":" + Quote(tag) + ",\"words\":[" + string.Join(",", words) + "]}");
        }
        return string.Join(",", lines);
    }

    static string Quote(string text)
    {
        StringBuilder result = new StringBuilder("\"");
        foreach (char c in text)
        {
            if (c == '"' || c == '\\') result.Append('\\').Append(c);
            else if (c < ' ') result.Append(' ');
            else result.Append(c);
        }
        return result.Append('"').ToString();
    }
}
