// Установщик для Windows в одном файле. Собирается через build.py компилятором, который есть в самой Windows.
// Внутри лежит payload.zip: install.py, посредник, расширение и архив Xray.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Animation;
using Microsoft.Win32;

[assembly: AssemblyTitle("Установка VLESS VPN")]
[assembly: AssemblyProduct("VLESS VPN")]

namespace VlessSetup {

public class Entry {
    public string Id, Name, Version, State = "";   // State: "", "busy", "done", "failed"
    public List<string> Versions, Installed;
    public bool Checked, CanRepeat;                // Xray и посредника можно поставить поверх

    public Entry(string id, string name, IEnumerable<string> versions, IEnumerable<string> installed, bool canRepeat) {
        Id = id; Name = name; CanRepeat = canRepeat;
        Versions = versions.ToList(); Installed = installed.Where(v => !string.IsNullOrEmpty(v)).ToList();
        // Сначала предлагаем то, что уже есть, иначе первую версию из списка.
        Select(Versions.FirstOrDefault(v => Installed.Contains(v)) ?? Versions[0]);
    }
    public bool IsInstalled { get { return Installed.Contains(Version); } }
    public void Select(string version) { Version = version; Checked = !IsInstalled; }
}

public class Result { public int Code = -1; public string Out = "", Error = ""; }

// Что есть на компьютере. Ничего не меняет.
public static class Machine {
    public const string HostName = "com.vless_ext.host";
    const int MinBrowser = 123;

    public static string Local { get { return Environment.GetEnvironmentVariable("LOCALAPPDATA"); } }
    public static string Target { get { return Path.Combine(Local, "vless-ext"); } }
    public static bool IsArm { get {
        return (Environment.GetEnvironmentVariable("PROCESSOR_ARCHITEW6432") ?? Environment.GetEnvironmentVariable("PROCESSOR_ARCHITECTURE")) == "ARM64";
    } }

