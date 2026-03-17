using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class StatusViewModel : ViewModelBase
{
    [ObservableProperty]
    private string title = "Status";

    [ObservableProperty]
    private bool isConnected = true;

    [ObservableProperty]
    private bool isEnabled = false;

    [ObservableProperty]
    private int wr8005 = 8;

    [ObservableProperty]
    private int raw8018 = 1546;

    [ObservableProperty]
    private int raw8018Swapped = 1546;

    [ObservableProperty]
    private double outputRpmSwapped = 19.33;

    [ObservableProperty]
    private string faultHex = "0x0000";

    [ObservableProperty]
    private string faultText = "none";

    [RelayCommand]
    private void Refresh()
    {
        // Später hier API-Aufruf
        FaultText = "Status aktualisiert";
    }
}