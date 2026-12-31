// Finds a branch of the atlas tree in a picture of the game: its shape is known, its place and zoom are not.
// Nodes are bright discs on a dark ground, so the best place is the one where most discs of the shape meet them.
using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.Runtime.InteropServices;
using System.Threading.Tasks;

static class TreeFinder
{
    const double Smallest = 2.7e-4, Biggest = 5.2e-4;  // Screen heights in one unit of the tree; the game allows 3.06e-4 to about 4.5e-4.
    const int Scales = 36, Coarse = 480;
    static readonly double[] Radius = { 38, 62, 95 };  // Of small, big and choice nodes, in units of the tree.

    class Spot { public double Score = -1, Size, X, Y; }

    // Brightness of a picture as sums over rectangles.
    class Light
    {
        public readonly int Width, Height;
        readonly int[] sums;

        public Light(Bitmap picture, int height)
        {
            double step = Math.Max(1, (double)picture.Height / height);
            Width = (int)(picture.Width / step);
            Height = (int)(picture.Height / step);
            BitmapData data = picture.LockBits(new Rectangle(0, 0, picture.Width, picture.Height), ImageLockMode.ReadOnly, PixelFormat.Format32bppArgb);
            byte[] pixels = new byte[data.Stride * picture.Height];
            Marshal.Copy(data.Scan0, pixels, 0, pixels.Length);
            int stride = data.Stride;
            picture.UnlockBits(data);
            sums = new int[(Width + 1) * (Height + 1)];
            for (int y = 0; y < Height; y++)
            {
                int row = 0, y0 = (int)(y * step), y1 = Math.Max(y0 + 1, (int)((y + 1) * step));
                for (int x = 0; x < Width; x++)
                {
                    int x0 = (int)(x * step), x1 = Math.Max(x0 + 1, (int)((x + 1) * step)), total = 0;
                    for (int py = y0; py < y1; py++)
                        for (int px = x0; px < x1; px++)
                        {
                            int at = py * stride + px * 4;
                            total += Math.Max(pixels[at], Math.Max(pixels[at + 1], pixels[at + 2]));
                        }
                    row += total / ((y1 - y0) * (x1 - x0));
                    sums[(y + 1) * (Width + 1) + x + 1] = sums[y * (Width + 1) + x + 1] + row;
                }
            }
        }

        int Sum(int x, int y, int half)
        {
            int up = (y - half) * (Width + 1), down = (y + half + 1) * (Width + 1), left = x - half, right = x + half + 1;
            return sums[down + right] - sums[down + left] - sums[up + right] + sums[up + left];
        }

        // 0 to 1: how much brighter a disc is than the ring of ground around it; -1 off the picture.
        public float Disc(int x, int y, int inner, int gap, int outer)
        {
            return Math.Min(1, Contrast(x, y, inner, gap, outer));
        }

        public float Contrast(int x, int y, int inner, int gap, int outer)
        {
            if (x < outer || y < outer || x + outer >= Width || y + outer >= Height) return -1;
            int disc = Sum(x, y, inner), ring = Sum(x, y, outer) - Sum(x, y, gap);
            int a = 2 * inner + 1, b = 2 * gap + 1, c = 2 * outer + 1;
            double difference = (double)disc / (a * a) - (double)ring / (c * c - b * b);
            return (float)Math.Max(0, difference / 40);
        }
    }

    static int[] Boxes(double radius)
    {
        int inner = Math.Max(1, (int)Math.Round(radius * 0.8)), gap = Math.Max(inner + 1, (int)Math.Round(radius * 1.15));
        return new[] { inner, gap, Math.Max(gap + 1, (int)Math.Round(radius * 1.6)) };
    }

