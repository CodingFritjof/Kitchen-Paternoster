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

    public async Task WriteAsync(string action, int raw, decimal rpm, DateTimeOffset timestamp, string commandId, string? sessionId)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(CommandFile)!);
        // Same filesystem, atomic replacement; never expose a half-written JSON document.
        var temp = CommandFile + "." + Guid.NewGuid().ToString("N") + ".tmp";
        try
        {
            var json = JsonSerializer.Serialize(new
            {
                Action = action, Wr8005 = raw, TargetOutputRpm = rpm, TimestampUtc = timestamp, CommandId = commandId, SessionId = sessionId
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
}
