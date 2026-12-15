using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading.Tasks;

namespace Paternoster.Ui.Services;

public sealed class CarouselSettings
{
    public int SlotCount { get; init; }
    public int DoorCount { get; init; }
    public string[] SlotNames { get; init; } = Array.Empty<string>();
    public decimal RevsPerLoop { get; init; }

    public static CarouselSettings Default() => new()
    {
        SlotCount = 8, DoorCount = 1, RevsPerLoop = 2,
        SlotNames = Enumerable.Range(1, 8).Select(i => $"Fach {i}").ToArray()
    };

    public void Validate()
    {
        if (SlotCount is < 1 or > 32 || SlotNames == null || SlotNames.Length != SlotCount ||
            SlotNames.Any(n => string.IsNullOrWhiteSpace(n) || n.Length > 40))
            throw new InvalidDataException("1–32 Fächer, je ein Name mit maximal 40 Zeichen.");
        if (DoorCount is < 1 or > 2 || DoorCount > SlotCount)
            throw new InvalidDataException("Eine oder zwei Türen, mindestens ein Fach pro Tür.");
        if (RevsPerLoop is < .25m or > 100m)
            throw new InvalidDataException("Modellübersetzung: 0,25–100 Umdrehungen/Umlauf.");
    }
}

// Separate configuration from the command channel. Hardware mode stores
// metadata only; the simulator consumes this file while stationary.
public sealed class CarouselSettingsStore(string root)
{
    private static readonly JsonSerializerOptions JsonOptions = new() { WriteIndented = true };
    public string FilePath { get; } = Path.Combine(root, "Ui", "carousel_settings.json");
    public bool HasSettingsFile => File.Exists(FilePath);

    public CarouselSettings Load()
    {
        CarouselSettings settings;
        if (HasSettingsFile)
        {
            settings = JsonSerializer.Deserialize<CarouselSettings>(File.ReadAllText(FilePath))
                ?? throw new JsonException("Leere Einstellungen");
        }
        else
        {
            var legacy = Path.Combine(root, "Ui", "slots.json");
            if (!File.Exists(legacy)) return CarouselSettings.Default();
            var names = JsonSerializer.Deserialize<string[]>(File.ReadAllText(legacy))
                ?? throw new JsonException("Leere Fachliste");
            settings = new CarouselSettings { SlotCount = names.Length, DoorCount = 1, SlotNames = names, RevsPerLoop = 2 };
        }
        settings.Validate();
        return settings;
    }

    public async Task SaveAsync(CarouselSettings settings)
    {
        settings.Validate();
        Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
        var temporary = FilePath + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            await File.WriteAllTextAsync(temporary, JsonSerializer.Serialize(settings, JsonOptions));
            File.Move(temporary, FilePath, overwrite: true);
        }
        finally
        {
            if (File.Exists(temporary)) File.Delete(temporary);
        }
    }
}
