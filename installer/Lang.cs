using System;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;

// Interface language of the launcher and the setup. The overlay keeps the choice in ui.json.
static class Lang
{
    static int index = FromCode(CultureInfo.CurrentUICulture.TwoLetterISOLanguageName);

    static int FromCode(string code)
    {
        return code == "uk" ? 0 : code == "ru" ? 2 : 1;
    }

    public static string T(string ukrainian, string english, string russian)
    {
        return index == 0 ? ukrainian : index == 1 ? english : russian;
    }

    // Same rule as settings.py: no file means the Windows language, a file without a language means Ukrainian.
    public static void Load(string settingsPath)
    {
        try
        {
            if (!File.Exists(settingsPath)) return;
            Match match = Regex.Match(File.ReadAllText(settingsPath), "\"language\"\\s*:\\s*\"(uk|en|ru)\"");
            index = match.Success ? FromCode(match.Groups[1].Value) : 0;
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
