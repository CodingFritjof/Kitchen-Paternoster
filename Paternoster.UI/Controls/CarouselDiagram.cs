using System;
using System.Diagnostics;
using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Media;
using Avalonia.Threading;
using Paternoster.Ui.Services;

namespace Paternoster.Ui.Controls;

/// <summary>
/// Side view of the circulating compartments. Positions are supplied by the
/// simulator; this control only interpolates between received snapshots.
/// </summary>
public sealed class CarouselDiagram : Control
{
    public static readonly StyledProperty<CarouselFrame?> FrameProperty =
        AvaloniaProperty.Register<CarouselDiagram, CarouselFrame?>(nameof(Frame));

    public CarouselFrame? Frame
    {
        get => GetValue(FrameProperty);
        set => SetValue(FrameProperty, value);
    }

    private const double TransitionSeconds = .22;
    private readonly DispatcherTimer _timer;
    private CarouselFrame? _frame;
    private double _from, _to;
    private long _started;
    private bool _animating;

    private static readonly IBrush Background = Brush("#14202B");
    private static readonly IBrush Track = Brush("#486071");
    private static readonly IBrush Text = Brush("#EEF5FC");
    private static readonly IBrush Muted = Brush("#B8CADB");
    private static readonly IBrush Shelf = Brush("#304D68");
    private static readonly IBrush ShelfEdge = Brush("#9DC2E3");
    private static readonly IBrush Active = Brush("#1E6E59");
    private static readonly IBrush ActiveEdge = Brush("#80F3CB");
    private static readonly IBrush Target = Brush("#77551F");
    private static readonly IBrush TargetEdge = Brush("#FFD086");
    private static readonly Typeface Face = new("Inter", FontStyle.Normal, FontWeight.SemiBold);

