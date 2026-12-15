using System;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public partial class MainWindowViewModel : ViewModelBase, IDisposable
{
    public BackendViewModel Backend { get; } = new();
    public HomeViewModel HomeViewModel { get; }
    public ManualViewModel ManualViewModel { get; }
    public StatusViewModel StatusViewModel { get; }
    public TestBenchViewModel TestBenchViewModel { get; }

    [ObservableProperty] private ViewModelBase currentViewModel;

    public MainWindowViewModel()
    {
        HomeViewModel = new HomeViewModel(Backend);
        ManualViewModel = new ManualViewModel(Backend);
        StatusViewModel = new StatusViewModel(Backend);
        TestBenchViewModel = new TestBenchViewModel(Backend);
        currentViewModel = HomeViewModel;
    }

    public bool IsHome => CurrentViewModel == HomeViewModel;
    public bool IsManual => CurrentViewModel == ManualViewModel;
    public bool IsStatus => CurrentViewModel == StatusViewModel;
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
    [RelayCommand] private void ShowTestBench() => CurrentViewModel = TestBenchViewModel;
    public void Dispose() => Backend.Dispose();
}