    public static Result Run(string file, string args, int seconds) {
        var result = new Result();
        var info = new ProcessStartInfo(file, args) {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        info.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
        try {
            using (var p = Process.Start(info)) {
                p.StandardInput.Close();
                var output = p.StandardOutput.ReadToEndAsync();
                var error = p.StandardError.ReadToEndAsync();
                if (!p.WaitForExit(seconds * 1000)) { p.Kill(); result.Error = "Нет ответа: " + Path.GetFileName(file); return result; }
                result.Out = output.Result.Trim(); result.Error = error.Result.Trim(); result.Code = p.ExitCode;
            }
        } catch (Exception e) { result.Error = e.Message; }
        return result;
    }

    // "3.12" -> путь. Каждый вариант запускаем: заглушка из Microsoft Store тоже называется python.
    public static Dictionary<string, string> Pythons() {
        var paths = new List<string>();
        foreach (var root in new[] { Registry.CurrentUser, Registry.LocalMachine })
            using (var core = root.OpenSubKey(@"Software\Python\PythonCore"))
                foreach (var name in core == null ? new string[0] : core.GetSubKeyNames())
                    using (var key = core.OpenSubKey(name + @"\InstallPath")) {
                        var dir = key == null ? null : key.GetValue("") as string;
                        if (!string.IsNullOrEmpty(dir)) paths.Add(dir);
                    }
        paths.AddRange((Environment.GetEnvironmentVariable("PATH") ?? "").Split(';'));
        var own = Path.Combine(Local, @"Programs\Python");
        if (Directory.Exists(own)) paths.AddRange(Directory.GetDirectories(own, "Python3*"));

        var files = paths.Select(d => d.Trim().Trim('"')).Where(d => d != "" && d.IndexOfAny(Path.GetInvalidPathChars()) < 0)
            .Select(d => Path.Combine(d, "python.exe")).Distinct(StringComparer.OrdinalIgnoreCase).Where(File.Exists).ToArray();
        var answers = files.AsParallel().AsOrdered().WithDegreeOfParallelism(4)
            .Select(f => Run(f, "-c \"import sys; print(sys.version_info[0], sys.version_info[1])\"", 15)).ToArray();
        var result = new Dictionary<string, string>();
        for (int i = 0; i < files.Length; i++) {
            var m = Regex.Match(answers[i].Out, @"^3 (\d+)$");
            if (answers[i].Code == 0 && m.Success && int.Parse(m.Groups[1].Value) >= 8 && !result.ContainsKey("3." + m.Groups[1].Value))
                result["3." + m.Groups[1].Value] = files[i];
        }
        return result;
    }

    public static string Xray() {
        var exe = Path.Combine(Target, "xray.exe");
        return File.Exists(exe) ? Regex.Match(Run(exe, "version", 15).Out, @"^Xray (\S+)").Groups[1].Value : "";
    }

    public static string Host() {
        var file = Path.Combine(Target, "version.txt");
        using (var key = Registry.CurrentUser.OpenSubKey(@"Software\Google\Chrome\NativeMessagingHosts\" + HostName))
            return key != null && File.Exists(file) ? File.ReadAllText(file).Trim() : "";
    }

    public static List<string> Browsers() {
        var found = new List<string>();
        foreach (var b in new[] { new[] { "chrome.exe", "Google Chrome" }, new[] { "msedge.exe", "Microsoft Edge" }, new[] { "brave.exe", "Brave" } })
            foreach (var root in new[] { @"HKEY_CURRENT_USER\Software", @"HKEY_LOCAL_MACHINE\Software", @"HKEY_LOCAL_MACHINE\Software\WOW6432Node" }) {
                var path = (Registry.GetValue(root + @"\Microsoft\Windows\CurrentVersion\App Paths\" + b[0], "", null) as string ?? "").Trim('"');
                if (path == "" || !File.Exists(path)) continue;
                var info = FileVersionInfo.GetVersionInfo(path);
                // Chromium тоже записывает себя как chrome.exe.
                if (info.ProductMajorPart >= MinBrowser) { found.Add((info.ProductName == "Chromium" ? "Chromium" : b[1]) + " " + info.ProductMajorPart); break; }
            }
        return found;
    }
}

// Файлы из установщика и сама установка.
public class Installer : IDisposable {
    public readonly string Folder = Path.Combine(Path.GetTempPath(), "vless-vpn-setup-" + Guid.NewGuid().ToString("N"));
    public readonly string OwnVersion, XrayVersion;

    public Installer() {
        Directory.CreateDirectory(Folder);
        using (var data = Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
        using (var zip = new ZipArchive(data)) zip.ExtractToDirectory(Folder);
        OwnVersion = Regex.Match(File.ReadAllText(Path.Combine(Folder, @"extension\manifest.json")), "\"version\": \"([^\"]+)\"").Groups[1].Value;
        XrayVersion = Regex.Match(File.ReadAllText(Path.Combine(Folder, "install.py")), "VERSION = \"v([^\"]+)\"").Groups[1].Value;
    }
    public void Dispose() { try { Directory.Delete(Folder, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }

    public List<Entry> Scan() {
        var pythons = Task.Run(() => Machine.Pythons());
        var xray = Task.Run(() => Machine.Xray());
        var browsers = Machine.Browsers();
        var offered = new[] { "3.12", "3.13", "3.14" }.Union(pythons.Result.Keys).OrderBy(v => new Version(v));
        return new List<Entry> {
            new Entry("python", "Python", offered, pythons.Result.Keys, false),
            new Entry("xray", "Xray", new[] { XrayVersion }, new[] { xray.Result }, true),
            new Entry("host", "Посредник и расширение", new[] { OwnVersion }, new[] { Machine.Host() }, true),
            new Entry("browser", "Браузер", browsers.Any(b => b.StartsWith("Google Chrome")) ? browsers : browsers.Concat(new[] { "Google Chrome" }), browsers, false)
        };
    }

    // Возвращает "" или понятное объяснение, почему не получилось.
    public string Install(Entry entry, string pythonVersion) {
        if (entry.Id == "python") {
            var error = Winget("Python.Python." + entry.Version, "--scope user");
            return Machine.Pythons().ContainsKey(entry.Version) ? "" : "Python " + entry.Version + ": " + error + " Скачайте его с python.org и запустите установщик снова.";
        }
        if (entry.Id == "browser") {
            var error = Winget("Google.Chrome", "");
            return Machine.Browsers().Any(b => b.StartsWith("Google Chrome")) ? "" : "Google Chrome: " + error + " Скачайте его с google.com/chrome.";
        }
        string python;
        if (!Machine.Pythons().TryGetValue(pythonVersion, out python)) return entry.Name + ": нужен Python " + pythonVersion + ".";
        // В установщике лежит Xray для обычных процессоров, для ARM скрипт скачает свой.
        var zip = Path.Combine(Folder, "xray.zip");
        var extra = entry.Id == "xray" && !Machine.IsArm && File.Exists(zip) ? " --zip \"" + zip + "\"" : "";
        return Script(python, "--only " + entry.Id + " --no-open" + extra);
    }

    public string Uninstall() {
        var python = Machine.Pythons().Values.FirstOrDefault();
        return python == null ? "Для удаления нужен Python." : Script(python, "--uninstall");
    }

    string Script(string python, string args) {
        var r = Machine.Run(python, "-B \"" + Path.Combine(Folder, "install.py") + "\" " + args, 300);
        return r.Code == 0 ? "" : r.Error != "" ? r.Error : "Ошибка " + r.Code + ".";
    }

    // winget работает в своём окне: там виден ход загрузки, и условия, если он их покажет, принимает сам пользователь.
    static string Winget(string id, string extra) {
        try {
            using (var p = Process.Start(new ProcessStartInfo("winget", "install --exact --id " + id + " --source winget " + extra) { UseShellExecute = false })) {
                p.WaitForExit();
                return "не установлен.";
            }
        } catch (System.ComponentModel.Win32Exception) { return "в этой Windows нет winget."; }
    }
}

public class MainWindow : Window {
    readonly Installer installer;
    readonly FrameworkElement root;
    public List<Entry> Entries = new List<Entry>();
    bool busy, updated;

    T Find<T>(string name) where T : class { return root.FindName(name) as T; }
    static Brush Paint(string color) { return (Brush)new BrushConverter().ConvertFromString(color); }

    public MainWindow(Installer installer, bool dark) {
        this.installer = installer;
        Title = "Установка VLESS VPN";
        Width = 580; Height = 640; ResizeMode = ResizeMode.CanMinimize; WindowStartupLocation = WindowStartupLocation.CenterScreen;
        MaxHeight = SystemParameters.WorkArea.Height;
        var colors = dark
            ? "Paper #171a24 Ink #f2f3f8 Soft #a9afc2 Line #2c3040 Field #232736 Selected #27336b Blue #1f45ff Accent #a9b8ff Bad #ff9d8a Good #7fdca0 Track #7d8396"
            : "Paper #ffffff Ink #14161f Soft #5a6072 Line #e3e5ec Field #f1f2f6 Selected #e8ecff Blue #1f45ff Accent #1f45ff Bad #b52a13 Good #17713a Track #7d8396";
        var parts = colors.Split(' ');
        for (int i = 0; i < parts.Length; i += 2) Resources[parts[i]] = Paint(parts[i + 1]);
        using (var xaml = Assembly.GetExecutingAssembly().GetManifestResourceStream("window")) root = (FrameworkElement)XamlReader.Load(xaml);
        Content = root;

        Find<Button>("Main").Click += async (s, e) => { if (Find<UIElement>("LastPage").IsVisible) Close(); else await Install(); };
        Find<Button>("Remove").Click += async (s, e) => {
            var text = "Удалить Xray, посредника и файлы расширения?\n\nПапка " + Machine.Target + " удалится насовсем. Python и браузер останутся.";
            if (MessageBox.Show(this, text, Title, MessageBoxButton.OKCancel, MessageBoxImage.Question, MessageBoxResult.Cancel) == MessageBoxResult.OK) await Uninstall();
        };
        Find<Button>("Help").Click += (s, e) => ShowLast();
        Find<Button>("Back").Click += (s, e) => ShowList();
        Find<TextBox>("Folder").Text = Path.Combine(Machine.Target, "extension");
        CopyOnClick("CopyPage", "chrome://extensions");
        CopyOnClick("CopyFolder", Find<TextBox>("Folder").Text);
        Closing += (s, e) => { if (busy) { e.Cancel = true; Say("Дождитесь окончания, потом окно можно закрыть."); } };
    }

    void CopyOnClick(string name, string text) {
        var button = Find<Button>(name);
        button.Click += (s, e) => {
            try { Clipboard.SetText(text); button.Content = "Скопировано"; }
            catch (System.Runtime.InteropServices.ExternalException) { button.Content = "Не вышло"; } // буфер занят другой программой
        };
    }

    void Say(string text) { Find<TextBlock>("Subtitle").Text = text; }
    void Complain(string text) {
        var box = Find<TextBox>("Problem");
        box.Text = text; box.Visibility = text == "" ? Visibility.Collapsed : Visibility.Visible;
        if (text != "") box.BringIntoView();
    }

    void SetBusy(bool on) {
        busy = on;
        var spinner = Find<FrameworkElement>("Spinner");
        spinner.Visibility = on ? Visibility.Visible : Visibility.Hidden;
        var turn = new RotateTransform(0, 34, 34);
        spinner.RenderTransform = turn;
        if (on && SystemParameters.ClientAreaAnimation)
            turn.BeginAnimation(RotateTransform.AngleProperty, new DoubleAnimation(0, 360, TimeSpan.FromSeconds(1)) { RepeatBehavior = RepeatBehavior.Forever });
        Draw();
    }

    public async Task Scan() {
        Say("Проверяю, что уже установлено…");
        SetBusy(true);
        Entries = await Task.Run(() => installer.Scan());
        SetBusy(false);
        ShowList();
    }

    Entry Get(string id) { return Entries.First(e => e.Id == id); }

    // Без Python посредник и установка Xray не работают.
    public string Missing() {
        var python = Get("python");
        return Entries.Any(e => e.Checked && (e.Id == "xray" || e.Id == "host")) && !python.Checked && !python.IsInstalled
            ? "Нужен Python: отметьте его или выберите установленную версию." : "";
    }

    public async Task Install() {
        Complain(Missing());
        if (Missing() != "") return;
        var chosen = Entries.Where(e => e.Checked).ToList();
        var python = Get("python").Version;
        updated = Get("host").Installed.Count > 0;
        var errors = new List<string>();
        foreach (var e in chosen) e.State = "";
        SetBusy(true);
        // Порядок важен: сначала Python, потом то, что на нём работает.
        foreach (var e in chosen) {
            // Без Python их не поставить, ошибка про него уже есть.
            if ((e.Id == "xray" || e.Id == "host") && Get("python").State == "failed") continue;
            e.State = "busy";
            Say(e.Name + ": устанавливаю…");
            Draw();
            var error = await Task.Run(() => installer.Install(e, python));
            e.State = error == "" ? "done" : "failed";
            if (error != "") errors.Add(error);
        }
        var states = chosen.ToDictionary(e => e.Id, e => e.State);
        Entries = await Task.Run(() => installer.Scan());
        foreach (var e in Entries) if (states.ContainsKey(e.Id)) {
            e.State = states[e.Id];
            if (e.State == "failed") e.Checked = true; // чтобы сразу попробовать ещё раз
        }
        SetBusy(false);
        if (errors.Count > 0) { ShowList(); Say("Установлено не всё"); Complain(string.Join("\n\n", errors.Distinct())); }
        else if (Get("xray").IsInstalled && Get("host").IsInstalled) ShowLast();
        else ShowList();
    }

    public async Task Uninstall() {
        Complain("");
        Say("Удаляю…");
        SetBusy(true);
        var error = await Task.Run(() => installer.Uninstall());
        Entries = await Task.Run(() => installer.Scan());
        SetBusy(false);
        ShowList();
        if (error == "") Say("Удалено. Само расширение уберите на странице chrome://extensions."); else Complain(error);
    }

    public void ShowList() { Page(false); Complain(""); Draw(); }
    public void ShowLast() {
        Page(true);
        Say(updated ? "Обновлено до версии " + installer.OwnVersion : "Установлено. Остался один шаг в браузере");
        Find<UIElement>("Updated").Visibility = updated ? Visibility.Visible : Visibility.Collapsed;
    }
    void Page(bool last) {
        Find<UIElement>("ListPage").Visibility = last ? Visibility.Collapsed : Visibility.Visible;
        Find<UIElement>("LastPage").Visibility = Find<UIElement>("Back").Visibility = last ? Visibility.Visible : Visibility.Collapsed;
        if (last) { Find<UIElement>("Help").Visibility = Find<UIElement>("Remove").Visibility = Visibility.Collapsed; Find<Button>("Main").Content = "Закрыть"; Find<Button>("Main").IsEnabled = true; }
    }

    void Refresh() {
        var any = Entries.Any(e => e.Checked);
        var main = Find<Button>("Main");
        main.IsEnabled = any && !busy;
        main.Content = busy ? "Подождите…" : Entries.Any(e => e.Checked && e.Id == "host" && e.Installed.Count > 0 && !e.IsInstalled) ? "Обновить" : "Установить";
        var exists = Entries.Any(e => (e.Id == "host" || e.Id == "xray") && e.Installed.Count > 0);
        Find<UIElement>("Remove").Visibility = exists && !busy ? Visibility.Visible : Visibility.Collapsed;
        Find<UIElement>("Help").Visibility = Entries.Any(e => e.Id == "host" && e.Installed.Count > 0) && !busy ? Visibility.Visible : Visibility.Collapsed;
        if (!busy) Say(any ? "Отметьте, что установить" : Entries.All(e => e.IsInstalled) ? "Всё уже установлено" : "Ничего не отмечено");
    }

    public void Draw() {
        var rows = Find<StackPanel>("Rows");
        rows.Children.Clear();
        foreach (var entry in Entries) rows.Children.Add(Row(entry));
        Refresh();
    }

    FrameworkElement Row(Entry e) {
        var line = new Border { BorderThickness = new Thickness(0, 0, 0, 1), Padding = new Thickness(0, 16, 0, 16) };
        line.SetResourceReference(Border.BorderBrushProperty, "Line");
        var grid = new Grid();
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(42) });
        grid.ColumnDefinitions.Add(new ColumnDefinition());
        grid.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        line.Child = grid;

        var box = new CheckBox { Style = (Style)root.FindResource("Tick"), IsChecked = e.Checked, IsEnabled = !busy && (e.CanRepeat || !e.IsInstalled),
            HorizontalAlignment = HorizontalAlignment.Left, VerticalAlignment = VerticalAlignment.Top };
        System.Windows.Automation.AutomationProperties.SetName(box, e.Name + " " + e.Version);
        box.Click += (s, a) => { e.Checked = box.IsChecked == true; Complain(""); Refresh(); };
        grid.Children.Add(box);

        var name = new TextBlock { FontSize = 16, FontWeight = FontWeights.SemiBold, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 2, 12, 0),
            Text = e.Name + (e.Versions.Count > 1 ? "" : " " + e.Version) };
        var middle = new StackPanel();
        middle.Children.Add(name);
        Grid.SetColumn(middle, 1);
        grid.Children.Add(middle);
        if (e.Versions.Count > 1) {
            var list = new WrapPanel();
            foreach (var v in e.Versions) {
                var version = v;
                var pill = new RadioButton { Style = (Style)root.FindResource("Version"), GroupName = e.Id, Content = v, IsChecked = v == e.Version, IsEnabled = !busy };
                pill.Click += (s, a) => { e.Select(version); e.State = ""; Complain(""); Draw(); };
                list.Children.Add(pill);
            }
            middle.Children.Add(list);
        }

        string text, color;
        if (e.State == "busy") { text = "Устанавливаю…"; color = "Accent"; }
        else if (e.State == "failed") { text = "Не удалось"; color = "Bad"; }
        else if (e.IsInstalled) { text = "Установлено"; color = "Good"; }
        else if (e.CanRepeat && e.Installed.Count > 0) { text = "Сейчас " + e.Installed[0]; color = "Accent"; }
        else { text = "Не установлено"; color = "Soft"; }
        var status = new TextBlock { Text = text, FontWeight = FontWeights.SemiBold, Margin = new Thickness(0, 3, 0, 0) };
        status.SetResourceReference(TextBlock.ForegroundProperty, color);
        Grid.SetColumn(status, 2);
        grid.Children.Add(status);
        return line;
    }
}

public static class Program {
    static bool Dark() {
        var light = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme", 1);
        return light is int && (int)light == 0;
    }

    [STAThread]
    public static void Main() {
        try {
            using (var installer = new Installer()) {
                var window = new MainWindow(installer, Dark());
                window.Loaded += async (s, e) => await window.Scan();
                new Application().Run(window);
            }
        } catch (Exception e) { MessageBox.Show(e.Message, "Установка VLESS VPN", MessageBoxButton.OK, MessageBoxImage.Error); }
    }
}
}
