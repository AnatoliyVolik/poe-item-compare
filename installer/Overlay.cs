using System;
using System.IO;
using System.Runtime.InteropServices;

[assembly: System.Reflection.AssemblyTitle("PoE Item Compare Overlay")]

// The overlay's own process: Python from the runtime folder inside an exe with the program's name and logo,
// so Task Manager does not show a nameless python.exe. The arguments are those of python.exe.
static class OverlayProgram
{
    const uint LoadWithAlteredSearchPath = 8;

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr LoadLibraryEx(string path, IntPtr reserved, uint flags);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern IntPtr AddDllDirectory(string path);

    // Resolves to the library loaded below.
    [DllImport("python314.dll", CallingConvention = CallingConvention.Cdecl)]
    static extern int Py_Main(int count, IntPtr[] arguments);

    [STAThread]
    static int Main(string[] args)
    {
        string own = System.Reflection.Assembly.GetExecutingAssembly().Location;
        string runtime = Path.GetFullPath(Path.Combine(Path.GetDirectoryName(own), "..", "runtime"));
        AddDllDirectory(runtime);
        if (LoadLibraryEx(Path.Combine(runtime, "python314.dll"), IntPtr.Zero, LoadWithAlteredSearchPath) == IntPtr.Zero)
        {
            Console.Error.WriteLine("python314.dll: error " + Marshal.GetLastWin32Error());
            return 1;
        }
        IntPtr[] arguments = new IntPtr[args.Length + 2];  // The last one stays empty, as in C.
        arguments[0] = Marshal.StringToHGlobalUni(own);
        for (int i = 0; i < args.Length; i++) arguments[i + 1] = Marshal.StringToHGlobalUni(args[i]);
        return Py_Main(args.Length + 1, arguments);
    }
}