    // Is the shape still at a place found before? numbers: zoom, place of the first node, then the nodes. One quick look.
    public static string Check(Bitmap picture, double[] numbers)
    {
        double[] nodes = new double[numbers.Length - 3];
        Array.Copy(numbers, 3, nodes, 0, nodes.Length);
        double score = Exact(new Light(picture, 1440), nodes, numbers[0], numbers[1] / picture.Height, numbers[2] / picture.Height);
        return string.Format(CultureInfo.InvariantCulture, "{{\"score\":{0:0.000}}}", score);
    }

    // nodes: x, y and kind (0, 1, 2) of every node, from the first of them. Answer: score, screen heights per unit, place of the first node.
    public static string Find(Bitmap picture, double[] nodes)
    {
        int count = nodes.Length / 3;
        Light light = new Light(picture, Coarse);
        Spot[] best = new Spot[Scales];
        Parallel.For(0, Scales, delegate(int index)
        {
            double size = Smallest * Math.Pow(Biggest / Smallest, index / (Scales - 1.0)) * light.Height;
            float[][] maps = new float[3][];
            for (int kind = 0; kind < 3; kind++)
            {
                int[] box = Boxes(Radius[kind] * size);
                float[] map = maps[kind] = new float[light.Width * light.Height];
                for (int y = 0; y < light.Height; y++)
                    for (int x = 0; x < light.Width; x++) map[y * light.Width + x] = light.Disc(x, y, box[0], box[1], box[2]);
            }
            int[] dx = new int[count], dy = new int[count];
            int left = 0, right = 0, top = 0, bottom = 0;
            for (int i = 0; i < count; i++)
            {
                dx[i] = (int)Math.Round(nodes[3 * i] * size);
                dy[i] = (int)Math.Round(nodes[3 * i + 1] * size);
                left = Math.Min(left, dx[i]); right = Math.Max(right, dx[i]);
                top = Math.Min(top, dy[i]); bottom = Math.Max(bottom, dy[i]);
            }
            Spot found = new Spot();
            for (int y = -bottom; y < light.Height - top; y += 2)
                for (int x = -right; x < light.Width - left; x += 2)
                {
                    float total = 0;
                    int seen = 0;
                    for (int i = 0; i < count; i++)
                    {
                        int px = x + dx[i], py = y + dy[i];
                        if (px < 0 || py < 0 || px >= light.Width || py >= light.Height) continue;
                        float value = maps[(int)nodes[3 * i + 2]][py * light.Width + px];
                        if (value < 0) continue;
                        total += value;
                        seen++;
                    }
                    double score = Score(total, seen, count);
                    if (score > found.Score) { found.Score = score; found.Size = size / light.Height; found.X = (double)x / light.Height; found.Y = (double)y / light.Height; }
                }
            best[index] = found;
        });
        Spot top1 = best[0];
        foreach (Spot spot in best) if (spot.Score > top1.Score) top1 = spot;

        // The exact place, on the picture itself.
        Light full = new Light(picture, 1440);
        Spot fine = new Spot { Size = top1.Size, X = top1.X, Y = top1.Y };
        fine.Score = Exact(full, nodes, fine.Size, fine.X, fine.Y);
        double move = 3.0 / Coarse, zoom = 0.02;
        for (int round = 0; round < 60 && move * full.Height > 0.3; round++)
        {
            Spot next = fine;
            for (int a = -1; a <= 1; a++)
                for (int b = -1; b <= 1; b++)
                    for (int c = -1; c <= 1; c++)
                    {
                        Spot spot = new Spot { Size = fine.Size * (1 + c * zoom), X = fine.X + a * move, Y = fine.Y + b * move };
                        spot.Score = Exact(full, nodes, spot.Size, spot.X, spot.Y);
                        if (spot.Score > next.Score) next = spot;
                    }
            if (next == fine) { move /= 2; zoom /= 2; }
            fine = next;
        }
        for (int round = 0; round < 3; round++) fine = Settle(full, nodes, fine);
        return string.Format(CultureInfo.InvariantCulture, "{{\"score\":{0:0.000},\"zoom\":{1:0.0000000},\"x\":{2:0.0},\"y\":{3:0.0}}}",
            fine.Score, fine.Size, fine.X * picture.Height, fine.Y * picture.Height);
    }

