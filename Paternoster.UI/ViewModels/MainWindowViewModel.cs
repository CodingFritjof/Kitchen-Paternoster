using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class MainWindowViewModel : ViewModelBase
{
    public HomeViewModel HomeViewModel { get; }
    public ManualViewModel ManualViewModel { get; }
    public StatusViewModel StatusViewModel { get; }
    public TestBenchViewModel TestBenchViewModel { get; }

    [ObservableProperty]
    private ViewModelBase currentViewModel;

    public MainWindowViewModel()
    {
        TestBenchViewModel = new TestBenchViewModel();
        HomeViewModel = new HomeViewModel();
        ManualViewModel = new ManualViewModel();
        StatusViewModel = new StatusViewModel();

        currentViewModel = HomeViewModel;
    }

    [RelayCommand]
    private void ShowHome()
    {
        CurrentViewModel = HomeViewModel;
    }

    [RelayCommand]
    private void ShowManual()
    {
        CurrentViewModel = ManualViewModel;
    }

    [RelayCommand]
    private void ShowStatus()
    {
        CurrentViewModel = StatusViewModel;
    }
    
    [RelayCommand]
    private void ShowTestBench()
    {
        CurrentViewModel = TestBenchViewModel;
    }
}