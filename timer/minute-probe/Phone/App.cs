using System;
using System.Windows;
using Microsoft.Phone.Controls;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

namespace MinuteProbe
{
    public sealed class App : Application
    {
        public static PhoneApplicationFrame RootFrame { get; private set; }

        public App()
        {
            Application.LoadComponent(this, new Uri("/MinuteProbe;component/App.xaml", UriKind.Relative));
            RootFrame = new PhoneApplicationFrame();
            RootFrame.Navigated += delegate { if (RootVisual != RootFrame) RootVisual = RootFrame; };
            RootFrame.NavigationFailed += delegate(object source, System.Windows.Navigation.NavigationFailedEventArgs e)
            {
                MessageBox.Show("Page could not open. " + e.Exception.Message);
            };
        }
    }
}
