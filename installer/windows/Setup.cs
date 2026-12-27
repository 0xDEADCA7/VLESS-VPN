// Установщик для Windows в одном файле. Собирается через build.py компилятором, который есть в самой Windows.
// Внутри лежит payload.zip: приложение, расширение и Xray.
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
    public bool Checked, CanRepeat;                // Xray и приложение можно поставить поверх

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
    const int MinBrowser = 123, MinFirefox = 128;

    public static string Local { get { return Environment.GetEnvironmentVariable("LOCALAPPDATA"); } }
    public static string Target { get { return Path.Combine(Local, "vless-ext"); } }
    public static string App { get { return Path.Combine(Target, "vless-vpn.exe"); } }
    // Brave читает раздел Chrome.
    static readonly string[] Makers = { @"Google\Chrome", @"Microsoft\Edge", "Chromium" };
    public static IEnumerable<string> Keys { get { return Makers.Select(b => @"Software\" + b + @"\NativeMessagingHosts\" + HostName); } }

    public const string FirefoxKey = @"Software\Mozilla\NativeMessagingHosts\" + HostName;

    public static Result Run(string file, string args, int seconds, byte[] input = null) {
        var result = new Result();
        var info = new ProcessStartInfo(file, args) {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true,
            StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
        };
        try {
            using (var p = Process.Start(info)) {
                if (input != null) p.StandardInput.BaseStream.Write(input, 0, input.Length);
                p.StandardInput.Close();
                var output = p.StandardOutput.ReadToEndAsync();
                var error = p.StandardError.ReadToEndAsync();
                if (!p.WaitForExit(seconds * 1000)) { p.Kill(); result.Error = "Нет ответа: " + Path.GetFileName(file); return result; }
                result.Out = output.Result.Trim(); result.Error = error.Result.Trim(); result.Code = p.ExitCode;
            }
        } catch (Exception e) { result.Error = e.Message; }
        return result;
    }

    public static string Xray() {
        var exe = Path.Combine(Target, "xray.exe");
        return File.Exists(exe) ? Regex.Match(Run(exe, "version", 15).Out, @"^Xray (\S+)").Groups[1].Value : "";
    }

    public static string Host() {
        var file = Path.Combine(Target, "version.txt");
        using (var key = Registry.CurrentUser.OpenSubKey(Keys.First()))
            return key != null && File.Exists(file) ? File.ReadAllText(file).Trim() : "";
    }

    public static List<string> Browsers() {
        var found = new List<string>();
        foreach (var b in new[] { new[] { "chrome.exe", "Google Chrome" }, new[] { "msedge.exe", "Microsoft Edge" }, new[] { "brave.exe", "Brave" }, new[] { "firefox.exe", "Firefox" } })
            foreach (var root in new[] { @"HKEY_CURRENT_USER\Software", @"HKEY_LOCAL_MACHINE\Software", @"HKEY_LOCAL_MACHINE\Software\WOW6432Node" }) {
                var path = (Registry.GetValue(root + @"\Microsoft\Windows\CurrentVersion\App Paths\" + b[0], "", null) as string ?? "").Trim('"');
                if (path == "" || !File.Exists(path)) continue;
                var info = FileVersionInfo.GetVersionInfo(path);
                // Chromium тоже записывает себя как chrome.exe.
                if (info.ProductMajorPart >= (b[1] == "Firefox" ? MinFirefox : MinBrowser)) { found.Add((info.ProductName == "Chromium" ? "Chromium" : b[1]) + " " + info.ProductMajorPart); break; }
            }
        // Если в системе главный Firefox, он и в списке первый.
        var usual = Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice", "ProgId", null) as string ?? "";
        return usual.StartsWith("Firefox") ? found.OrderBy(b => b.StartsWith("Firefox") ? 0 : 1).ToList() : found;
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
        OwnVersion = File.ReadAllText(Path.Combine(Folder, "version.txt")).Trim();
        XrayVersion = File.ReadAllText(Path.Combine(Folder, "xray-version.txt")).Trim();
    }
    public void Dispose() { try { Directory.Delete(Folder, true); } catch (IOException) { } catch (UnauthorizedAccessException) { } }

    public List<Entry> Scan() {
        var xray = Task.Run(() => Machine.Xray());
        var browsers = Machine.Browsers();
        return new List<Entry> {
            new Entry("xray", "Xray", new[] { XrayVersion }, new[] { xray.Result }, true),
            new Entry("host", "Приложение и расширение", new[] { OwnVersion }, new[] { Machine.Host() }, true),
            new Entry("browser", "Браузер", browsers.Any(b => b.StartsWith("Google Chrome")) ? browsers : browsers.Concat(new[] { "Google Chrome" }), browsers, false)
        };
    }

    // Возвращает "" или понятное объяснение, почему не получилось.
    public string Install(Entry entry) {
        if (entry.Id == "browser") {
            var error = Winget("Google.Chrome", "");
            return Machine.Browsers().Any(b => b.StartsWith("Google Chrome")) ? "" : "Google Chrome: " + error + " Скачайте его с google.com/chrome.";
        }
        try {
            Directory.CreateDirectory(Machine.Target);
            return entry.Id == "xray" ? InstallXray() : InstallApp();
        }
        catch (IOException e) { return entry.Name + ": " + e.Message; }
        catch (UnauthorizedAccessException e) { return entry.Name + ": " + e.Message; }
    }

    string InstallXray() {
        if (!Replace(Path.Combine(Folder, "xray.exe"), Path.Combine(Machine.Target, "xray.exe"))) return Busy;
        return Machine.Xray() == XrayVersion ? "" : "Xray не запускается. Возможно, его заблокировал антивирус.";
    }

    string InstallApp() {
        if (!Replace(Path.Combine(Folder, "vless-vpn.exe"), Machine.App)) return Busy;
        var source = Path.Combine(Folder, "extension");
        foreach (var file in Directory.GetFiles(source, "*", SearchOption.AllDirectories)) {
            var target = Path.Combine(Machine.Target, "extension" + file.Substring(source.Length));
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            File.Copy(file, target, true);
        }
        Describe(Machine.HostName + ".json", "allowed_origins", "chrome-extension://" + Id("extension_id.txt") + "/", Machine.Keys);
        Describe(Machine.HostName + ".firefox.json", "allowed_extensions", Id("firefox_id.txt"), new[] { Machine.FirefoxKey });
        // До версии 0.13 вместо приложения был скрипт на Python.
        foreach (var name in new[] { "host.bat", "host.py", "links.py" }) File.Delete(Path.Combine(Machine.Target, name));
        File.WriteAllText(Path.Combine(Machine.Target, "version.txt"), OwnVersion);

        // Спрашиваем приложение так же, как это сделает браузер.
        var question = Encoding.UTF8.GetBytes("{\"cmd\":\"stop\"}");
        var answer = Machine.Run(Machine.App, "", 15, BitConverter.GetBytes(question.Length).Concat(question).ToArray());
        return answer.Out.Contains("\"stopped\"") ? "" : "Приложение не запускается. Возможно, его заблокировал антивирус.";
    }

    string Id(string file) { return File.ReadAllText(Path.Combine(Folder, file)).Trim(); }

    // Браузер находит приложение по этому описанию. У Firefox оно своё.
    static void Describe(string file, string allowed, string id, IEnumerable<string> keys) {
        var manifest = Path.Combine(Machine.Target, file);
        File.WriteAllText(manifest, "{\n  \"name\": \"" + Machine.HostName + "\",\n  \"description\": \"VLESS VPN\",\n  \"path\": \"" + Machine.App.Replace(@"\", @"\\")
            + "\",\n  \"type\": \"stdio\",\n  \"" + allowed + "\": [\"" + id + "\"]\n}\n", new UTF8Encoding(false));
        foreach (var name in keys) using (var key = Registry.CurrentUser.CreateSubKey(name)) key.SetValue("", manifest);
    }

    const string Busy = "VPN сейчас работает. Выключите VPN в расширении и нажмите «Установить» снова.";

    // Работающую программу Windows заменить не даёт.
    static bool Replace(string fresh, string target) {
        try { File.Copy(fresh, target, true); return true; }
        catch (IOException) { if (!File.Exists(target)) throw; }
        catch (UnauthorizedAccessException) { if (!File.Exists(target)) throw; }
        return false;
    }

    public string Uninstall() {
        foreach (var name in Machine.Keys.Concat(new[] { Machine.FirefoxKey })) Registry.CurrentUser.DeleteSubKeyTree(name, false);
        try { if (Directory.Exists(Machine.Target)) Directory.Delete(Machine.Target, true); return ""; }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
        return "Часть файлов занята. Закройте браузер и удалите папку вручную: " + Machine.Target;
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
        Width = 580; Height = 670; ResizeMode = ResizeMode.CanMinimize; WindowStartupLocation = WindowStartupLocation.CenterScreen;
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
            var text = "Удалить Xray, приложение и файлы расширения?\n\nПапка " + Machine.Target + " удалится насовсем. Браузер останется.";
            if (MessageBox.Show(this, text, Title, MessageBoxButton.OKCancel, MessageBoxImage.Question, MessageBoxResult.Cancel) == MessageBoxResult.OK) await Uninstall();
        };
        Find<Button>("Help").Click += (s, e) => ShowLast();
        Find<Button>("Back").Click += (s, e) => ShowList();
        Find<TextBox>("Folder").Text = Path.Combine(Machine.Target, "extension");
        CopyOnClick("CopyPage", "chrome://extensions");
        CopyOnClick("CopyFolder", Find<TextBox>("Folder").Text);
        Find<TextBox>("File").Text = Path.Combine(Machine.Target, @"extension\firefox\manifest.json");
        CopyOnClick("CopyDebug", Find<TextBox>("DebugPage").Text);
        CopyOnClick("CopyFile", Find<TextBox>("File").Text);
        Find<RadioButton>("ForChrome").Checked += (s, e) => ShowSteps(false);
        Find<RadioButton>("ForFirefox").Checked += (s, e) => ShowSteps(true);
        Find<Button>("Forever").Click += (s, e) => {
            try { Process.Start("https://github.com/0xDEADCA7/VLESS-VPN/blob/main/docs/install.md#firefox"); }
            catch (System.ComponentModel.Win32Exception) { Say("Откройте github.com/0xDEADCA7/VLESS-VPN, файл docs/install.md"); }
        };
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

    public async Task Install() {
        Complain("");
        var chosen = Entries.Where(e => e.Checked).ToList();
        updated = Get("host").Installed.Count > 0;
        var errors = new List<string>();
        foreach (var e in chosen) e.State = "";
        SetBusy(true);
        foreach (var e in chosen) {
            e.State = "busy";
            Say(e.Name + ": устанавливаю…");
            Draw();
            var error = await Task.Run(() => installer.Install(e));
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
        if (error == "") Say("Удалено. Само расширение уберите на странице chrome://extensions, в Firefox about:addons."); else Complain(error);
    }

    public void ShowList() { Page(false); Complain(""); Draw(); }
    public void ShowLast() {
        Page(true);
        Say(updated ? "Обновлено до версии " + installer.OwnVersion : "Установлено. Остался один шаг в браузере");
        Find<UIElement>("Updated").Visibility = updated ? Visibility.Visible : Visibility.Collapsed;
        // Показываем шаги для браузера, который выбран в списке.
        Find<RadioButton>(Get("browser").Version.StartsWith("Firefox") ? "ForFirefox" : "ForChrome").IsChecked = true;
    }
    void ShowSteps(bool firefox) {
        Find<UIElement>("ChromeSteps").Visibility = firefox ? Visibility.Collapsed : Visibility.Visible;
        Find<UIElement>("FirefoxSteps").Visibility = firefox ? Visibility.Visible : Visibility.Collapsed;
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
