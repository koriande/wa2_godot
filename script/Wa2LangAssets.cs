using Godot;
using System;
using System.Collections.Generic;

public static class Wa2LangAssets
{
    // The Chinese patch only replaces these files; everything else in assets/grp is shared.
    private static readonly HashSet<string> LanguageSpecificGfx = new(StringComparer.OrdinalIgnoreCase)
    {
        "T0100", "T0200",
        "sys_00011", "sys_00012", "sys_00015", "sys_00101",
        "sys_01010", "sys_01016", "sys_01022",
        "sys_02031", "sys_02050",
        "sys_03020", "sys_03030", "sys_03040", "sys_03041", "sys_03042",
        "sys_03100", "sys_03101", "sys_03102",
        "sys_03200", "sys_03201", "sys_03210", "sys_03211", "sys_03220", "sys_03221",
        "sys_04021", "sys_05021", "sys_05301", "sys_06021",
        "sys_07020", "sys_07021",
        "sys_1002", "sys_1100", "sys_1101", "sys_1200"
    };

    private static readonly Dictionary<string, Texture2D> JapaneseTextureCache = new();

    /// <summary>
    /// Replaces language-specific textures in an already built scene tree.
    /// assets/grp holds the shared images and the Chinese patch overrides;
    /// assets/grp_jp holds the Japanese versions of the patch-overridden files.
    /// </summary>
    public static void ApplyLanguageResources(Node root, bool japanese)
    {
        if (root == null || !japanese)
        {
            return;
        }
        ApplyNode(root);
        foreach (Node child in root.GetChildren())
        {
            ApplyLanguageResources(child, true);
        }
    }

    private static void ApplyNode(Node node)
    {
        switch (node)
        {
            case TextureRect rect:
                rect.Texture = ReplaceTexture(rect.Texture);
                break;
            case TextureButton button:
                button.TextureNormal = ReplaceTexture(button.TextureNormal);
                button.TexturePressed = ReplaceTexture(button.TexturePressed);
                button.TextureHover = ReplaceTexture(button.TextureHover);
                button.TextureDisabled = ReplaceTexture(button.TextureDisabled);
                button.TextureFocused = ReplaceTexture(button.TextureFocused);
                break;
            case TextureProgressBar bar:
                bar.TextureProgress = ReplaceTexture(bar.TextureProgress);
                break;
        }
    }

    private static Texture2D ReplaceTexture(Texture2D texture)
    {
        if (texture == null)
        {
            return null;
        }
        if (texture is AtlasTexture atlasTexture)
        {
            Texture2D replacement = GetJapaneseReplacement(atlasTexture.Atlas);
            if (replacement != null)
            {
                atlasTexture.Atlas = replacement;
            }
            return texture;
        }
        return GetJapaneseReplacement(texture) ?? texture;
    }

    private static Texture2D GetJapaneseReplacement(Texture2D texture)
    {
        if (texture == null || string.IsNullOrEmpty(texture.ResourcePath))
        {
            return null;
        }
        string path = texture.ResourcePath;
        const string chinesePrefix = "res://assets/grp/";
        if (!path.StartsWith(chinesePrefix, StringComparison.Ordinal))
        {
            return null;
        }
        string fileName = path.GetFile();
        if (!LanguageSpecificGfx.Contains(fileName.GetBaseName()))
        {
            return null;
        }
        string japanesePath = "res://assets/grp_jp/" + fileName;
        if (JapaneseTextureCache.TryGetValue(japanesePath, out Texture2D cached))
        {
            return cached;
        }
        Texture2D loaded = ResourceLoader.Exists(japanesePath)
            ? ResourceLoader.Load<Texture2D>(japanesePath)
            : null;
        if (loaded != null)
        {
            JapaneseTextureCache[japanesePath] = loaded;
        }
        return loaded;
    }
}
