using System;
using System.Windows.Input;
using CommunityToolkit.Mvvm.Input;
using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed class StatusViewModel(BackendViewModel backend, Action openSettings) : ViewModelBase
{
    public BackendViewModel Backend { get; } = backend;
    public ICommand ShowSettingsCommand { get; } = new RelayCommand(openSettings);
}
