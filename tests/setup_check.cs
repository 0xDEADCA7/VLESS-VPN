// Управляет окном установщика за пределами экрана. Запускается из setup_check.py.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using VlessSetup;

static class Check {
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode)] static extern int RegLoadAppKey(string file, out IntPtr key, int access, int options, int reserved);
    [DllImport("advapi32.dll")] static extern int RegOverridePredefKey(IntPtr key, IntPtr replacement);
    static readonly IntPtr User = new IntPtr(unchecked((int)0x80000001));
    static bool failed;

    static void Say(string name, bool ok, object seen = null) {
        Console.WriteLine((ok ? "ok   " : "FAIL ") + name + (ok ? "" : ": " + seen));
        failed |= !ok;
    }
    static void Wait(Task task) {
        var frame = new DispatcherFrame();
        task.ContinueWith(t => frame.Continue = false);
        Dispatcher.PushFrame(frame);
        task.Wait();
    }
    static void Shot(Window w, string name) {
        w.UpdateLayout();
        Wait(Task.Delay(250));
        var e = (FrameworkElement)w.Content;
        var image = new RenderTargetBitmap((int)e.ActualWidth, (int)e.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        image.Render(e);
        var png = new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(image));
        using (var f = File.Create(Path.Combine(Environment.GetEnvironmentVariable("SHOTS"), name + ".png"))) png.Save(f);
    }
    static string Text(Window w, string name) {
        var e = ((FrameworkElement)w.Content).FindName(name);
        return e is TextBox ? ((TextBox)e).Text : e is Button ? (string)((Button)e).Content : ((TextBlock)e).Text;
    }
    static bool Seen(Window w, string name) { return ((UIElement)((FrameworkElement)w.Content).FindName(name)).IsVisible; }
    static string State(MainWindow w) { return string.Join(", ", w.Entries.Select(e => e.Id + (e.Checked ? "+" : "-") + (e.IsInstalled ? "есть" : "нет"))); }

    [STAThread]
    static int Main() {
        AppDomain.CurrentDomain.AssemblyResolve += (s, a) => a.Name.StartsWith("VLESS-VPN-Setup") ? System.Reflection.Assembly.LoadFrom(Environment.GetEnvironmentVariable("SETUP")) : null;
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new System.Text.UTF8Encoding(false)) { AutoFlush = true });
        System.Threading.SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext());
        return Go();
    }
    static int Go() {
        var installer = new Installer();
        var windows = new[] { false, true }.Select(dark => new MainWindow(installer, dark) {
            WindowStartupLocation = WindowStartupLocation.Manual, Left = -9000, Top = 0, ShowInTaskbar = false, ShowActivated = false }).ToArray();
        foreach (var x in windows) x.Show();
        var w = windows[0];

        IntPtr hive;
        int code = RegLoadAppKey(Environment.GetEnvironmentVariable("HIVE"), out hive, 0xF003F, 0, 0);
        if (code == 0) code = RegOverridePredefKey(User, hive);
        Say("временный реестр подключён", code == 0, code);
        if (code != 0) return 1; // дальше установка попала бы в настоящий реестр

        // Чистый компьютер.
        foreach (var x in windows) {
            x.Entries = new List<Entry> {
                new Entry("xray", "Xray", new[] { installer.XrayVersion }, new string[0], true),
                new Entry("host", "Приложение и расширение", new[] { installer.OwnVersion }, new string[0], true),
                new Entry("browser", "Браузер", new[] { "Microsoft Edge 150", "Firefox 150", "Google Chrome" }, new[] { "Microsoft Edge 150", "Firefox 150" }, false) };
            x.ShowList();
        }
        Say("чистый компьютер: отмечено всё, чего нет", State(w) == "xray+нет, host+нет, browser-есть", State(w));
        Say("удалять нечего, кнопки нет", !Seen(w, "Remove"));
        Shot(w, "setup-clean"); Shot(windows[1], "setup-clean-dark");
        Wait(w.Scan());
        Say("настоящий поиск: ничего не установлено", State(w).StartsWith("xray+нет, host+нет"), State(w));
        w.Entries[2] = new Entry("browser", "Браузер", new[] { "Microsoft Edge 150" }, new[] { "Microsoft Edge 150" }, false); // настоящий браузер здесь не ставим
        var task = w.Install();
        // Смотрим сразу: установка занимает доли секунды.
        var waiting = Text(w, "Main") == "Подождите…";
        w.Close();
        Say("во время установки кнопка выключена, окно не закрыть", waiting && w.IsVisible);
        Wait(task);
        Say("установлено, показан последний шаг", Seen(w, "LastPage") && Text(w, "Subtitle").StartsWith("Установлено.") && State(w).StartsWith("xray-есть, host-есть"), State(w) + " " + Text(w, "Problem"));
        Say("совет про «Применить» только при обновлении", !Seen(w, "Updated"));
        Shot(w, "setup-last");
        Say("путь ведёт в расширение", File.Exists(Path.Combine(Text(w, "Folder"), "manifest.json")));
        Say("после установки шаги по выбранному браузеру", Seen(w, "ChromeSteps") != Seen(w, "FirefoxSteps") && Seen(w, "FirefoxSteps") == w.Entries[2].Version.StartsWith("Firefox"), w.Entries[2].Version);
        foreach (var x in windows) {
            x.Entries = new List<Entry> { new Entry("browser", "Браузер", new[] { "Firefox 150" }, new[] { "Firefox 150" }, false) };
            x.ShowLast();
        }
        Say("Firefox: свои шаги", Seen(w, "FirefoxSteps") && !Seen(w, "ChromeSteps") && File.ReadAllText(Text(w, "File")).Contains("browser_specific_settings"), Text(w, "File"));
        Shot(w, "setup-firefox"); Shot(windows[1], "setup-firefox-dark");
        ((RadioButton)((FrameworkElement)w.Content).FindName("ForChrome")).IsChecked = true;
        Say("переключатель показывает шаги для Chrome", Seen(w, "ChromeSteps") && !Seen(w, "FirefoxSteps"));

        Wait(w.Scan());
        Say("повторный запуск: всё уже установлено", Text(w, "Subtitle") == "Всё уже установлено" && Seen(w, "Remove") && Seen(w, "Help"), Text(w, "Subtitle"));
        Shot(w, "setup-all");

        // Прежняя версия работала через Python.
        File.WriteAllText(Path.Combine(Machine.Target, "version.txt"), "0.12.0");
        File.WriteAllText(Path.Combine(Machine.Target, "host.bat"), "");
        Wait(w.Scan());
        Say("старая версия: предложено обновление", State(w).Contains("xray-есть, host+нет") && Text(w, "Main") == "Обновить", State(w));
        Shot(w, "setup-update");
        Wait(w.Install());
        Say("обновлено", !File.Exists(Path.Combine(Machine.Target, "host.bat")) && Seen(w, "Updated") && Machine.Host() == installer.OwnVersion, Machine.Host());
        Shot(w, "setup-updated");
        windows[1].Entries = w.Entries; windows[1].ShowLast(); Shot(windows[1], "setup-last-dark");

        // Xray занят работающим VPN.
        var busy = new ProcessStartInfo(Path.Combine(Machine.Target, "xray.exe"), "run -config stdin:") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true };
        using (var p = Process.Start(busy)) {
            w.Entries.First(e => e.Id == "xray").Checked = true;
            Wait(w.Install());
            Say("VPN включён: понятная ошибка", Text(w, "Problem").Contains("Выключите VPN") && Text(w, "Subtitle") == "Установлено не всё" && w.Entries.First(e => e.Id == "xray").Checked, Text(w, "Problem"));
            Shot(w, "setup-error");
            p.Kill(); p.WaitForExit();
        }

        using (var key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(Machine.FirefoxKey)) {
            var text = key == null ? "" : File.ReadAllText((string)key.GetValue(""));
            Say("Firefox найдёт приложение", text.Contains("\"allowed_extensions\": [\"vless-vpn@0xdeadca7\"]") && text.Contains(Machine.App.Replace(@"\", @"\\")), text);
        }
        Wait(w.Uninstall());
        Say("удалено без остатка", !Directory.Exists(Machine.Target) && Machine.Host() == "" && Microsoft.Win32.Registry.CurrentUser.OpenSubKey(Machine.FirefoxKey) == null && Text(w, "Subtitle").StartsWith("Удалено"), Text(w, "Problem"));
        foreach (var x in windows) x.Close();
        installer.Dispose();
        Say("временная папка убрана", !Directory.Exists(installer.Folder));
        RegOverridePredefKey(User, IntPtr.Zero);
        return failed ? 1 : 0;
    }
}
