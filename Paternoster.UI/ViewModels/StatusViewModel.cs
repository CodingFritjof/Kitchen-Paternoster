using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed class StatusViewModel(BackendViewModel backend) : ViewModelBase
{
    public BackendViewModel Backend { get; } = backend;
}
