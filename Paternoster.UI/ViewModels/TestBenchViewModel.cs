using System;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using Avalonia.Threading;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class TestBenchViewModel : ViewModelBase
{
    private readonly DispatcherTimer _timer;
    private readonly string _statusFile = "../tmp/Console/paternoster_status.json";
    private readonly string _commandFile = "../tmp/Ui/paternoster_command.json";

    [ObservableProperty] private string title = "Testbench";
    [ObservableProperty] private string connectionText = "Warte auf Backend...";
    [ObservableProperty] private string backendState = "offline";
    [ObservableProperty] private int wr8005;
    [ObservableProperty] private double targetOutputRpm;
    [ObservableProperty] private double driverOutputRpm;
    [ObservableProperty] private double encoderRpm;
    [ObservableProperty] private int encoderCounts;
    [ObservableProperty] private int indexCount;
    [ObservableProperty] private string direction = "UNK";
    [ObservableProperty] private string faultHex = "0x0000";
    [ObservableProperty] private string faultText = "none";
    [ObservableProperty] private int commandWr8005 = 8;
    [ObservableProperty] private double commandTargetRpm = 2.0;
    [ObservableProperty] private string commandStatus = "Bereit";
    [ObservableProperty] private DateTimeOffset? lastUpdateUtc;

    public TestBenchViewModel()
    {
        _timer = new DispatcherTimer
        {
            Interval = TimeSpan.FromMilliseconds(250)
        };
        _timer.Tick += (_, _) => LoadSnapshot();
        _timer.Start();
    }

    private void LoadSnapshot()
    {
        try
        {
            if (!File.Exists(_statusFile))
            {
                BackendState = "offline";
                ConnectionText = $"Statusdatei fehlt: {_statusFile}";
                return;
            }

            var json = File.ReadAllText(_statusFile);
            var snapshot = JsonSerializer.Deserialize<TestBenchSnapshot>(json);
            if (snapshot is null)
            {
                BackendState = "offline";
                ConnectionText = "Statusdatei leer oder ungültig";
                return;
            }

            BackendState = snapshot.BackendState ?? "online";
            ConnectionText = snapshot.ConnectionText ?? "Backend verbunden";
            Wr8005 = snapshot.Wr8005;
            TargetOutputRpm = snapshot.TargetOutputRpm;
            DriverOutputRpm = snapshot.DriverOutputRpm;
            EncoderRpm = snapshot.EncoderRpm;
            EncoderCounts = snapshot.EncoderCounts;
            IndexCount = snapshot.IndexCount;
            Direction = snapshot.Direction ?? "UNK";
            FaultHex = snapshot.FaultHex ?? "0x0000";
            FaultText = snapshot.FaultText ?? "none";
            LastUpdateUtc = snapshot.TimestampUtc;
        }
        catch (Exception ex)
        {
            BackendState = "error";
            ConnectionText = ex.Message;
        }
    }

    [RelayCommand]
    private void RefreshNow()
    {
        LoadSnapshot();
        CommandStatus = "Status aktualisiert";
    }

    [RelayCommand]
    private async Task StartForwardAsync()
    {
        await WriteCommandAsync(new UiCommand("start_forward", CommandWr8005, CommandTargetRpm));
    }

    [RelayCommand]
    private async Task StartReverseAsync()
    {
        await WriteCommandAsync(new UiCommand("start_reverse", CommandWr8005, CommandTargetRpm));
    }

    [RelayCommand]
    private async Task StopAsync()
    {
        await WriteCommandAsync(new UiCommand("stop", CommandWr8005, CommandTargetRpm));
    }

    [RelayCommand]
    private async Task SetRawAsync()
    {
        await WriteCommandAsync(new UiCommand("set_raw", CommandWr8005, CommandTargetRpm));
    }

    [RelayCommand]
    private async Task SetTargetRpmAsync()
    {
        await WriteCommandAsync(new UiCommand("set_target_rpm", CommandWr8005, CommandTargetRpm));
    }

    private async Task WriteCommandAsync(UiCommand cmd)
    {
        try
        {
            cmd.TimestampUtc = DateTimeOffset.UtcNow;
            var json = JsonSerializer.Serialize(cmd, new JsonSerializerOptions { WriteIndented = true });
            await File.WriteAllTextAsync(_commandFile, json);
            CommandStatus = $"Befehl geschrieben: {cmd.Action}";
        }
        catch (Exception ex)
        {
            CommandStatus = $"Fehler: {ex.Message}";
        }
    }

    private sealed class TestBenchSnapshot
    {
        public DateTimeOffset? TimestampUtc { get; set; }
        public string? BackendState { get; set; }
        public string? ConnectionText { get; set; }
        public int Wr8005 { get; set; }
        public double TargetOutputRpm { get; set; }
        public double DriverOutputRpm { get; set; }
        public double EncoderRpm { get; set; }
        public int EncoderCounts { get; set; }
        public int IndexCount { get; set; }
        public string? Direction { get; set; }
        public string? FaultHex { get; set; }
        public string? FaultText { get; set; }
    }

    private sealed class UiCommand
    {
        public UiCommand(string action, int wr8005, double targetOutputRpm)
        {
            Action = action;
            Wr8005 = wr8005;
            TargetOutputRpm = targetOutputRpm;
        }

        public string Action { get; }
        public int Wr8005 { get; }
        public double TargetOutputRpm { get; }
        public DateTimeOffset TimestampUtc { get; set; }
    }
}