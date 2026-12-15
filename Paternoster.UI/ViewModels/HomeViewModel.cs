using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed class HomeViewModel : ViewModelBase
{
    public BackendViewModel Backend { get; }
    public IReadOnlyList<SlotInfo> Slots { get; }
    public string SlotConfigurationInfo { get; }

    public HomeViewModel(BackendViewModel backend)
    {
        Backend = backend;
        var defaults = new[] { "Fach 1", "Fach 2", "Fach 3", "Fach 4" };
        var file = Path.Combine(backend.Root, "Ui", "slots.json");
        try
        {
            if (!File.Exists(file))
            {
                Slots = defaults.Select(n => new SlotInfo(n)).ToArray();
                SlotConfigurationInfo = "Vier Beispiel-Fächer; Namen über slots.json konfigurierbar.";
                return;
            }
            var names = JsonSerializer.Deserialize<string[]>(File.ReadAllText(file));
            if (names == null || names.Length is < 1 or > 32 ||
                names.Any(n => string.IsNullOrWhiteSpace(n) || n.Length > 40))
                throw new JsonException("1–32 Fachnamen mit maximal 40 Zeichen erwartet");
            Slots = names.Select(n => new SlotInfo(n)).ToArray();
            SlotConfigurationInfo = $"{names.Length} Fächer konfiguriert";
        }
        catch (Exception ex)
        {
            Slots = Array.Empty<SlotInfo>();
            SlotConfigurationInfo = "Fachkonfiguration ungültig: " + ex.Message;
        }
    }
}

public sealed record SlotInfo(string Name);
