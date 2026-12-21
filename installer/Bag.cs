// Looks at one picture of the game window and describes the cells of the open inventory (12 x 5).
// Nothing is clicked, saved or sent.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Text;

static class Bag
{
    const int Columns = 12, Rows = 5, Side = 72;
    // Sizes in parts of the window height: the interface of the game scales with it.
    const double Pitch = 70.2 / 1440, FromRight = 864.0 / 1440, FromTop = 783.0 / 1440, Slack = 60.0 / 1440;
    const double MinScore = 3.0, Usual = 1440;

    sealed class Picture
    {
        public int Width, Height, Bright = 150;
        public byte[] Data;
        public int Max(int x, int y) { int i = (y * Width + x) * 4; return Math.Max(Data[i], Math.Max(Data[i + 1], Data[i + 2])); }
        public int Min(int x, int y) { int i = (y * Width + x) * 4; return Math.Min(Data[i], Math.Min(Data[i + 1], Data[i + 2])); }
        // Lines are brown, cells with items are dark blue: blue would hide the lines of a full inventory.
        public int Warm(int x, int y) { int i = (y * Width + x) * 4; return (Data[i + 1] + Data[i + 2]) / 2; }
        public bool Has(int x, int y) { return x >= 0 && y >= 0 && x < Width && y < Height; }
    }

