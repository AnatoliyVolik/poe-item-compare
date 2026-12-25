// Shared by the launcher and the setup. Bump Version for every GitHub release (tag v<Version>).
[assembly: System.Reflection.AssemblyProduct("PoE Item Compare")]
[assembly: System.Reflection.AssemblyVersion(AppInfo.Version)]

static class AppInfo
{
    public const string Version = "1.9.10";
    public const string Repo = "AnatoliyVolik/poe-item-compare";
    public const string ReleasesUrl = "https://github.com/" + Repo + "/releases";
}
