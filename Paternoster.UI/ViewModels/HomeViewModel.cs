using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class HomeViewModel : ViewModelBase
{
    [ObservableProperty]
    private string title = "Home";

    [ObservableProperty]
    private string systemStatus = "Bereit";

    [RelayCommand]
    private void HomeAll()
    {
        SystemStatus = "Referenzfahrt angefordert";
    }

    [RelayCommand]
    private void StopAll()
    {
        SystemStatus = "Stop angefordert";
    }

    [RelayCommand]
    private void MoveToSlot(string? slotNumber)
    {
        if (!int.TryParse(slotNumber, out var slot))
        {
            SystemStatus = $"Ungültiger Fachwert: {slotNumber}";
            return;
        }

        SystemStatus = $"Fahre zu Fach {slot}";
    }
}