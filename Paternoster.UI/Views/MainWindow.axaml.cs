using Avalonia.Controls;

namespace Paternoster.Ui.Views;

public partial class MainWindow : Window
{
    public MainWindow()
    {
        InitializeComponent();
        Opened += (_, _) =>
        {
            // Window chrome and the desktop panel also consume space. On the
            // small Pi display, use the actual working area instead of opening
            // a 1024x600 client area that extends beyond the screen.
            var screen = Screens.Primary;
            if (screen != null &&
                (screen.WorkingArea.Width / screen.Scaling < Width + 24 ||
                 screen.WorkingArea.Height / screen.Scaling < Height + 48))
                WindowState = WindowState.Maximized;
        };
    }
}
