using Godot;
using System;
using System.IO;

public static class Wa2GamePath
{
    private const string SettingsPath = "user://wa2_paths.cfg";
    private const string Section = "game";
    private const string Key = "resource_path";

    private static readonly string[] RequiredPaks =
    {
        "BGM.PAK",
        "IC/BGM.PAK",
        "IC/bak.pak",
        "IC/grp.pak",
        "IC/char.pak",
        "IC/VOICE.PAK",
        "IC/SE.PAK",
        "bak.pak",
        "grp.pak",
        "char.pak",
        "VOICE.PAK",
        "SE.PAK"
    };

    public static string LoadSavedPath()
    {
        ConfigFile config = new();
        if (config.Load(SettingsPath) != Error.Ok)
        {
            return "";
        }
        return Normalize(config.GetValue(Section, Key, "").AsString());
    }

    public static void SavePath(string path)
    {
        path = Normalize(path);
        if (string.IsNullOrEmpty(path))
        {
            return;
        }
        ConfigFile config = new();
        config.SetValue(Section, Key, path);
        Error error = config.Save(SettingsPath);
        if (error != Error.Ok)
        {
            GD.PushWarning($"Unable to save game resource path: {error}");
        }
    }

    public static string Normalize(string path)
    {
        if (string.IsNullOrWhiteSpace(path))
        {
            return "";
        }
        try
        {
            path = Path.GetFullPath(path.Trim().Trim('"')).Replace('\\', '/');
            if (!path.EndsWith("/", StringComparison.Ordinal))
            {
                path += "/";
            }
            return path;
        }
        catch (Exception)
        {
            return "";
        }
    }

    public static bool IsValidGameFolder(string path, Wa2EngineMain.Language language, out string missingFile)
    {
        missingFile = "";
        string root = Normalize(path);
        if (string.IsNullOrEmpty(root) || !Directory.Exists(root))
        {
            missingFile = "目录不存在";
            return false;
        }
        foreach (string relativePath in RequiredPaks)
        {
            if (!File.Exists(Path.Combine(root, relativePath)))
            {
                missingFile = relativePath;
                return false;
            }
        }
        string scriptPak = language == Wa2EngineMain.Language.JP ? "script.pak" : "ck-gal.pak";
        if (!File.Exists(Path.Combine(root, scriptPak)))
        {
            missingFile = scriptPak;
            return false;
        }
        return true;
    }

    public static string GetDialogStartDir()
    {
        string saved = LoadSavedPath();
        if (!string.IsNullOrEmpty(saved) && Directory.Exists(saved))
        {
            return saved;
        }
        string home = System.Environment.GetFolderPath(System.Environment.SpecialFolder.UserProfile);
        if (string.IsNullOrEmpty(home))
        {
            home = OS.GetSystemDir(OS.SystemDir.Documents);
        }
        if (string.IsNullOrEmpty(home))
        {
            return "";
        }
        string games = Path.Combine(home, "Games");
        return Directory.Exists(games) ? games : home;
    }
}
