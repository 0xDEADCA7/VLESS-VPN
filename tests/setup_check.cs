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
                new Entry("python", "Python", new[] { "3.12", "3.13", "3.14" }, new string[0], false),
                new Entry("xray", "Xray", new[] { installer.XrayVersion }, new string[0], true),
                new Entry("host", "Посредник и расширение", new[] { installer.OwnVersion }, new string[0], true),
                new Entry("browser", "Браузер", new[] { "Microsoft Edge 150", "Google Chrome" }, new[] { "Microsoft Edge 150" }, false) };
            x.ShowList();
        }
        Say("чистый компьютер: отмечено всё, чего нет", State(w) == "python+нет, xray+нет, host+нет, browser-есть", State(w));
        Say("удалять нечего, кнопки нет", !Seen(w, "Remove"));
        Shot(w, "setup-clean"); Shot(windows[1], "setup-clean-dark");
        w.Entries[0].Checked = false;
        Say("без Python установка не начнётся", w.Missing().StartsWith("Нужен Python"));
        Wait(w.Install());
        Shot(w, "setup-no-python");
        w.Entries[0].Version = "3.99"; w.Entries[0].Checked = true;
        Wait(w.Install());
        Say("Python не поставился: одна ошибка, остальное не трогаем", Text(w, "Problem").StartsWith("Python 3.99: не установлен.") && !Text(w, "Problem").Contains("Xray")
            && !Directory.Exists(Machine.Target), Text(w, "Problem"));
        Shot(w, "setup-python-failed");

        Wait(w.Scan());
        Say("настоящий поиск: Python найден, остального нет", State(w).StartsWith("python-есть, xray+нет, host+нет"), State(w));
        if (!w.Entries[0].IsInstalled) return 1;
        var task = w.Install();
        Shot(w, "setup-busy");
        Say("во время установки кнопка выключена, окно не закрыть", Text(w, "Main") == "Подождите…");
        w.Close();
        Wait(task);
        Say("установлено, показан последний шаг", Seen(w, "LastPage") && Text(w, "Subtitle").StartsWith("Установлено.") && State(w).StartsWith("python-есть, xray-есть, host-есть"), State(w) + " " + Text(w, "Problem"));
        Say("совет про «Применить» только при обновлении", !Seen(w, "Updated"));
        Shot(w, "setup-last");
        Say("путь ведёт в расширение", File.Exists(Path.Combine(Text(w, "Folder"), "manifest.json")));

        Wait(w.Scan());
        Say("повторный запуск: всё уже установлено", Text(w, "Subtitle") == "Всё уже установлено" && Seen(w, "Remove") && Seen(w, "Help"), Text(w, "Subtitle"));
        Shot(w, "setup-all");

        File.WriteAllText(Path.Combine(Machine.Target, "version.txt"), "0.10.0");
        Wait(w.Scan());
        Say("старая версия: предложено обновление", State(w).Contains("xray-есть, host+нет") && Text(w, "Main") == "Обновить", State(w));
        Shot(w, "setup-update");
        Wait(w.Install());
        Say("обновлено", Seen(w, "Updated") && Machine.Host() == installer.OwnVersion, Machine.Host());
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

        Wait(w.Uninstall());
        Say("удалено без остатка", !Directory.Exists(Machine.Target) && Machine.Host() == "" && Text(w, "Subtitle").StartsWith("Удалено"), Text(w, "Problem"));
        foreach (var x in windows) x.Close();
        installer.Dispose();
        Say("временная папка убрана", !Directory.Exists(installer.Folder));
        RegOverridePredefKey(User, IntPtr.Zero);
        return failed ? 1 : 0;
    }
}