    public CarouselDiagram()
    {
        ClipToBounds = true;
        _timer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(33) };
        _timer.Tick += (_, _) =>
        {
            if (Elapsed >= TransitionSeconds)
            {
                _animating = false;
                _timer.Stop();
            }
            InvalidateVisual();
        };
    }

    private static IBrush Brush(string color) => new SolidColorBrush(Color.Parse(color));
    private double Elapsed => Stopwatch.GetElapsedTime(_started).TotalSeconds;
    private double VisualTurns => _animating
        ? _from + (_to - _from) * Math.Clamp(Elapsed / TransitionSeconds, 0, 1)
        : _to;

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        if (change.Property != FrameProperty) return;
        var next = Frame;
        if (next?.Position.Turns is not double turns || !double.IsFinite(turns))
        {
            _frame = null;
            _animating = false;
            _timer.Stop();
            InvalidateVisual();
            return;
        }

        // Do not extrapolate or animate across restarts. On arrival, the
        // diagram immediately aligns with the authoritative door indicator.
        var current = VisualTurns;
        if (_frame == null || _frame.SessionId != next.SessionId ||
            next.Position.Moving != true || Math.Abs(turns - current) > .25)
        {
            _from = _to = turns;
            _animating = false;
            _timer.Stop();
        }
        else if (turns != _to)
        {
            _from = current;
            _to = turns;
            _started = Stopwatch.GetTimestamp();
            _animating = true;
            _timer.Start();
        }
        _frame = next;
        InvalidateVisual();
    }

    public override void Render(DrawingContext context)
    {
        base.Render(context);
        var w = Bounds.Width;
        var h = Bounds.Height;
        if (w < 140 || h < 140) return;
        context.DrawRectangle(Background, null, new Rect(0, 0, w, h), 8, 8);

        var r = Math.Min(43, Math.Min(w * .14, h * .19));
        var centerX = w * .53;
        var top = 27 + r;
        var bottom = h - 17 - r;
        var track = new Racetrack(centerX, top, bottom, r);
        context.DrawRectangle(null, new Pen(Track, 4),
            new Rect(centerX - r, top - r, 2 * r, bottom - top + 2 * r), r, r);

        Label(context, "VORNE", track.FrontX, 13, 11, Muted);
        Label(context, "HINTEN", track.BackX, 13, 11, Muted);
        var position = _frame?.Position;
        var count = position?.Slots?.Length ?? 4;
        var spacing = track.Length / count;
        var small = count > 9;
        var width = small ? Math.Clamp(spacing * .68, 11, 24) : Math.Clamp(2 * r - 12, 28, 62);
        var height = small ? width : Math.Clamp(spacing * .65, 16, 29);

        // Door is a fixed point on the lower front strand, not a sensor.
        var door = track.At(0);
        var doorEdge = position?.ReadyAtDoor == true ? ActiveEdge : TargetEdge;
        var doorWidth = Math.Max(width + 10, 47);
        var doorHeight = Math.Max(height + 10, 35);
        context.DrawRectangle(null, new Pen(doorEdge, 2),
            new Rect(door.X - doorWidth / 2, door.Y - doorHeight / 2, doorWidth, doorHeight), 5, 5);
        var labelX = Math.Max(17, door.X - doorWidth / 2 - 25);
        Label(context, "TÜR", labelX, door.Y, 12, doorEdge);
        if (door.X - doorWidth / 2 > labelX + 16)
            context.DrawLine(new Pen(doorEdge, 1.5),
                new Point(labelX + 16, door.Y), new Point(door.X - doorWidth / 2, door.Y));

        if (position?.Slots is not { Length: > 0 } slots)
        {
            Label(context, "?", centerX, (top + bottom) / 2, 26, Muted);
            return;
        }

        // Draw the selected/door compartments last so they stay identifiable.
        for (int pass = 0; pass < 2; pass++)
        {
            for (var index = 0; index < slots.Length; index++)
            {
                var number = index + 1;
                var phase = VisualTurns + index / (double)slots.Length;
                var point = track.At(phase);
                var isTarget = position.TargetSlot == number;
                var doorAligned = position.DoorSlot == number &&
                    position.ReadyAtDoor == true;
                var highlight = isTarget || doorAligned;
                if ((pass == 1) != highlight) continue;
                var fill = doorAligned ? Active : isTarget ? Target : Shelf;
                var edge = doorAligned ? ActiveEdge : isTarget ? TargetEdge : ShelfEdge;
                if (small)
                    context.DrawEllipse(fill, new Pen(edge, highlight ? 2 : 1), point, width / 2, height / 2);
                else
                    context.DrawRectangle(fill, new Pen(edge, highlight ? 2 : 1),
                        new Rect(point.X - width / 2, point.Y - height / 2, width, height), 4, 4);
                Label(context, number.ToString(CultureInfo.InvariantCulture), point.X, point.Y,
                    small ? Math.Clamp(width * .53, 8, 12) : 14, Text);
            }
        }
    }

    private static void Label(DrawingContext ctx, string value, double centerX, double centerY,
        double size, IBrush brush)
    {
        var formatted = new FormattedText(value, CultureInfo.CurrentCulture,
            FlowDirection.LeftToRight, Face, size, brush);
        ctx.DrawText(formatted, new Point(centerX - formatted.Width / 2, centerY - formatted.Height / 2));
    }

    // The path is arc-length parameterized: equal phases stay equally spaced
    // around both straight strands and the sprocket turns.
    private readonly record struct Racetrack(double CenterX, double Top, double Bottom, double Radius)
    {
        public double FrontX => CenterX - Radius;
        public double BackX => CenterX + Radius;
        private double Leg => Bottom - Top;
        private double Arc => Math.PI * Radius;
        public double Length => 2 * Leg + 2 * Arc;

        public Point At(double turns)
        {
            var phase = turns - Math.Floor(turns);
            var d = (phase * Length + .22 * Leg) % Length;
            if (d < Leg) return new Point(FrontX, Bottom - d);
            d -= Leg;
            if (d < Arc)
            {
                var angle = Math.PI + d / Radius;
                return new Point(CenterX + Radius * Math.Cos(angle), Top + Radius * Math.Sin(angle));
            }
            d -= Arc;
            if (d < Leg) return new Point(BackX, Top + d);
            d -= Leg;
            var lowerAngle = d / Radius;
            return new Point(CenterX + Radius * Math.Cos(lowerAngle), Bottom + Radius * Math.Sin(lowerAngle));
        }
    }
}
