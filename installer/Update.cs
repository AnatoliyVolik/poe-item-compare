using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

// The large parts of the program (Python, both Path of Building copies) with the hash each had when it was built.
// A line of components.txt: name, hash, 1 when the small update package brings this part itself.
sealed class Components
{
    public const string FileName = "components.txt";
    const string Left = "none";  // The hash of a part that the PoE 2 installer leaves out.
    readonly Dictionary<string, string> hashes = new Dictionary<string, string>();
    readonly HashSet<string> included = new HashSet<string>();

    public Components(string text)
    {
        foreach (string line in (text ?? "").Split('\n'))
        {
            string[] parts = line.Trim().Split(' ');
            if (parts.Length != 3) continue;
            hashes[parts[0]] = parts[1];
            if (parts[2] == "1") included.Add(parts[0]);
        }
    }

    public static string Read(string folder)
    {
        string path = Path.Combine(folder, FileName);
        return File.Exists(path) ? File.ReadAllText(path) : "";
    }

    // True when every part the package does not bring is already installed unchanged.
    public bool Fits(Components installed)
    {
        string own;
        return hashes.Count > 0 && hashes.All(pair => included.Contains(pair.Key)
            || (installed.hashes.TryGetValue(pair.Key, out own) && (own == pair.Value || own == Left)));
    }

    // The text to keep after installing: a part that was left out stays so until some package brings it.
    public string After(Components installed)
    {
        return string.Concat(hashes.Select(pair =>
        {
            string own;
            bool known = installed.hashes.TryGetValue(pair.Key, out own);
            bool keep = known && (pair.Value == Left || (own == Left && !included.Contains(pair.Key)));
            return pair.Key + " " + (keep ? own : pair.Value) + " 1\n";
        }));
    }
}

sealed class UpdateOffer
{
    public Version Latest;
    public string Url;  // Null when only the full installer fits.
    public string Sha256;
    public long Size;
}

static class Updater
{
    // GitHub replaces spaces in file names with dots, so the file is named with dots from the start.
    public const string PackageName = "PoE.Item.Compare.Update.exe";
    const long MaxSize = 1536L * 1024 * 1024;

    public static string DownloadBase { get { return AppInfo.ReleasesUrl + "/download/"; } }

    static HttpWebRequest Request(string url)
    {
        ServicePointManager.SecurityProtocol |= SecurityProtocolType.Tls12;
        HttpWebRequest request = (HttpWebRequest)WebRequest.Create(url);
        request.UserAgent = "PoE-Item-Compare/" + AppInfo.Version;
        request.Timeout = 15000;
        request.ReadWriteTimeout = 15000;
        return request;
    }

    static string FetchText(string url)
    {
        using (WebResponse response = Request(url).GetResponse())
        using (StreamReader reader = new StreamReader(response.GetResponseStream(), Encoding.UTF8))
            return reader.ReadToEnd();
    }

    public static Version ParseVersion(string tag)
    {
        Match match = Regex.Match(tag ?? "", "(\\d+(?:\\.\\d+){1,3})");
        Version version;
        return match.Success && Version.TryParse(match.Groups[1].Value, out version) ? version : null;
    }

    // The latest release, or null when there is none.
    public static UpdateOffer Check(string installed)
    {
        string json;
        try { json = FetchText("https://api.github.com/repos/" + AppInfo.Repo + "/releases/latest"); }
        catch (WebException exception)
        {
            HttpWebResponse response = exception.Response as HttpWebResponse;
            if (response != null && response.StatusCode == HttpStatusCode.NotFound) return null;
            throw;
        }
        return Read(json, installed, AppInfo.Version, DownloadBase, FetchText);
    }

    public static UpdateOffer Read(string json, string installed, string current, string downloadBase, Func<string, string> fetch)
    {
        IDictionary<string, object> release = new JavaScriptSerializer { MaxJsonLength = 8 * 1024 * 1024 }
            .DeserializeObject(json) as IDictionary<string, object>;
        object value;
        if (release == null || !release.TryGetValue("tag_name", out value)) return null;
        UpdateOffer offer = new UpdateOffer { Latest = ParseVersion(value as string) };
        if (offer.Latest == null || offer.Latest <= new Version(current)) return offer;
        IDictionary<string, object> package = Asset(release, PackageName, downloadBase);
        IDictionary<string, object> parts = Asset(release, Components.FileName, downloadBase);
        if (package == null || parts == null || !package.TryGetValue("digest", out value)) return offer;
        Match digest = Regex.Match(value as string ?? "", "^sha256:([0-9a-f]{64})$");
        long size = Convert.ToInt64(package["size"]);
        if (!digest.Success || size <= 0 || size > MaxSize) return offer;
        try
        {
            if (!new Components(fetch((string)parts["browser_download_url"])).Fits(new Components(installed))) return offer;
        }
        catch (WebException) { return offer; }
        offer.Url = (string)package["browser_download_url"];
        offer.Sha256 = digest.Groups[1].Value;
        offer.Size = size;
        return offer;
    }

    static IDictionary<string, object> Asset(IDictionary<string, object> release, string name, string downloadBase)
    {
        object assets;
        if (!release.TryGetValue("assets", out assets) || !(assets is IEnumerable)) return null;
        foreach (object item in (IEnumerable)assets)
        {
            IDictionary<string, object> asset = item as IDictionary<string, object>;
            object found, url;
            if (asset != null && asset.TryGetValue("name", out found) && name.Equals(found)
                && asset.TryGetValue("browser_download_url", out url) && url is string
                && ((string)url).StartsWith(downloadBase, StringComparison.Ordinal)) return asset;
        }
        return null;
    }

    // Saves the package only when its size and SHA-256 match what GitHub reports for the release.
    public static void Download(UpdateOffer offer, string path, Action<int> progress)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        try
        {
            using (SHA256 sha = SHA256.Create())
            {
                using (WebResponse response = Request(offer.Url).GetResponse())
                using (Stream input = response.GetResponseStream())
                using (FileStream output = new FileStream(path, FileMode.Create, FileAccess.Write))
                {
                    byte[] buffer = new byte[81920];
                    long done = 0;
                    int count, shown = -1;
                    while ((count = input.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        done += count;
                        if (done > offer.Size) break;
                        output.Write(buffer, 0, count);
                        sha.TransformBlock(buffer, 0, count, null, 0);
                        int percent = (int)(done * 100 / offer.Size);
                        if (percent != shown) { shown = percent; progress(percent); }
                    }
                    sha.TransformFinalBlock(buffer, 0, 0);
                    string actual = BitConverter.ToString(sha.Hash).Replace("-", "").ToLowerInvariant();
                    if (done != offer.Size || actual != offer.Sha256)
                        throw new InvalidDataException(Lang.T("Завантажений файл пошкоджений.", "The downloaded file is damaged.", "Загруженный файл повреждён."));
                }
            }
        }
        catch
        {
            try { File.Delete(path); } catch (IOException) { }
            throw;
        }
    }
}
