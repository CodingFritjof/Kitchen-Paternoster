using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Linq;
using System.Windows.Input;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;
using Paternoster.Ui.Services;

namespace Paternoster.Ui.ViewModels;

public sealed class HomeViewModel : ViewModelBase
{
    public BackendViewModel Backend { get; }
    private readonly CarouselSettingsStore _store;
    private CarouselSettings _configured = CarouselSettings.Default();
    private string _configurationInfo = "";
    private IReadOnlyList<SlotInfo> _slots = Array.Empty<SlotInfo>();

    public IReadOnlyList<SlotInfo> Slots
    {
        get => _slots;
        private set => SetProperty(ref _slots, value);
    }

    public int ConfiguredDoorCount => Backend.Carousel?.DoorCount ?? _configured.DoorCount;
    public int ConfiguredSlotCount => Backend.Carousel?.Slots?.Length ?? _configured.SlotCount;
    public string DoorTitle => ConfiguredDoorCount == 2 ? "An den Türen" : "An der Tür";
    public string SlotConfigurationInfo =>
        Backend.Carousel is { Slots: { } names } active
            ? $"{names.Length} Fächer · {active.DoorCount} Tür(en) · {active.RevsPerLoop:0.##} Umdr./Umlauf"
            : _configurationInfo;

    public HomeViewModel(BackendViewModel backend, CarouselSettingsStore store)
    {
        Backend = backend;
        _store = store;
        ReloadConfiguration();
        Backend.PropertyChanged += OnBackendChanged;
    }

    public void ReloadConfiguration()
    {
        try
        {
            _configured = _store.Load();
            _configurationInfo = $"{_configured.SlotCount} Fächer · {_configured.DoorCount} Tür(en) konfiguriert";
        }
        catch (Exception ex)
        {
            _configured = CarouselSettings.Default();
            _configurationInfo = "Fachkonfiguration ungültig: " + ex.Message;
        }
        UpdateSlots();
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
        var names = position?.Slots ?? _configured.SlotNames;
        if (!Slots.Select(slot => slot.Name).SequenceEqual(names))
            Slots = names.Select((name, i) => new SlotInfo(name, i + 1, Backend)).ToArray();
        foreach (var slot in Slots)
        {
            slot.IsDoorSlot = position?.IsAtDoor(slot.Number) == true && Backend.DoorReady;
            slot.IsTargetSlot = position?.TargetSlot == slot.Number;
            slot.CanSelect = Backend.CanMoveToSlot;
        }
        OnPropertyChanged(nameof(SlotConfigurationInfo));
        OnPropertyChanged(nameof(ConfiguredDoorCount));
        OnPropertyChanged(nameof(ConfiguredSlotCount));
        OnPropertyChanged(nameof(DoorTitle));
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
