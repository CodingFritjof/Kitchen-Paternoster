using Avalonia.Controls;
using Paternoster.Ui.ViewModels;

namespace Paternoster.Ui.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
        DataContext = new MainWindowViewModel();
    }
}