using System;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Avalonia.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.Ui.Services;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

// One instance for the whole application. Movement gates are UI precautions,
// not a substitute for the hardware controller's safety state machine.
public sealed partial class BackendViewModel : ViewModelBase, IDisposable
{
    private static readonly TimeSpan SnapshotTimeout = TimeSpan.FromSeconds(3);
    private static readonly TimeSpan CommandTimeout = TimeSpan.FromSeconds(5);
    private readonly BackendClient _client = new();
    private readonly DispatcherTimer _timer;
    private readonly SemaphoreSlim _write = new(1, 1);
    private BackendSnapshot? _snapshot;
    private bool _reading, _disposed, _online, _stopObserved, _motionRequested, _writing, _stopQueued;
    private string? _pending, _pendingId, _sessionId;
    private DateTimeOffset _sentAt;
    private int _generation;
    private int? _automaticSlot;
    private bool _homeRequested;
    private string _connection = "Warte auf Statusdatei";
    private string _state = "OFFLINE";

    [ObservableProperty] private decimal? commandTargetRpm = 2m;
    [ObservableProperty] private decimal? commandWr8005 = 2m;
    [ObservableProperty] private bool useRawSpeed;
    [ObservableProperty] private string commandStatus = "Noch kein Befehl gesendet";

    public BackendViewModel()
    {
        _timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(250) };
        _timer.Tick += OnTick;
        _timer.Start();
        _ = RefreshAsync();
    }

    public string ModeText => _client.Simulation ? "SIMULATION" : "HARDWARE";
    public string Root => _client.Root;
    public bool IsSimulation => _client.Simulation;
    // Do not infer a real physical position from raw encoder counts.
    public CarouselSnapshot? Carousel => IsOnline && IsSimulation && HasSession && _snapshot?.Simulation == true &&
        _snapshot.Carousel is { IsValid: true } position ? position : null;
    public CarouselFrame? CarouselFrame => Carousel is { } position && _snapshot?.SessionId is { } session
        ? new CarouselFrame(session, position, DoorReady) : null;
    public bool CanMoveToSlot => !ReferenceRunning && !_homeRequested && HasSession && IsHealthy && Carousel?.CanSelect == true &&
        !_motionRequested && !_writing && !_stopQueued && _pending == null;
    private static string DescribeSlot(CarouselSnapshot position, int number)
    {
        var title = $"Fach {number}";
        var name = position.SlotName(number);
        return name == title ? title : $"{title} · {name}";
    }
    public string DoorSlotText => Reference is { Referenced: false } ? "Unbekannt (nicht referenziert)" :
        Carousel is not { } position ? "Unbekannt" :
        position.AccessSlots.All(slot => slot is null) ? "Zwischen zwei Fächern" :
        string.Join("\n", position.AccessSlots.Select((slot, index) => slot is int number
            ? (position.DoorCount == 2 ? $"Tür {index+1}: " : "") + DescribeSlot(position, number)
            : $"Tür {index+1}: nicht ausgerichtet"));
    public string TargetSlotText => Carousel is { TargetSlot: int target } position
        ? DescribeSlot(position, target) : "—";
    public bool CanEditSettings => !ReferenceRunning && !_homeRequested && !_motionRequested &&
        !_writing && !_stopQueued && _pending == null &&
        (!IsOnline || (!IsSimulation ? MeasuredStill && _snapshot?.Wr8005 == 0 :
            IsHealthy && Carousel?.Moving == false));
    public string ConfigurationError => IsOnline ? _snapshot?.ConfigurationError ?? "" : "";
    public bool DoorReady => IsHealthy && Carousel?.ReadyAtDoor == true &&
        !_writing && !_stopQueued && _pending == null && _automaticSlot == null;
    public string DoorStateText => ReferenceRunning ? "Referenzfahrt läuft" :
        Reference is { Referenced: false } ? "Nicht referenziert" :
        Carousel is null ? (IsSimulation ? "Keine Positionsdaten" : Reference?.Referenced == true
            ? "Referenziert · Fachposition nicht kalibriert" : "Referenzfahrt fehlt") :
        HasFault ? "Simulierter Fehler" : Carousel.Moving == true ? "In Bewegung" :
        _writing || _stopQueued || _pending != null ? "Befehl wird verarbeitet" :
        DoorReady ? "Simuliert ausgerichtet" : "Nicht ausgerichtet / gesperrt";
    public string SlotSelectionHint => ReferenceRunning ? "Referenzfahrt läuft · STOP bricht ab." :
        Reference is { Referenced: false } ? "Unter Status die Referenzfahrt starten." :
        !IsSimulation ? "Fachwahl am echten Motor noch nicht kalibriert." :
        Carousel is null ? "Warte auf Positionsdaten des Simulators …" :
        Carousel.TargetSlot != null || _automaticSlot != null ? "Fachfahrt läuft · STOP bricht ab." :
        CanMoveToSlot ? "Fach antippen, um es simuliert zur Tür zu fahren." :
        "Fachwahl vorübergehend gesperrt.";
    public string BackendState => _state;
    public string ConnectionText => _connection;
    public bool IsOnline => _online && IsFresh(_snapshot);
    public bool HasFault => IsOnline && !string.Equals(_snapshot?.FaultText, "none", StringComparison.OrdinalIgnoreCase);
    public string HealthText => HasFault ? "FEHLER" : BackendState;
    public bool IsHealthy => IsOnline && !HasFault;
    public string FaultHex => IsOnline ? _snapshot?.FaultHex ?? "—" : "—";
    public string FaultText => IsOnline ? _snapshot?.FaultText is "none" ? "Kein gemeldeter Fehler" : _snapshot?.FaultText ?? "Unbekannt" : "Nicht verfügbar";
    public string LastUpdate => _snapshot?.TimestampUtc?.ToLocalTime().ToString("HH:mm:ss") ?? "—";
    public string Wr8005 => IsOnline ? _snapshot?.Wr8005?.ToString(CultureInfo.CurrentCulture) ?? "—" : "—";
    public string TargetRpm => FormatRpm(_snapshot?.TargetOutputRpm);
    public string DriverRpm => FormatRpm(_snapshot?.DriverOutputRpm);
    public string EncoderRpm => FormatRpm(_snapshot?.EncoderRpm);
    public string RpmDifference => IsOnline && _snapshot?.DriverOutputRpm is double driver && _snapshot.EncoderRpm is double encoder
        ? (Math.Abs(driver) - Math.Abs(encoder)).ToString("F2", CultureInfo.CurrentCulture) : "—";
    public string EncoderCounts => IsOnline ? _snapshot?.EncoderCounts?.ToString(CultureInfo.CurrentCulture) ?? "—" : "—";
    public string IndexCount => IsOnline ? _snapshot?.IndexCount?.ToString(CultureInfo.CurrentCulture) ?? "—" : "—";
    public string Direction => !IsOnline ? "—" : _snapshot?.Direction switch
    {
        "FWD" => "Vorwärts", "REV" => "Rückwärts", _ => "Unbekannt"
    };
    public string LastCommandInfo => IsOnline ? _snapshot?.LastCommandInfo ?? "—" : "—";
    public string Warnings => !IsOnline ? "—" : _snapshot?.Warnings is { Length: > 0 } warnings ? string.Join("\n", warnings) : "Keine gemeldet";
    private bool MeasuredStill => _snapshot?.DriverOutputRpm is double driver && _snapshot.EncoderRpm is double encoder
        && Math.Abs(driver) <= 0.1 && Math.Abs(encoder) <= 0.1;
    public string MovementText => !IsOnline ? "Bewegung unbekannt" :
        MeasuredStill ? "Keine Drehzahl gemessen" : "Drehzahl gemessen";
    private bool ValidRpm => CommandTargetRpm is >= 0.5m and <= 20m;
    private bool ValidRaw => CommandWr8005 is >= 1m and <= 20m && CommandWr8005 == decimal.Truncate(CommandWr8005.Value);
    private bool HasSession => !string.IsNullOrEmpty(_snapshot?.SessionId);
    private HomingSnapshot? Reference => IsOnline ? _snapshot?.Homing : null;
    public bool ReferenceRunning => Reference?.Active == true;
    public bool CanHome => IsHealthy && HasSession && Reference is { Available: true, CanStart: true, Active: false }
        && !_homeRequested && !_motionRequested && !_writing && !_stopQueued && _pending == null;
    private bool ManualAllowed => _snapshot?.ManualAllowed == true || (IsSimulation && _snapshot?.ManualAllowed == null);
    public string ReferenceStateText => Reference?.State switch
    {
        "unreferenced" => "Nicht referenziert",
        "clearing" => "Magnet verlassen",
        "seeking" => "Referenzmarke suchen",
        "settling" => "Stillstand prüfen",
        "referenced" => "Referenziert",
        "cancelled" => "Abgebrochen",
        "error" => "Referenzfehler",
        _ => "Unbekannt"
    };
    public string ReferenceDetail => Reference is not { } h ? "Keine aktuellen Referenzdaten" :
        !h.Available ? "Sensorüberwachung – Referenzfahrt nicht freigegeben" : h.Detail ?? "—";
    public string ReferenceSensorText => Reference?.SensorActive switch
    {
        true => "Magnet erkannt", false => "Keine Marke", _ => "Unbekannt / instabil"
    };
    public string DoorInputsText => !IsOnline || _snapshot?.DoorInputs is not { Length: > 0 } inputs
        ? "Unbekannt" : string.Join(" · ", inputs.Select((closed, i) => $"Tür {i+1}: {(closed ? "geschlossen" : "offen / nicht bestätigt")}"));
    public string ReferenceProgressText => Reference is { Available: true } h
        ? $"{h.ElapsedSeconds:0.0} / {h.TimeoutSeconds:0} s · {h.TravelCounts:0} / {h.MaxCounts:0} Counts" : "—";
    public string ReferenceCountsText => Reference is { Referenced: true, RelativeCounts: double relative } h
        ? $"{relative:0} Counts (Nullpunkt {h.OriginCounts:0})" : "—";
    public string InvalidTransitionsText => IsOnline ? _snapshot?.EncoderInvalidTransitions?.ToString() ?? "—" : "—";
    private bool AutomaticMove => _automaticSlot != null || Carousel?.TargetSlot != null || ReferenceRunning || _homeRequested;
    private bool CanStart => ManualAllowed && !AutomaticMove && HasSession && IsHealthy && _stopObserved && !_motionRequested && !_writing
        && !_stopQueued && _pending == null && MeasuredStill && _snapshot?.Wr8005 == 0;
    public bool CanStartManual => CanStart && ValidRpm;
    public bool CanStartTest => CanStart && (UseRawSpeed ? ValidRaw : ValidRpm);
    public bool CanSetRpm => ManualAllowed && !AutomaticMove && HasSession && IsHealthy && _motionRequested && !_writing && !_stopQueued && _pending == null && ValidRpm;
    public bool CanSetRaw => ManualAllowed && !AutomaticMove && HasSession && IsHealthy && _motionRequested && !_writing && !_stopQueued && _pending == null && ValidRaw;
    public string MotionHint => !IsHealthy ? "Bewegung gesperrt: Status oder Fehler prüfen." :
        !HasSession ? "Backend-Protokoll veraltet: Console und UI gemeinsam aktualisieren." :
        _stopQueued || _writing || _pending != null ? "Warte auf Backend-Meldung … STOP bleibt verfügbar." :
        ReferenceRunning || _homeRequested ? "Referenzfahrt – STOP bricht ab." :
        AutomaticMove ? "Simulierte Fachfahrt – STOP bricht ab." :
        !ManualAllowed ? "Manuelle Fahrt gesperrt (Hardware: nur entkoppelter Prüfstand)." :
        _motionRequested ? "Fahrbefehl gesendet. Vor Richtungswechsel STOP drücken." :
        !_stopObserved || !MeasuredStill || _snapshot?.Wr8005 != 0 ? "Zuerst STOP drücken und Stillstand prüfen." :
        "Fahrtrichtung wählen. Maschine dabei beaufsichtigen.";

    private string FormatRpm(double? value) => IsOnline ? value?.ToString("F2", CultureInfo.CurrentCulture) ?? "—" : "—";

    private static bool IsFresh(BackendSnapshot? snapshot)
    {
        if (snapshot?.TimestampUtc is not DateTimeOffset time) return false;
        var age = DateTimeOffset.UtcNow - time;
        return age >= TimeSpan.FromSeconds(-1) && age <= SnapshotTimeout;
    }

    private static bool Complete(BackendSnapshot snapshot) =>
        snapshot.Wr8005.HasValue &&
        snapshot.TargetOutputRpm is double target && double.IsFinite(target) &&
        snapshot.DriverOutputRpm is double driver && double.IsFinite(driver) &&
        snapshot.EncoderRpm is double encoder && double.IsFinite(encoder) &&
        !string.IsNullOrWhiteSpace(snapshot.FaultText);

    private async void OnTick(object? sender, EventArgs e)
    {
        if (_reading && !IsFresh(_snapshot))
        {
            _online = false; _state = "VERALTET"; _connection = "Keine aktuellen Daten.";
            _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false;
            NotifyState();
        }
        await RefreshAsync();
    }

    [RelayCommand]
    private async Task RefreshAsync()
    {
        if (_reading || _disposed) return;
        _reading = true;
        try
        {
            _snapshot = await _client.ReadAsync();
            _online = false;
            if (_snapshot.Simulation != _client.Simulation)
            {
                _state = "MODUSFEHLER";
                _connection = "Hardware-/Simulationsmodus passt nicht zur Statusdatei.";
            }
            else if (!IsFresh(_snapshot))
            {
                _state = "VERALTET";
                _connection = "Keine aktuellen Daten (älter als 3 s oder falsche Systemzeit).";
            }
            else if (!string.Equals(_snapshot.BackendState, "online", StringComparison.OrdinalIgnoreCase))
            {
                _state = _snapshot.BackendState?.ToUpperInvariant() ?? "UNBEKANNT";
                _connection = _snapshot.ConnectionText ?? "Backend nicht bereit";
            }
            else if (!Complete(_snapshot))
            {
                _state = "DATENFEHLER";
                _connection = "Statusdaten unvollständig.";
            }
            else
            {
                _online = true;
                _state = "ONLINE";
                _connection = _snapshot.ConnectionText ?? "Backend verbunden";
            }
        }
        catch (FileNotFoundException)
        {
            _online = false; _state = "OFFLINE"; _connection = "Statusdatei fehlt.";
        }
        catch (DirectoryNotFoundException)
        {
            _online = false; _state = "OFFLINE"; _connection = "Statusverzeichnis fehlt.";
        }
        catch (Exception ex)
        {
            _online = false; _state = "DATENFEHLER"; _connection = ex.Message;
        }
        finally
        {
            _reading = false;
        }

        if (_sessionId != _snapshot?.SessionId)
        {
            _sessionId = _snapshot?.SessionId;
            _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false;
            if (_pending != null)
            {
                _pending = null;
                CommandStatus = "Backend-Sitzung gewechselt – STOP auslösen.";
            }
        }

        if (!IsHealthy)
        {
            _stopObserved = false;
            _motionRequested = false;
            _automaticSlot = null; _homeRequested = false;
            if (_pending != null && _pending != "stop")
            {
                CommandStatus = "Status/Fehler während Befehl – STOP auslösen.";
                _pending = null;
            }
        }

        // An ACK confirms processing, not a physical stop or safe movement.
        if (_pending is string pending && !_writing && !_stopQueued)
        {
            if (IsOnline && _snapshot?.TimestampUtc >= _sentAt && _snapshot.LastCommandId == _pendingId)
            {
                var info = _snapshot.LastCommandInfo ?? "";
                if (_snapshot.LastCommandResult == "error")
                {
                    _pending = null; _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false;
                    CommandStatus = info;
                }
                else if (_snapshot.LastCommandResult == "ok")
                {
                    if (pending != "stop" || (MeasuredStill && _snapshot.Wr8005 == 0))
                    {
                        _pending = null;
                        if (pending == "stop") _stopObserved = IsHealthy;
                        CommandStatus = "Backend verarbeitet: " + info;
                    }
                }
            }
            if (_pending != null && DateTimeOffset.UtcNow - _sentAt > CommandTimeout)
            {
                _pending = null; _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false;
                CommandStatus = "Keine passende Backend-Meldung – Zustand prüfen und STOP auslösen.";
            }
        }
        // The simulator can complete a position request long after its ACK.
        // Never translate this into a real hardware-ready condition.
        if (_automaticSlot is int requested && _pending == null && !_writing &&
            !_stopQueued && IsHealthy && Carousel is { TargetSlot: null, CanSelect: true } position)
        {
            _automaticSlot = null; _homeRequested = false;
            _motionRequested = false;
            _stopObserved = MeasuredStill && _snapshot?.Wr8005 == 0;
            CommandStatus = position.ReadyAtDoor == true && position.IsAtDoor(requested)
                ? $"Simulation: Fach {requested} erreicht."
                : "Simulation: Fachfahrt beendet, Zielfach nicht erreicht.";
        }
        if (_homeRequested && _pending == null && !_writing && !_stopQueued && IsHealthy &&
            Reference is { Active: false } home)
        {
            _homeRequested = false;
            _motionRequested = false;
            _stopObserved = MeasuredStill && _snapshot?.Wr8005 == 0;
            CommandStatus = home.Referenced ? "Referenzfahrt abgeschlossen." : "Referenzfahrt beendet: " + home.Detail;
        }
        NotifyState();
    }

    private void NotifyState()
    {
        foreach (var property in new[] { nameof(BackendState), nameof(ConnectionText), nameof(IsOnline),
            nameof(HasFault), nameof(HealthText), nameof(IsHealthy), nameof(FaultHex), nameof(FaultText),
            nameof(LastUpdate), nameof(Wr8005), nameof(TargetRpm), nameof(DriverRpm), nameof(EncoderRpm),
            nameof(RpmDifference), nameof(EncoderCounts), nameof(IndexCount), nameof(Direction),
            nameof(LastCommandInfo), nameof(Warnings), nameof(MovementText), nameof(MotionHint),
            nameof(CanStartManual), nameof(CanStartTest), nameof(CanSetRpm), nameof(CanSetRaw),
            nameof(Carousel), nameof(CarouselFrame), nameof(CanMoveToSlot), nameof(DoorSlotText),
            nameof(TargetSlotText), nameof(DoorReady), nameof(DoorStateText), nameof(SlotSelectionHint),
            nameof(CanEditSettings), nameof(ConfigurationError), nameof(CanHome), nameof(ReferenceRunning),
            nameof(ReferenceStateText), nameof(ReferenceDetail), nameof(ReferenceSensorText),
            nameof(DoorInputsText), nameof(ReferenceProgressText), nameof(ReferenceCountsText), nameof(InvalidTransitionsText) })
            OnPropertyChanged(property);
    }

    partial void OnCommandTargetRpmChanged(decimal? value) => NotifyState();
    partial void OnCommandWr8005Changed(decimal? value) => NotifyState();
    partial void OnUseRawSpeedChanged(bool value) => NotifyState();

    [RelayCommand] private Task StartForwardAsync() => CanStartManual ? SendMotionAsync("start_forward", false) : Task.CompletedTask;
    [RelayCommand] private Task StartReverseAsync() => CanStartManual ? SendMotionAsync("start_reverse", false) : Task.CompletedTask;
    [RelayCommand] private Task StartTestForwardAsync() => CanStartTest ? SendMotionAsync("start_forward", UseRawSpeed) : Task.CompletedTask;
    [RelayCommand] private Task StartTestReverseAsync() => CanStartTest ? SendMotionAsync("start_reverse", UseRawSpeed) : Task.CompletedTask;
    [RelayCommand] private Task SetRpmAsync() => CanSetRpm ? SendMotionAsync("set_target_rpm", false) : Task.CompletedTask;
    [RelayCommand] private Task SetRawAsync() => CanSetRaw ? SendMotionAsync("set_raw", true) : Task.CompletedTask;

    [RelayCommand] private Task HomeAsync() => CanHome ? SendMotionAsync("home", false) : Task.CompletedTask;

    public Task RequestSlotAsync(int slot) => CanMoveToSlot && Carousel?.Slots is { } names &&
        slot >= 1 && slot <= names.Length ? SendMotionAsync("move_to_slot", false, slot) : Task.CompletedTask;

    private async Task SendMotionAsync(string action, bool rawMode, int? slot = null)
    {
        var generation = _generation;
        var session = _snapshot?.SessionId;
        int raw = slot != null || action == "home" ? 0 : rawMode ? (int)CommandWr8005!.Value : 0;
        decimal rpm = slot != null || rawMode || action == "home" ? 0 : CommandTargetRpm!.Value;
        _automaticSlot = slot;
        _homeRequested = action == "home";
        _stopObserved = false;
        _motionRequested = true;
        _writing = true;
        NotifyState();
        await _write.WaitAsync();
        try
        {
            if (generation != _generation || !IsHealthy || _stopQueued || session != _snapshot?.SessionId)
            {
                if (generation == _generation) { _motionRequested = false; _automaticSlot = null; _homeRequested = false; }
                return;
            }
            await WriteAsync(action, raw, rpm, generation, session, slot);
        }
        finally
        {
            _writing = false;
            _write.Release();
            NotifyState();
        }
    }

    [RelayCommand]
    private async Task StopAsync()
    {
        // Supersede any queued movement; STOP is available even when telemetry is stale.
        var generation = ++_generation;
        _stopQueued = true; _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false; _pending = null;
        CommandStatus = "STOP wird geschrieben …";
        NotifyState();
        await _write.WaitAsync();
        try
        {
            await WriteAsync("stop", 0, 0, generation, _snapshot?.SessionId);
        }
        finally
        {
            _stopQueued = false;
            _write.Release();
            NotifyState();
        }
    }

    private async Task WriteAsync(string action, int raw, decimal rpm, int generation, string? session, int? slot = null)
    {
        var time = DateTimeOffset.UtcNow;
        var id = Guid.NewGuid().ToString("N");
        try
        {
            await _client.WriteAsync(action, raw, rpm, time, id, session, slot);
            if (generation == _generation)
            {
                _sentAt = time;
                _pending = action;
                _pendingId = id;
                CommandStatus = action == "stop" ? "STOP geschrieben – Stillstand prüfen!" :
                    "Befehl geschrieben – warte auf Backend-Meldung.";
            }
        }
        catch (Exception ex)
        {
            if (generation == _generation)
            {
                _pending = null; _stopObserved = false; _motionRequested = false; _automaticSlot = null; _homeRequested = false;
                CommandStatus = "Schreibfehler: " + ex.Message;
            }
        }
    }

    public void Dispose()
    {
        _disposed = true;
        _timer.Stop();
        _timer.Tick -= OnTick;
        // Never send a movement command on exit. A process close is not a safety stop.
    }
}
