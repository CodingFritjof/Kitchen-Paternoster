using System;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;

namespace Paternoster.Ui.Services;

// File protocol shared by the hardware backend and simulator.
public sealed class BackendClient
{
    private static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = true
    };

    public bool Simulation { get; }
    public string Root { get; }
    private string StatusFile => Path.Combine(Root, "Console", "paternoster_status.json");
    private string CommandFile => Path.Combine(Root, "Ui", "paternoster_command.json");

    public BackendClient()
    {
        Simulation = string.Equals(Environment.GetEnvironmentVariable("PATERNOSTER_MODE"),
            "simulation", StringComparison.OrdinalIgnoreCase);
        var configured = Environment.GetEnvironmentVariable("PATERNOSTER_TMP_ROOT");
        Root = !string.IsNullOrWhiteSpace(configured)
            ? Path.GetFullPath(configured)
            : Path.Combine(FindProjectRoot(), "tmp", Simulation ? "simulation" : "");
    }

    private static string FindProjectRoot()
    {
        foreach (var start in new[] { AppContext.BaseDirectory, Directory.GetCurrentDirectory() })
        {
            for (var dir = new DirectoryInfo(start); dir != null; dir = dir.Parent)
            {
                if (Directory.Exists(Path.Combine(dir.FullName, "Paternoster.Console")))
                    return dir.FullName;
            }
        }
        // Standalone deployment at ~/paternoster, even without the source tree.
        return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "paternoster");
    }

    public async Task<BackendSnapshot> ReadAsync()
    {
        var json = await File.ReadAllTextAsync(StatusFile);
        var result = JsonSerializer.Deserialize<BackendSnapshot>(json, JsonOptions);
        return result ?? throw new JsonException("Leerer Snapshot");
    }

    public async Task WriteAsync(string action, int raw, decimal rpm, DateTimeOffset timestamp, string commandId, string? sessionId, int? slotNumber = null)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(CommandFile)!);
        // Same filesystem, atomic replacement; never expose a half-written JSON document.
        var temp = CommandFile + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            var json = JsonSerializer.Serialize(new
            {
                Action = action, Wr8005 = raw, TargetOutputRpm = rpm, TimestampUtc = timestamp, CommandId = commandId, SessionId = sessionId, SlotNumber = slotNumber
            }, JsonOptions);
            await File.WriteAllTextAsync(temp, json);
            File.Move(temp, CommandFile, overwrite: true);
        }
        finally
        {
            if (File.Exists(temp))
                File.Delete(temp);
        }
    }
}

public sealed class BackendSnapshot
{
    public DateTimeOffset? TimestampUtc { get; init; }
    public string? BackendState { get; init; }
    public string? ConnectionText { get; init; }
    public int? Wr8005 { get; init; }
    public double? TargetOutputRpm { get; init; }
    public double? DriverOutputRpm { get; init; }
    public double? EncoderRpm { get; init; }
    public long? EncoderCounts { get; init; }
    public long? IndexCount { get; init; }
    public string? Direction { get; init; }
    public string? FaultHex { get; init; }
    public string? FaultText { get; init; }
    public string? LastCommandInfo { get; init; }
    public string[]? Warnings { get; init; }
    public bool Simulation { get; init; }
    public string? SessionId { get; init; }
    public string? LastCommandId { get; init; }
    public string? LastCommandResult { get; init; }
    public CarouselSnapshot? Carousel { get; init; }
    public string? ConfigurationError { get; init; }
    public HomingSnapshot? Homing { get; init; }
    public bool[]? DoorInputs { get; init; }
    public bool? ManualAllowed { get; init; }
    public long? EncoderInvalidTransitions { get; init; }
}

public sealed class HomingSnapshot
{
    public string? State { get; init; }
    public string? Detail { get; init; }
    public bool Active { get; init; }
    public bool Referenced { get; init; }
    public bool? SensorActive { get; init; }
    public bool? DoorsClosed { get; init; }
    public bool CanStart { get; init; }
    public bool Available { get; init; }
    public double? OriginCounts { get; init; }
    public double? RelativeCounts { get; init; }
    public double? TravelCounts { get; init; }
    public double? ElapsedSeconds { get; init; }
    public double? MaxCounts { get; init; }
    public double? TimeoutSeconds { get; init; }
}

// The physical backend still does not publish calibrated carousel geometry.
public sealed class CarouselSnapshot
{
    public double? Turns { get; init; }
    public string[]? Slots { get; init; }
    public int? DoorSlot { get; init; }
    public int DoorCount { get; init; } = 1;
    public int?[]? DoorSlots { get; init; }
    // Read older single-door snapshots as well.
    public int?[] AccessSlots => DoorSlots ?? new int?[] { DoorSlot };
    public int? TargetSlot { get; init; }
    public bool? Moving { get; init; }
    public bool? CanSelect { get; init; }
    public bool? ReadyAtDoor { get; init; }
    public double? RevsPerLoop { get; init; }

    public bool IsValid
    {
        get
        {
            if (Turns is not double turns || !double.IsFinite(turns) ||
                Slots is not { Length: >= 1 and <= 32 } || Moving is null ||
                CanSelect is null || ReadyAtDoor is null ||
                RevsPerLoop is not double ratio || !double.IsFinite(ratio) || ratio < .25 || ratio > 100)
                return false;
            foreach (var name in Slots)
                if (string.IsNullOrWhiteSpace(name) || name.Length > 40) return false;
            var access = AccessSlots;
            if (DoorCount is < 1 or > 2 || DoorCount > Slots.Length || access.Length != DoorCount ||
                access[0] != DoorSlot) return false;
            for (var i = 0; i < access.Length; i++)
            {
                if (access[i] is int door && (door < 1 || door > Slots.Length)) return false;
                if (i > 0 && (access[i - 1] is int previous ? access[i] != previous % Slots.Length + 1 : access[i] != null))
                    return false;
            }
            if (TargetSlot is int target && (target < 1 || target > Slots.Length)) return false;
            if (CanSelect == true && (Moving == true || TargetSlot != null)) return false;
            return ReadyAtDoor != true || (CanSelect == true && System.Array.TrueForAll(access, slot => slot != null));
        }
    }

    public bool IsAtDoor(int number) => System.Array.IndexOf(AccessSlots, (int?)number) >= 0;

    public string SlotName(int? number) => number is int index && Slots != null &&
        index >= 1 && index <= Slots.Length ? Slots[index - 1] : "—";
}

// Session identity allows a diagram to snap rather than animate across a restart.
public sealed record CarouselFrame(string SessionId, CarouselSnapshot Position, bool DoorReady);
