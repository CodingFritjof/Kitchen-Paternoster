using System;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;
using Paternoster.Ui.Services;

namespace Paternoster.Ui.ViewModels;

public partial class MainWindowViewModel : ViewModelBase, IDisposable
{
    public BackendViewModel Backend { get; } = new();
    public HomeViewModel HomeViewModel { get; }
    public ManualViewModel ManualViewModel { get; }
    public StatusViewModel StatusViewModel { get; }
    public SettingsViewModel SettingsViewModel { get; }
    public TestBenchViewModel TestBenchViewModel { get; }

    [ObservableProperty] private ViewModelBase currentViewModel;

    public MainWindowViewModel()
    {
        var store = new CarouselSettingsStore(Backend.Root);
        HomeViewModel = new HomeViewModel(Backend, store);
        ManualViewModel = new ManualViewModel(Backend);
        SettingsViewModel = new SettingsViewModel(Backend, store, HomeViewModel.ReloadConfiguration, ShowStatus);
        StatusViewModel = new StatusViewModel(Backend, ShowSettings);
        TestBenchViewModel = new TestBenchViewModel(Backend);
        currentViewModel = HomeViewModel;
    }

    public bool IsHome => CurrentViewModel == HomeViewModel;
    public bool IsManual => CurrentViewModel == ManualViewModel;
    public bool IsStatus => CurrentViewModel == StatusViewModel || CurrentViewModel == SettingsViewModel;
    public bool IsTestBench => CurrentViewModel == TestBenchViewModel;

    partial void OnCurrentViewModelChanged(ViewModelBase value)
    {
        OnPropertyChanged(nameof(IsHome));
        OnPropertyChanged(nameof(IsManual));
        OnPropertyChanged(nameof(IsStatus));
        OnPropertyChanged(nameof(IsTestBench));
    }

    [RelayCommand] private void ShowHome() => CurrentViewModel = HomeViewModel;
    [RelayCommand] private void ShowManual() => CurrentViewModel = ManualViewModel;
    [RelayCommand] private void ShowStatus() => CurrentViewModel = StatusViewModel;
    private void ShowSettings()
    {
        SettingsViewModel.Reload();
        CurrentViewModel = SettingsViewModel;
    }
    [RelayCommand] private void ShowTestBench() => CurrentViewModel = TestBenchViewModel;
    public void Dispose() => Backend.Dispose();
}
