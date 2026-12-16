using System;
using System.ComponentModel;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.Ui.Services;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed partial class SettingsViewModel : ViewModelBase
{
    public BackendViewModel Backend { get; }
    private readonly CarouselSettingsStore _store;
    private readonly Action _onSaved, _back;
    private CarouselSettings? _saved;
    private bool _loading, _saving;

    [ObservableProperty] private decimal? slotCount = 8;
    [ObservableProperty] private bool twoDoors;
    [ObservableProperty] private decimal? revsPerLoop = 2;
    [ObservableProperty] private string namesText = string.Join("\n", CarouselSettings.Default().SlotNames);
    [ObservableProperty] private string saveStatus = "";

    public SettingsViewModel(BackendViewModel backend, CarouselSettingsStore store, Action onSaved, Action back)
    {
        Backend = backend;
        _store = store;
        _onSaved = onSaved;
        _back = back;
        Backend.PropertyChanged += OnBackendChanged;
    }

    private void OnBackendChanged(object? sender, PropertyChangedEventArgs e)
    {
        if (e.PropertyName is nameof(BackendViewModel.Carousel) or nameof(BackendViewModel.CanEditSettings)
            or nameof(BackendViewModel.ConfigurationError))
        {
            OnPropertyChanged(nameof(CanSave));
            OnPropertyChanged(nameof(AppliedText));
            OnPropertyChanged(nameof(EditHint));
        }
    }

    private string[] Names() => NamesText.Replace("\r", "").Split('\n').Select(n => n.Trim()).ToArray();

    private CarouselSettings Draft()
    {
        if (SlotCount is not decimal count || count < 1 || count > 32 || count != decimal.Truncate(count))
            throw new InvalidDataException("Fachanzahl muss eine ganze Zahl zwischen 1 und 32 sein.");
        if (RevsPerLoop is not decimal ratio)
            throw new InvalidDataException("Modellübersetzung fehlt.");
        var result = new CarouselSettings
        {
            SlotCount = (int)count, DoorCount = TwoDoors ? 2 : 1,
            SlotNames = Names(), RevsPerLoop = ratio
        };
        result.Validate();
        return result;
    }

    public string ValidationText
    {
        get
        {
            try { Draft(); return ""; }
            catch (Exception ex) { return ex.Message; }
        }
    }

    public bool CanSave => !_saving && Backend.CanEditSettings && ValidationText.Length == 0;
    public string EditHint => !Backend.IsSimulation ? "Änderungen nur im Stillstand. Türanzahl muss den angeschlossenen Kontakten entsprechen; Backend danach neu starten." :
        !Backend.CanEditSettings ? "Speichern erst bei stillstehender Simulation möglich." :
        "Beim Ändern der Fachanzahl oder Übersetzung startet das Modell neu bei Fach 1. Keine Motorbewegung.";
    public string AppliedText
    {
        get
        {
            if (!Backend.IsSimulation)
                return "Hardware: reale Position und Türfreigabe noch nicht kalibriert.";
            if (Backend.ConfigurationError.Length != 0) return Backend.ConfigurationError;
            if (Backend.Carousel is not { Slots: { } names } active) return "Simulator nicht online – Übernahme beim nächsten Start.";
            var info = $"Aktiv: {names.Length} Fächer · {active.DoorCount} Tür(en)";
            if (_saved != null && (!names.SequenceEqual(_saved.SlotNames) ||
                active.DoorCount != _saved.DoorCount ||
                Math.Abs((active.RevsPerLoop ?? 0) - (double)_saved.RevsPerLoop) > 1e-8))
                info += " · gespeicherte Einstellungen noch nicht aktiv";
            return info;
        }
    }

    [RelayCommand]
    public void Reload()
    {
        _loading = true;
        try
        {
            var settings = _store.Load();
            if (!_store.HasSettingsFile && Backend.Carousel is { Slots: { } names } live)
                settings = new CarouselSettings
                {
                    SlotCount = names.Length, SlotNames = names, DoorCount = live.DoorCount,
                    RevsPerLoop = (decimal)(live.RevsPerLoop ?? 2)
                };
            _saved = settings;
            SetDraft(settings);
            SaveStatus = "";
        }
        catch (Exception ex)
        {
            _saved = null;
            SetDraft(CarouselSettings.Default());
            SaveStatus = "Einstellungen konnten nicht gelesen werden: " + ex.Message;
        }
        finally
        {
            _loading = false;
            Changed();
        }
    }

    private void SetDraft(CarouselSettings settings)
    {
        SlotCount = settings.SlotCount;
        TwoDoors = settings.DoorCount == 2;
        RevsPerLoop = settings.RevsPerLoop;
        NamesText = string.Join("\n", settings.SlotNames);
    }

    partial void OnSlotCountChanged(decimal? value)
    {
        if (!_loading && value is decimal count && count >= 1 && count <= 32 && count == decimal.Truncate(count))
        {
            var existing = Names();
            NamesText = string.Join("\n", Enumerable.Range(1, (int)count).Select(i =>
                i <= existing.Length && existing[i-1].Length > 0 ? existing[i-1] : $"Fach {i}"));
        }
        Edited();
    }

    partial void OnTwoDoorsChanged(bool value) => Edited();
    partial void OnRevsPerLoopChanged(decimal? value) => Edited();
    partial void OnNamesTextChanged(string value) => Edited();

    private void Edited()
    {
        if (!_loading) SaveStatus = "Ungespeicherte Änderungen.";
        Changed();
    }

    private void Changed()
    {
        if (_loading) return;
        OnPropertyChanged(nameof(ValidationText));
        OnPropertyChanged(nameof(CanSave));
        OnPropertyChanged(nameof(AppliedText));
    }

    [RelayCommand]
    private async Task SaveAsync()
    {
        if (!CanSave) return;
        _saving = true;
        OnPropertyChanged(nameof(CanSave));
        try
        {
            var settings = Draft();
            await _store.SaveAsync(settings);
            _saved = settings;
            _onSaved();
            SaveStatus = "Einstellungen gespeichert.";
        }
        catch (Exception ex)
        {
            SaveStatus = "Speichern fehlgeschlagen: " + ex.Message;
        }
        finally
        {
            _saving = false;
            Changed();
        }
    }

    [RelayCommand] private void Back() => _back();
}
