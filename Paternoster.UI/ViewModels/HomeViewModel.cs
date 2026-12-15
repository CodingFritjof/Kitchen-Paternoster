using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Windows.Input;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed class HomeViewModel : ViewModelBase
{
    public BackendViewModel Backend { get; }
    private readonly string[] _configuredNames;
    private readonly string _configurationInfo;
    private IReadOnlyList<SlotInfo> _slots = Array.Empty<SlotInfo>();

    public IReadOnlyList<SlotInfo> Slots
    {
        get => _slots;
        private set => SetProperty(ref _slots, value);
    }

    public string SlotConfigurationInfo =>
        Backend.Carousel is { Slots: { } names }
            ? $"{names.Length} Fächer · {Backend.Carousel.RevsPerLoop:0.##} Abtriebsumdrehungen/Umlauf (Modell)"
            : _configurationInfo;

    public HomeViewModel(BackendViewModel backend)
    {
        Backend = backend;
        var defaults = new[] { "Fach 1", "Fach 2", "Fach 3", "Fach 4" };
        var file = Path.Combine(backend.Root, "Ui", "slots.json");
        try
        {
            if (!File.Exists(file))
            {
                _configuredNames = defaults;
                _configurationInfo = "Vier Beispiel-Fächer; Namen über slots.json konfigurierbar.";
            }
            else
            {
                var names = JsonSerializer.Deserialize<string[]>(File.ReadAllText(file));
                if (names == null || names.Length is < 1 or > 32 ||
                    names.Any(n => string.IsNullOrWhiteSpace(n) || n.Length > 40))
                    throw new JsonException("1–32 Fachnamen mit maximal 40 Zeichen erwartet");
                _configuredNames = names;
                _configurationInfo = $"{names.Length} Fächer konfiguriert";
            }
        }
        catch (Exception ex)
        {
            _configuredNames = Array.Empty<string>();
            _configurationInfo = "Fachkonfiguration ungültig: " + ex.Message;
        }
        UpdateSlots();
        Backend.PropertyChanged += OnBackendChanged;
    }

    private void OnBackendChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(BackendViewModel.Carousel) ||
            e.PropertyName == nameof(BackendViewModel.CanMoveToSlot))
            UpdateSlots();
    }

    private void UpdateSlots()
    {
        var position = Backend.Carousel;
        // The simulator is authoritative while online; do not animate using local config alone.
        var names = position?.Slots ?? _configuredNames;
        if (!Slots.Select(slot => slot.Name).SequenceEqual(names))
            Slots = names.Select((name, i) => new SlotInfo(name, i + 1, Backend)).ToArray();
        foreach (var slot in Slots)
        {
            slot.IsDoorSlot = position?.DoorSlot == slot.Number && Backend.DoorReady;
            slot.IsTargetSlot = position?.TargetSlot == slot.Number;
            slot.CanSelect = Backend.CanMoveToSlot;
        }
        OnPropertyChanged(nameof(SlotConfigurationInfo));
    }
}

public sealed partial class SlotInfo : ObservableObject
{
    public string Name { get; }
    public int Number { get; }
    public string Label => Name == $"Fach {Number}" ? Name : $"{Number} · {Name}";
    public ICommand SelectCommand { get; }
    [ObservableProperty] private bool isDoorSlot;
    [ObservableProperty] private bool isTargetSlot;
    [ObservableProperty] private bool canSelect;

    public SlotInfo(string name, int number, BackendViewModel backend)
    {
        Name = name;
        Number = number;
        SelectCommand = new AsyncRelayCommand(() => backend.RequestSlotAsync(Number));
    }
}
