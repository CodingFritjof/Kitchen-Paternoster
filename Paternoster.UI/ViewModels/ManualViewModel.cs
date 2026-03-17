using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class ManualViewModel : ViewModelBase
{
    [ObservableProperty]
    private string title = "Manual";

    [ObservableProperty]
    private int rawSpeed = 8;

    [ObservableProperty]
    private string manualStatus = "Manuelle Steuerung bereit";

    [RelayCommand]
    private void JogUp()
    {
        ManualStatus = "Jog hoch";
    }

    [RelayCommand]
    private void JogDown()
    {
        ManualStatus = "Jog runter";
    }

    [RelayCommand]
    private void Start()
    {
        ManualStatus = "Motor Start";
    }

    [RelayCommand]
    private void Stop()
    {
        ManualStatus = "Motor Stop";
    }

    [RelayCommand]
    private void ApplyRawSpeed()
    {
        ManualStatus = $"wr_8005 gesetzt auf {RawSpeed}";
    }
}