    static Picture Load(Bitmap bitmap)
    {
        Picture picture = new Picture { Width = bitmap.Width, Height = bitmap.Height, Data = new byte[bitmap.Width * bitmap.Height * 4] };
        BitmapData data = bitmap.LockBits(new Rectangle(0, 0, bitmap.Width, bitmap.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
        Marshal.Copy(data.Scan0, picture.Data, 0, picture.Data.Length);
        bitmap.UnlockBits(data);
        return picture;
    }

    // `left` and `top` are where the inventory grid is expected; tests pass cut pictures with their own numbers.
    public static string Read(Bitmap bitmap, double height, double left, double top, int bright = 150)
    {
        if (height < Usual - 1)
        {
            // On smaller screens thin characters fall apart, so the picture is enlarged first.
            double scale = Usual / height;
            using (Bitmap other = new Bitmap((int)(bitmap.Width * scale), (int)(bitmap.Height * scale), PixelFormat.Format32bppArgb))
            {
                using (Graphics graphics = Graphics.FromImage(other))
                {
                    graphics.InterpolationMode = InterpolationMode.HighQualityBicubic;
                    graphics.DrawImage(bitmap, 0, 0, other.Width, other.Height);
                }
                return Read(other, Usual, left * scale, top * scale, 100);  // Enlarged thin lines are paler.
            }
        }
        Picture picture = Load(bitmap);
        picture.Bright = bright;
        double pitch = Pitch * height;
        int slack = (int)(Slack * height);
        double scoreX, scoreY;
        double x0 = Comb(picture, true, left, slack, pitch, Columns, top, top + pitch * Rows, out scoreX);
        double y0 = Comb(picture, false, top, slack, pitch, Rows, x0, x0 + pitch * Columns, out scoreY);
        string head = string.Format(CultureInfo.InvariantCulture, "{{\"grid\":[{0:0.#},{1:0.#},{2:0.##}],\"score\":[{3:0.##},{4:0.##}],\"cells\":[",
                                    x0, y0, pitch, scoreX, scoreY);
        if (scoreX < MinScore || scoreY < MinScore) return head + "]}";
        List<string> cells = new List<string>();
        List<bool[,]> marks = new List<bool[,]>();
        List<string> places = new List<string>();
        for (int row = 0; row < Rows; row++)
            for (int column = 0; column < Columns; column++)
            {
                double x = x0 + column * pitch, y = y0 + row * pitch;
                if (!picture.Has((int)x, (int)y) || !picture.Has((int)(x + pitch) + 1, (int)(y + pitch) + 1) || Empty(picture, x, y, pitch)) continue;
                cells.Add(string.Format("{{\"x\":{0},\"y\":{1},\"look\":\"{2}\"}}", column, row, Look(picture, x, y, pitch)));
                foreach (bool tier in new[] { false, true })
                {
                    bool[,] mark = Digits(picture, x, y, pitch, tier);
                    if (mark == null) continue;
                    marks.Add(mark);
                    places.Add(column + "," + row + "," + (tier ? 1 : 0));
                }
            }
        return head + string.Join(",", cells) + "],\"marks\":[" + string.Join(",", Texts(marks, places)) + "]}";
    }

    // Lines between cells are a little brighter than both sides; all of them together must fit one step.
    static double Comb(Picture picture, bool vertical, double expected, int slack, double pitch, int count, double from, double to, out double best)
    {
        int length = vertical ? picture.Width : picture.Height, across = vertical ? picture.Height : picture.Width;
        int start = Math.Max(0, (int)from), end = Math.Min(across, (int)to);
        double[] line = new double[length];
        for (int i = 3; i < length - 3; i++)
        {
            if (i < expected - slack - 3 || i > expected + slack + pitch * count + 3) continue;
            double sum = 0;
            int seen = 0;
            for (int j = start; j < end; j += 2)
            {
                int here = vertical ? picture.Warm(i, j) : picture.Warm(j, i);
                int before = vertical ? picture.Warm(i - 3, j) : picture.Warm(j, i - 3);
                int after = vertical ? picture.Warm(i + 3, j) : picture.Warm(j, i + 3);
                sum += Math.Max(-20, Math.Min(20, here - Math.Max(before, after)));
                seen++;
            }
            line[i] = seen > 0 ? sum / seen : 0;
        }
        best = double.MinValue;
        double found = expected;
        for (double offset = expected - slack; offset <= expected + slack; offset += 0.5)
        {
            double sum = 0;
            for (int k = 0; k <= count; k++)
            {
                int at = (int)Math.Round(offset + k * pitch);
                if (at >= 1 && at < length - 1) sum += Math.Max(line[at], Math.Max(line[at - 1], line[at + 1]) * 0.9);
            }
            if (sum / (count + 1) > best) { best = sum / (count + 1); found = offset; }
        }
        // A tooltip over the grid pulls the result aside, so the lines vote on the exact place.
        List<double> votes = new List<double>();
        for (int k = 0; k <= count; k++)
        {
            double where = found + k * pitch, top = 4;
            double vote = double.NaN;
            for (int at = (int)where - 5; at <= (int)where + 6; at++)
                if (at >= 0 && at < length && line[at] > top) { top = line[at]; vote = at + 0.5 - where; }
            if (!double.IsNaN(vote)) votes.Add(vote);
        }
        votes.Sort();
        return votes.Count > 2 ? found + votes[votes.Count / 2] : found;
    }

    static bool Empty(Picture picture, double x, double y, double pitch)
    {
        int lit = 0, seen = 0;
        for (double b = 0.1; b < 0.9; b += 0.04)
            for (double a = 0.1; a < 0.9; a += 0.04)
            {
                int px = (int)(x + a * pitch), py = (int)(y + b * pitch), max = picture.Max(px, py);
                seen++;
                if (max > 75 || max - picture.Min(px, py) > 22) lit++;
            }
        return lit < seen * 0.2;
    }

    // Average colours of 72 x 72 points, as base64 of RGB bytes.
    static string Look(Picture picture, double x, double y, double pitch)
    {
        byte[] look = new byte[Side * Side * 3];
        for (int b = 0; b < Side; b++)
            for (int a = 0; a < Side; a++)
            {
                int left = (int)Math.Round(x + a * pitch / Side), right = Math.Max((int)Math.Round(x + a * pitch / Side) + 1, (int)Math.Round(x + (a + 1) * pitch / Side));
                int top = (int)Math.Round(y + b * pitch / Side), bottom = Math.Max((int)Math.Round(y + b * pitch / Side) + 1, (int)Math.Round(y + (b + 1) * pitch / Side));
                long red = 0, green = 0, blue = 0, seen = 0;
                for (int py = top; py < bottom; py++)
                    for (int px = left; px < right; px++)
                    {
                        int i = (py * picture.Width + px) * 4;
                        blue += picture.Data[i]; green += picture.Data[i + 1]; red += picture.Data[i + 2]; seen++;
                    }
                int at = (b * Side + a) * 3;
                look[at] = (byte)(red / seen); look[at + 1] = (byte)(green / seen); look[at + 2] = (byte)(blue / seen);
            }
        return Convert.ToBase64String(look);
    }

    // White characters: the stack size starts in the top left corner, the tier ends in the bottom right one.
    static bool[,] Digits(Picture picture, double x, double y, double pitch, bool tier)
    {
        int left = (int)Math.Round(x + pitch * (tier ? 0.35 : 0.03)), right = (int)Math.Round(x + pitch * (tier ? 0.97 : 0.8));
        int top = (int)Math.Round(y + pitch * (tier ? 0.6 : 0.03)), bottom = (int)Math.Round(y + pitch * (tier ? 0.97 : 0.4));
        int width = right - left, height = bottom - top;
        int[,] group = new int[width, height];
        List<Rectangle> boxes = new List<Rectangle>();
        for (int j = 0; j < height; j++)
            for (int i = 0; i < width; i++)
            {
                if (group[i, j] != 0 || !White(picture, left + i, top + j)) continue;
                int number = boxes.Count + 1, x1 = i, x2 = i, y1 = j, y2 = j;
                Stack<Point> stack = new Stack<Point>();
                stack.Push(new Point(i, j));
                group[i, j] = number;
                while (stack.Count > 0)
                {
                    Point p = stack.Pop();
                    x1 = Math.Min(x1, p.X); x2 = Math.Max(x2, p.X); y1 = Math.Min(y1, p.Y); y2 = Math.Max(y2, p.Y);
                    for (int dy = -1; dy <= 1; dy++)
                        for (int dx = -1; dx <= 1; dx++)
                        {
                            int nx = p.X + dx, ny = p.Y + dy;
                            if (nx < 0 || ny < 0 || nx >= width || ny >= height || group[nx, ny] != 0 || !White(picture, left + nx, top + ny)) continue;
                            group[nx, ny] = number;
                            stack.Push(new Point(nx, ny));
                        }
                }
                boxes.Add(Rectangle.FromLTRB(x1, y1, x2 + 1, y2 + 1));
            }
        // Characters are of one height and follow each other from the corner.
        List<int> kept = new List<int>();
        List<int> order = new List<int>();
        for (int i = 0; i < boxes.Count; i++)
            if (boxes[i].Height >= pitch * 0.13 && boxes[i].Height <= pitch * 0.27 && boxes[i].Width <= pitch * (tier ? 0.4 : 0.22)) order.Add(i);
        order.Sort(delegate(int a, int b) { return tier ? boxes[b].Right.CompareTo(boxes[a].Right) : boxes[a].Left.CompareTo(boxes[b].Left); });
        foreach (int i in order)
        {
            Rectangle box = boxes[i];
            if (kept.Count == 0)
            {
                double gap = tier ? width - box.Right : box.Left;
                if (gap > pitch * 0.14) break;
            }
            else
            {
                Rectangle last = boxes[kept[kept.Count - 1]];
                int gap = tier ? last.Left - box.Right : box.Left - last.Right;
                if (gap > pitch * 0.09 || Math.Abs(box.Bottom - last.Bottom) > pitch * 0.05) continue;
            }
            kept.Add(i);
        }
        if (kept.Count == 0) return null;
        Rectangle all = boxes[kept[0]];
        foreach (int i in kept) all = Rectangle.Union(all, boxes[i]);
        bool[,] mark = new bool[all.Width, all.Height];
        for (int j = 0; j < all.Height; j++)
            for (int i = 0; i < all.Width; i++) mark[i, j] = kept.Contains(group[all.Left + i, all.Top + j] - 1);
        return mark;
    }

    static bool White(Picture picture, int x, int y)
    {
        if (!picture.Has(x, y)) return false;
        int min = picture.Min(x, y);
        return min > picture.Bright && picture.Max(x, y) - min < 45;
    }

    // The cut-out characters as rows of dots; the program compares them with the digits of the game's font.
    static List<string> Texts(List<bool[,]> marks, List<string> places)
    {
        List<string> result = new List<string>();
        for (int i = 0; i < marks.Count; i++)
        {
            StringBuilder dots = new StringBuilder();
            int width = marks[i].GetLength(0), height = marks[i].GetLength(1);
            for (int y = 0; y < height; y++)
            {
                if (y > 0) dots.Append('/');
                for (int x = 0; x < width; x++) dots.Append(marks[i][x, y] ? '#' : '.');
            }
            result.Add("[" + places[i] + ",\"" + dots + "\"]");
        }
        return result;
    }

    public static double Left(int width, double height) { return width - FromRight * height; }
    public static double Top(double height) { return FromTop * height; }
}
