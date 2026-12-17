using Paternoster.UI.ViewModels;

namespace Paternoster.Ui.ViewModels;

public sealed class TestBenchViewModel(BackendViewModel backend) : ViewModelBase
{
    public BackendViewModel Backend { get; } = backend;
}