    // Every node finds its own disc nearby; the zoom and the place that suit most of them are the answer.
    static Spot Settle(Light light, double[] nodes, Spot spot)
    {
        int count = nodes.Length / 3;
        double size = spot.Size * light.Height, left = spot.X * light.Height, top = spot.Y * light.Height;
        double[] atX = new double[count], atY = new double[count];
        bool[] good = new bool[count];
        for (int i = 0; i < count; i++)
        {
            double radius = Radius[(int)nodes[3 * i + 2]] * size;
            int[] box = Boxes(radius);
            int x = (int)Math.Round(left + nodes[3 * i] * size), y = (int)Math.Round(top + nodes[3 * i + 1] * size), reach = (int)Math.Ceiling(radius / 2);
            double most = 0, weight = 0;
            for (int pass = 0; pass < 2; pass++)
                for (int dy = -reach; dy <= reach; dy++)
                    for (int dx = -reach; dx <= reach; dx++)
                    {
                        double value = light.Contrast(x + dx, y + dy, box[0], box[1], box[2]);
                        if (pass == 0) most = Math.Max(most, value);
                        else if (value > most * 0.93)
                        {
                            weight += 1;
                            atX[i] += x + dx;
                            atY[i] += y + dy;
                        }
                    }
            good[i] = most > 0.4 && weight > 0;
            if (good[i]) { atX[i] /= weight; atY[i] /= weight; }
        }
        for (int round = 0; round < 4; round++)
        {
            double n = 0, sx = 0, sy = 0, su = 0, sv = 0;
            for (int i = 0; i < count; i++)
                if (good[i]) { n++; sx += nodes[3 * i]; sy += nodes[3 * i + 1]; su += atX[i]; sv += atY[i]; }
            if (n < 8) return spot;
            double top2 = 0, bottom2 = 0;
            for (int i = 0; i < count; i++)
                if (good[i])
                {
                    double x = nodes[3 * i] - sx / n, y = nodes[3 * i + 1] - sy / n;
                    top2 += x * (atX[i] - su / n) + y * (atY[i] - sv / n);
                    bottom2 += x * x + y * y;
                }
            size = top2 / bottom2;
            left = su / n - size * sx / n;
            top = sv / n - size * sy / n;
            double[] miss = new double[count];
            double all = 0;
            for (int i = 0; i < count; i++)
                if (good[i])
                {
                    double x = left + nodes[3 * i] * size - atX[i], y = top + nodes[3 * i + 1] * size - atY[i];
                    miss[i] = x * x + y * y;
                    all += miss[i];
                }
            for (int i = 0; i < count; i++) if (good[i] && miss[i] > 1 && miss[i] > 4 * all / n) good[i] = false;
        }
        return new Spot { Score = spot.Score, Size = size / light.Height, X = left / light.Height, Y = top / light.Height };
    }

    // A few nodes at the edge of the screen must not beat the whole branch.
    static double Score(double total, int seen, int count)
    {
        return seen < Math.Min(count, 12) ? 0 : total / (seen + 3);
    }

    static double Exact(Light light, double[] nodes, double size, double x, double y)
    {
        double total = 0;
        int seen = 0, count = nodes.Length / 3;
        size *= light.Height;
        for (int i = 0; i < count; i++)
        {
            int[] box = Boxes(Radius[(int)nodes[3 * i + 2]] * size);
            float value = light.Disc((int)Math.Round(x * light.Height + nodes[3 * i] * size), (int)Math.Round(y * light.Height + nodes[3 * i + 1] * size), box[0], box[1], box[2]);
            if (value < 0) continue;
            total += value;
            seen++;
        }
        return Score(total, seen, count);
    }
}
