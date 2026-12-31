using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net.Http;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Autograde.Core;
using Microsoft.VisualStudio.Shell;
using Microsoft.VisualStudio.Threading;
using Newtonsoft.Json.Linq;
using Forms = System.Windows.Forms;

namespace Autograde.VisualStudio
{
    public sealed class AssignmentControl : UserControl, IDisposable
    {
        readonly TextBox address = new TextBox { Text = "https://ai.cbchoi.info:20000" };
        readonly PasswordBox claim = new PasswordBox { MaxLength = 256 };
        readonly ListBox assignments = new ListBox { MinHeight = 85, MaxHeight = 180, DisplayMemberPath = "Label" };
        readonly ListBox acceptedAssignments = new ListBox { MinHeight = 60, MaxHeight = 180, DisplayMemberPath = "Label" };
        readonly TextBlock acceptedStatus = new TextBlock { TextWrapping = TextWrapping.Wrap };
        readonly Dictionary<string, string> workspacePaths = new Dictionary<string, string>(StringComparer.Ordinal);
        bool showClaim;
        readonly ListBox history = new ListBox { MinHeight = 60, MaxHeight = 200, IsSynchronizedWithCurrentItem = false };
        readonly TextBlock historyStatus = new TextBlock { Focusable = true, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 6, 0, 6) };
        readonly WrapPanel historyPager = new WrapPanel();
        Button historyFirst, historyPrevious, historyNext, historyLast, inspectButton, restoreButton;
        SubmissionHistoryPage historyPage;
        sealed class HistoryItem
        {
            public SubmissionVersion Value { get; set; }
            public string Title => (Value.Number.HasValue ? "버전 " + Value.Number + " · " : "") +
                Value.Received.ToOffset(TimeSpan.FromHours(9)).ToString("yyyy-MM-dd HH:mm:ss", System.Globalization.CultureInfo.InvariantCulture);
            public string Label => Title + "\n" + Value.Status + " · " + Value.Digest.Substring(7, 12);
            public override string ToString() => Label;
        }
        HistoryItem SelectedHistory => history.SelectedItem is HistoryItem item && item.Value.AssignmentId == Id && historyPage?.AssignmentId == Id
            ? item : throw new InvalidOperationException("현재 과제의 제출 기록을 조회하고 항목을 선택하세요.");
        readonly TextBox folder = new TextBox { IsReadOnly = true };
        readonly TextBox output = new TextBox { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 40, MaxHeight = 120, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        readonly TabControl pages = new TabControl();
        readonly StackPanel loginPanel = new StackPanel(), settingsPanel = new StackPanel(), footerActions = new StackPanel();
        readonly TextBlock identity = new TextBlock { TextWrapping = TextWrapping.Wrap };
        readonly TextBlock downloadStatus = new TextBlock { TextWrapping = TextWrapping.Wrap };
        readonly TextBox diagnosticText = new TextBox { IsReadOnly = true, TextWrapping = TextWrapping.Wrap, AcceptsReturn = true, MaxHeight = 160, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        readonly Expander diagnosticDetails = new Expander { Header = "다운로드 상세 · 문의번호" };
        readonly Expander settingsExpander = new Expander { Header = "서버 설정" };
        readonly Expander assignmentManagement = new Expander { Header = "과제 선택 · 새로고침" };
        readonly Expander folderManagement = new Expander { Header = "폴더 관리 · 다시 다운로드" };
        readonly Expander acceptedManagement = new Expander { Header = "수락 이력 · 다른 과제로 전환" };
        Button downloadButton, submitButton, folderButton, existingButton, cancelButton, logoutButton, documentButton;
        readonly DocumentSelectionState documentSelection = new DocumentSelectionState();
        DownloadDiagnostic downloadDiagnostic;
        bool showingInspected;
        readonly TextBox gradingOutput = new TextBox { IsReadOnly = true, AcceptsReturn = true, TextWrapping = TextWrapping.Wrap, MinHeight = 90, MaxHeight = 220, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
        readonly TextBlock receiptStatus = new TextBlock { Text = "이번 로그인에서 접수한 제출이 없습니다.", TextWrapping = TextWrapping.Wrap };
        readonly ResultView liveResult = new ResultView();
        readonly ResultView inspectedResult = new ResultView();
        sealed class ReceiptWatch
        {
            public string SubmissionId, Title;
            public DateTimeOffset Deadline;
            public bool Stopped;
        }
        ReceiptWatch receiptWatch;
        CancellationTokenSource gradingPoll;
        readonly TextBlock status = new TextBlock { Text = "연결 확인 전", TextWrapping = TextWrapping.Wrap };
        readonly List<Button> actions = new List<Button>();
        readonly DispatcherTimer health = new DispatcherTimer { Interval = TimeSpan.FromSeconds(30) };
        readonly CancellationTokenSource lifetime = new CancellationTokenSource();
        readonly JoinableTaskCollection pendingTasks = ThreadHelper.JoinableTaskContext.CreateCollection();
        readonly JoinableTaskFactory jobs;
        readonly ExamModeControl examMode;
        bool updatingAssignmentList;
        CancellationTokenSource operation;
        ServiceClient client;
        bool busy, probing, disposed;
        sealed class AssignmentItem
        {
            public JObject Value { get; set; }
            public string Label => (string)Value["course_key"] + " / " + (string)Value["title"];
        }
        sealed class AcceptedItem
        {
            public JObject Value { get; set; }
            public string Label => (string)Value["course_key"] + " / " + (string)Value["title"] + " · " +
                ((string)Value["status"] == "unavailable" ? "이용 불가" : (string)Value["status"] == "closed" ? "제출 마감" :
                    (bool?)Value["current_session_authorized"] == true ? "현재 연결" : "재연결 필요");
        }
        string Id => ServiceClient.Required((assignments.SelectedItem as AssignmentItem)?.Value, "assignment_id");
        JObject Selected => (assignments.SelectedItem as AssignmentItem)?.Value ?? throw new InvalidOperationException("과제를 선택하세요.");
        static readonly string SettingsPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AutogradeVS", "service.txt");

        public AssignmentControl()
        {
            ThemeResources.Apply(this, claim, new[] { assignments, history, acceptedAssignments }, address, folder, output, gradingOutput, diagnosticText);
            ThemeResources.Label(status);
            ThemeResources.Label(receiptStatus);
            ThemeResources.Tabs(pages);
            jobs = ThreadHelper.JoinableTaskContext.CreateFactory(pendingTasks);
            examMode = new ExamModeControl(jobs);
            address.TextChanged += (_, __) => { if (client != null && address.Text != client.BaseUrl) examMode.SetScope(null, null, null); };
            // Fixed chrome/actions, only the active tab scrolls. Never put all commands above the results.
            var layout = new Grid { Margin = new Thickness(8) };
            layout.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            layout.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
            layout.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            Content = layout;
            var header = new StackPanel { Margin = new Thickness(0, 0, 0, 8) }; layout.Children.Add(header);
            var toolbar = new Grid(); header.Children.Add(toolbar);
            toolbar.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            toolbar.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            toolbar.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            toolbar.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var brand = new TextBlock { Text = "Autograde " + typeof(AssignmentControl).Assembly.GetName().Version.ToString(3),
                VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
            ThemeResources.Label(brand); toolbar.Children.Add(brand);
            var chrome = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
            Grid.SetColumn(chrome, 1); toolbar.Children.Add(chrome);
            // Explicit rows prevent WrapPanel's independent margins from shifting toolbar buttons.
            toolbar.SizeChanged += (_, __) => {
                bool narrow = toolbar.ActualWidth < 300;
                Grid.SetRow(chrome, narrow ? 1 : 0); Grid.SetColumn(chrome, narrow ? 0 : 1);
                Grid.SetColumnSpan(chrome, narrow ? 2 : 1);
                chrome.Margin = new Thickness(0, narrow ? 6 : 0, 0, 0);
            };
            var settings = new Button { Content = "설정" };
            ThemeResources.Button(settings); settings.Click += (_, __) => { pages.SelectedIndex = 0; settingsExpander.IsExpanded = !settingsExpander.IsExpanded; };
            chrome.Children.Add(settings);
            status.Margin = new Thickness(0, 6, 0, 0);
            header.Children.Add(status); ThemeResources.Label(identity); header.Children.Add(identity);
            Grid.SetRow(pages, 1); layout.Children.Add(pages);
            var taskPanel = new StackPanel(); var resultPanel = new StackPanel(); var historyPanel = new StackPanel();
            foreach (var item in new[] { Tuple.Create("과제", taskPanel), Tuple.Create("결과", resultPanel), Tuple.Create("기록", historyPanel) })
                pages.Items.Add(new TabItem { Header = item.Item1, Content = new ScrollViewer { Content = item.Item2,
                    HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Padding = new Thickness(4) } });
            var footer = new StackPanel(); Grid.SetRow(footer, 2); layout.Children.Add(footer); footer.Children.Add(footerActions);
            documentButton = AddButton(taskPanel, "과제 설명 열기", OpenDocumentAsync);
            documentButton.ToolTip = "최신 과제 설명을 별도 읽기 전용 창으로 엽니다. 받은 README와 답안을 덮어쓰지 않습니다.";
            ThemeResources.Label(downloadStatus); taskPanel.Children.Add(downloadStatus);
            taskPanel.Children.Add(diagnosticDetails);
            var diagPanel = new StackPanel(); diagnosticDetails.Content = diagPanel; diagPanel.Children.Add(diagnosticText);
            var copy = new Button { Content = "진단 정보 복사" }; ThemeResources.Button(copy);
            copy.Click += (_, __) => { try { Clipboard.SetText(diagnosticText.Text); } catch (Exception) { output.Text = "클립보드를 사용할 수 없습니다. 상세 내용을 선택해 복사하세요."; } };
            diagPanel.Children.Add(copy); diagnosticDetails.Visibility = Visibility.Collapsed;
            settingsExpander.Content = settingsPanel; taskPanel.Children.Add(settingsExpander);
            taskPanel.Children.Add(loginPanel);
            taskPanel.Children.Add(new Expander { Header = "시험 모드 · 별도 Agent 상태", Content = examMode });
            var panel = settingsPanel;
            AddLabel(panel, "API 서버 주소 (HTTPS 또는 localhost HTTP)"); panel.Children.Add(address);
            AddButton(panel, "주소 적용 / 연결 확인", async ct =>
            {
                var normalized = ServiceClient.NormalizeAddress(address.Text);
                if (client != null && normalized != client.BaseUrl)
                {
                    ClearScreen();
                    try { await client.LogoutAsync(ct); } catch (Exception) { }
                }
                if (client == null || client.BaseUrl != normalized) { client?.Dispose(); client = new ServiceClient(normalized); }
                address.Text = normalized;
                Directory.CreateDirectory(Path.GetDirectoryName(SettingsPath));
                File.WriteAllText(SettingsPath, normalized); // Public address only, never credentials.
                await ProbeAsync(ct);
            });
            panel = loginPanel;
            AddLabel(panel, "학생 웹에서 과제 수령 코드를 발급받으세요. 로그인 정보는 저장하지 않습니다.");
            AddLabel(panel, "과제 수령 코드 (비밀번호가 아님 / 저장하지 않음)"); panel.Children.Add(claim);
            AddButton(panel, "코드로 로그인", async ct =>
            {
                RequireClient(); var code = claim.Password; claim.Clear();
                var next = new ServiceClient(client.BaseUrl);
                string id;
                try { id = await next.LoginAsync(code, ct); }
                catch
                {
                    if (next.ClaimRedeemed) { client.Dispose(); client = next; ClearScreen(); }
                    else next.Dispose();
                    throw;
                }
                finally { code = null; }
                var previous = client; client = next; ClearScreen();
                previous.Dispose(); // The successful claim has already replaced the previous server session.
                showClaim = false;
                await ReloadAsync(id, ct);
                settingsExpander.IsExpanded = false; pages.SelectedIndex = 0;
                output.Text = string.IsNullOrWhiteSpace(folder.Text)
                    ? "수락 완료 · 처음이면 새 폴더에 다운로드하고, 이미 받았다면 ‘기존 과제 이어하기’를 선택하세요."
                    : "수락 완료 · 기존 과제 폴더를 연결했습니다. 제출 대상과 경로를 확인하세요.\n" + folder.Text;
                try { await ReloadAcceptedAsync(ct); }
                catch (Exception ex) when (!(ex is OperationCanceledException)) { acceptedStatus.Text = "수락 이력을 불러오지 못했습니다. 수락 이력 새로고침으로 다시 확인하세요."; }
            });
            var management = new StackPanel(); assignmentManagement.Content = management; taskPanel.Children.Add(assignmentManagement); panel = management;
            AddButton(panel, "과제 새로고침", ct => ReloadAsync(null, ct));
            panel.Children.Add(assignments);
            assignments.SelectionChanged += (_, __) => {
                ThreadHelper.ThrowIfNotOnUIThread();
                ClearHistory(); inspectedResult.Clear();
                documentSelection.Select((string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"]);
                RestoreWorkspace();
                if (downloadDiagnostic != null) output.Clear();
                ClearDownloadState(); UpdateCompactState();
            };
            downloadButton = AddButton(footerActions, "과제 다운로드 · 열기", DownloadAsync);
            existingButton = AddButton(footerActions, "기존 과제 이어하기 · 폴더 선택", AttachWorkspaceAsync);
            var acceptedPanel = new StackPanel(); acceptedManagement.Content = acceptedPanel; taskPanel.Children.Add(acceptedManagement);
            AddButton(acceptedPanel, "새 과제 수락 · 다른 과제 재연결", ct =>
            {
                showClaim = true; pages.SelectedIndex = 0; UpdateCompactState(); claim.Focus();
                output.Text = "학생 웹에서 진행할 과제의 새 수령 코드를 발급받으세요. 로그인하면 제출 대상이 바뀝니다. 기존 파일은 유지됩니다.";
                return Task.CompletedTask;
            });
            acceptedPanel.Children.Add(acceptedAssignments); ThemeResources.Label(acceptedStatus); acceptedPanel.Children.Add(acceptedStatus);
            AddButton(acceptedPanel, "수락 이력 새로고침", ReloadAcceptedAsync);
            AddButton(acceptedPanel, "선택 과제로 전환 안내", ct =>
            {
                var selected = (acceptedAssignments.SelectedItem as AcceptedItem)?.Value
                    ?? throw new InvalidOperationException("수락 이력에서 과제를 선택하세요.");
                if ((bool?)selected["can_reconnect"] != true)
                    output.Text = "이 과제는 지금 재연결할 수 없습니다. 교수자에게 공개·수강 상태를 확인하세요. 기존 파일은 ‘기존 과제 이어하기’로 열 수 있습니다.";
                else if ((bool?)selected["current_session_authorized"] == true)
                    output.Text = "현재 연결된 과제입니다. 기존 과제 이어하기로 받은 폴더를 선택하거나 새 폴더에 다운로드하세요.";
                else
                {
                    showClaim = true; UpdateCompactState(); claim.Focus();
                    output.Text = (string)selected["title"] + " 과제의 새 수령 코드를 학생 웹에서 발급받아 입력하세요. 로그인 후 기존 폴더를 연결합니다. 재다운로드는 필요하지 않습니다.";
                }
                return Task.CompletedTask;
            });
            var folderPanel = new StackPanel(); folderManagement.Content = folderPanel; taskPanel.Children.Add(folderManagement); panel = folderPanel;
            AddButton(panel, "기존 과제 이어하기 · 다른 폴더 선택", AttachWorkspaceAsync);
            AddButton(panel, "새 폴더에 다시 받기", DownloadAsync);
            AddLabel(panel, "현재 제출 대상 폴더"); panel.Children.Add(folder);
            folderButton = AddButton(footerActions, "과제 폴더 열기", async ct =>
            {
                RequireClient();
                if (string.IsNullOrWhiteSpace(folder.Text)) throw new InvalidOperationException("먼저 과제를 다운로드하거나 기존 과제 폴더를 선택하세요.");
                Bundle.VerifyWorkspace(folder.Text, client.BaseUrl, Id);
                var diagnostic = downloadDiagnostic = new DownloadDiagnostic { Stage = "opening", Outcome = "succeeded" };
                diagnosticDetails.Visibility = Visibility.Visible;
                await OpenDownloadedFolderAsync(folder.Text, ct, diagnostic);
                await ReportDownloadAsync(Id, diagnostic);
                ShowDownloadDiagnostic(diagnostic, folder.Text);
            });
            submitButton = AddButton(footerActions, "파일 확인 후 제출", async ct =>
            {
                await jobs.SwitchToMainThreadAsync(ct);
                RequireClient(); string id = Id, root = folder.Text;
                if (!CanSubmitSelected()) throw new InvalidOperationException("이 과제는 현재 제출할 수 없습니다. 마감·공개 상태를 수락 이력에서 새로 확인하거나 교수자에게 문의하세요.");
                if (string.IsNullOrWhiteSpace(root)) throw new InvalidOperationException("제출 폴더를 선택하세요.");
                WorkspaceBinding.VerifyActive(root, WorkspaceOpener.CurrentDirectory(), client.BaseUrl, id);
                if (MessageBox.Show("VS에서 모두 저장(Ctrl+Shift+S)했나요? 저장된 디스크 파일만 제출합니다.", "Autograde", MessageBoxButton.OKCancel) != MessageBoxResult.OK) return;
                var snapshot = await Task.Run(() => { Bundle.VerifyWorkspace(root, client.BaseUrl, id); return Bundle.CreateSubmission(root, ct); }, ct);
                await jobs.SwitchToMainThreadAsync(ct);
                if (!SubmissionReviewDialog.Confirm(this, (string)Selected["title"], root, snapshot))
                {
                    output.Text = "제출을 취소했습니다. 서버로 파일을 보내지 않았습니다.";
                    return;
                }
                ct.ThrowIfCancellationRequested();
                WorkspaceBinding.VerifyActive(root, WorkspaceOpener.CurrentDirectory(), client.BaseUrl, id);
                ClearHistory(); // The server could receive the upload even if the response is lost.
                var submitted = await client.SubmitAsync(id, snapshot.Archive, ct);
                Selected["latest_submission"] = submitted;
                var submission = ServiceClient.Required(submitted, "submission_id");
                PauseGradingWatch();
                inspectedResult.Clear();
                showingInspected = false;
                receiptWatch = new ReceiptWatch { SubmissionId = submission,
                    Title = (string)Selected["course_key"] + " / " + (string)Selected["title"],
                    Deadline = DateTimeOffset.UtcNow.AddMinutes(2), Stopped = false };
                receiptStatus.Text = "제출 접수 완료 · " + receiptWatch.Title + "\n접수번호: " + submission +
                    "\n서버 접수 시각: " + (string)submitted["received_at"];
                var initial = GradingPoller.ReceiptResult(submitted);
                gradingOutput.Text = "채점 상태: " + GradingPoller.Label((string)initial["state"]) + "\n접수번호를 기준으로 결과를 확인합니다.";
                liveResult.Show(initial, "이번 제출 · " + receiptWatch.Title);
                pages.SelectedIndex = 1;
                liveResult.BringIntoView();
                output.Text = "제출이 접수되었습니다. 상단의 내 제출 결과를 확인하세요.";
            });
            panel = resultPanel;
            panel.Children.Add(receiptStatus); panel.Children.Add(liveResult); panel.Children.Add(inspectedResult);
            panel.Children.Add(new Expander { Header = "채점 처리 상태", Content = gradingOutput });
            AddButton(panel, "최신 결과 확인", async ct =>
            {
                RequireClient(); string id = Id; await ReloadAsync(id, ct);
                var submission = AssignmentSelection.LatestSubmissionId(Selected);
                if (submission == null)
                {
                    showingInspected = true; liveResult.Clear();
                    inspectedResult.ShowNoSubmission((string)Selected["title"]);
                    pages.SelectedIndex = 1; inspectedResult.BringIntoView();
                    output.Text = "선택 과제에 접수된 제출이 없습니다. 파일을 준비하고 저장한 뒤 제출하세요.";
                    return;
                }
                var result = await client.ResultAsync(submission, ct);
                if (receiptWatch?.SubmissionId == submission)
                {
                    showingInspected = false;
                    inspectedResult.Clear();
                    liveResult.Show(result, "마지막 접수 · " + receiptWatch.Title);
                    liveResult.BringIntoView();
                }
                else ShowResult(result, context: "선택 과제의 최신 제출 · " + (string)Selected["title"]);
            });
            panel = historyPanel;
            AddButton(panel, "제출 기록 조회", ct => LoadHistoryAsync(1, null, ct));
            ThemeResources.Label(historyStatus); panel.Children.Add(historyStatus);
            System.Windows.Automation.AutomationProperties.SetLiveSetting(historyStatus, System.Windows.Automation.AutomationLiveSetting.Polite);
            System.Windows.Automation.AutomationProperties.SetName(history, "최근 제출순 · 한국 시간");
            ScrollViewer.SetHorizontalScrollBarVisibility(history, ScrollBarVisibility.Disabled);
            var entry = new FrameworkElementFactory(typeof(TextBlock));
            entry.SetValue(TextBlock.TextWrappingProperty, TextWrapping.Wrap);
            entry.SetBinding(TextBlock.TextProperty, new System.Windows.Data.Binding(nameof(HistoryItem.Label)));
            history.ItemTemplate = new DataTemplate { VisualTree = entry };
            history.SelectionChanged += (_, __) => UpdateHistoryActions();
            panel.Children.Add(history);
            panel.Children.Add(historyPager);
            historyFirst = AddButton(historyPager, "처음", ct => LoadHistoryAsync(1, historyPage, ct));
            historyPrevious = AddButton(historyPager, "이전", ct => LoadHistoryAsync(historyPage.Page - 1, historyPage, ct));
            historyNext = AddButton(historyPager, "다음", ct => LoadHistoryAsync(historyPage.Page + 1, historyPage, ct));
            historyLast = AddButton(historyPager, "끝", ct => LoadHistoryAsync(historyPage.Pages, historyPage, ct));
            foreach (var button in historyPager.Children.OfType<Button>())
            {
                button.Margin = new Thickness(0, 6, 4, 0);
                var label = ((TextBlock)button.Content).Text + " 페이지";
                button.ToolTip = label;
                System.Windows.Automation.AutomationProperties.SetName(button, label);
            }
            inspectButton = AddButton(panel, "선택 기록의 결과 확인", async ct =>
            {
                RequireClient(); var item = SelectedHistory; var current = client; long generation = documentSelection.Generation;
                var result = await current.HistoricalResultAsync(item.Value, ct);
                ct.ThrowIfCancellationRequested();
                if (IsAssignmentCurrent(current, generation, item.Value.AssignmentId) && ReferenceEquals(history.SelectedItem, item))
                    ShowResult(result, context: "과거 제출 기록 · " + (string)Selected["title"] + " · " + item.Title + " KST");
            });
            var restorePanel = new StackPanel(); panel.Children.Add(new Expander { Header = "이전 코드 복원", Content = restorePanel });
            AddLabel(restorePanel, "공용 PC에 복원한 파일은 직접 지워야 합니다. 복원은 자동으로 제출되지 않습니다.");
            restoreButton = AddButton(restorePanel, "선택 기록을 새 폴더로 복원", async ct =>
            {
                RequireClient(); var item = SelectedHistory; string id = Id; var current = client; long generation = documentSelection.Generation;
                bool IsSelected() => IsAssignmentCurrent(current, generation, id) && ReferenceEquals(history.SelectedItem, item);
                using (var dialog = new Forms.FolderBrowserDialog { Description = item.Title + " KST\n새 폴더에 복원합니다. 상위 폴더를 선택하세요." })
                {
                    if (dialog.ShowDialog() != Forms.DialogResult.OK || !IsSelected()) return;
                    var target = Path.Combine(WorkspaceBinding.DownloadParent(dialog.SelectedPath), "autograde-restore-" + Guid.NewGuid().ToString("N"));
                    var bytes = await current.SourceAsync(item.Value, ct);
                    if (!IsSelected()) return;
                    await Task.Run(() => Bundle.ExtractSubmission(bytes, target, current.BaseUrl, id, ct), ct);
                    if (!IsSelected()) return;
                    RememberWorkspace(target);
                    await OpenDownloadedFolderAsync(target, ct);
                }
            });
            ClearHistory();
            logoutButton = AddButton(chrome, "로그아웃", async ct =>
            {
                // Logout must work even when the address textbox is invalid or unapplied.
                ClearScreen();
                try { if (client != null) await client.LogoutAsync(ct); }
                finally { ClearScreen(); status.Text = "로그아웃됨 · 서버 연결은 별도 확인"; output.Text = "이 IDE의 로그인 정보를 지웠습니다."; }
            });
            foreach (Button button in chrome.Children.OfType<Button>()) {
                button.Margin = new Thickness(8, 0, 0, 0);
                button.MinWidth = 64;
                button.VerticalAlignment = VerticalAlignment.Center;
            }
            var cancel = cancelButton = new Button { Content = "현재 작업 취소", Margin = new Thickness(0, 5, 0, 0), Visibility = Visibility.Collapsed };
            ThemeResources.Button(cancel);
            cancel.Click += (_, __) => operation?.Cancel(); footer.Children.Add(cancel);
            // Persistent, bounded status: errors are not lost in a disappearing notification.
            footer.Children.Add(output);
            output.TextChanged += (_, __) => UpdateOutputVisibility();
            UpdateOutputVisibility();
            try { if (File.Exists(SettingsPath) && new FileInfo(SettingsPath).Length < 2048) address.Text = ServiceClient.NormalizeAddress(File.ReadAllText(SettingsPath)); }
            catch (Exception) { }
            try { client = new ServiceClient(ServiceClient.NormalizeAddress(address.Text)); } catch (Exception) { settingsExpander.IsExpanded = true; }
            UpdateCompactState();
            health.Tick += HealthTick; health.Start();
            Unloaded += (_, __) => health.Stop();
            Loaded += (_, __) => { if (!disposed) health.Start(); };
        }

        static void AddLabel(Panel panel, string text)
        {
            var label = new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 8, 0, 4) };
            ThemeResources.Label(label);
            panel.Children.Add(label);
        }
        Button AddButton(Panel panel, string title, Func<CancellationToken, Task> action)
        {
            var button = new Button { Content = new TextBlock { Text = title, TextWrapping = TextWrapping.Wrap }, Margin = new Thickness(0, 6, 0, 0) };
            ThemeResources.Button(button);
            button.Click += (_, __) => jobs.RunAsync(async () =>
            {
                if (busy || disposed) return;
                busy = true; actions.ForEach(b => b.IsEnabled = false); address.IsEnabled = claim.IsEnabled = assignments.IsEnabled = history.IsEnabled = false;
                cancelButton.Visibility = Visibility.Visible;
                operation = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
                try { await action(operation.Token); }
                catch (OperationCanceledException) { output.Text = "작업 취소 또는 요청 시간 초과. 제출 중이었다면 최신 결과를 먼저 확인하세요."; }
                catch (ServiceError ex) { output.Text = ex.Message + "\n401이면 새 수령 코드로 로그인하세요. 제출 결과가 불명확하면 먼저 최신 결과를 확인하세요."; }
                catch (HttpRequestException) { output.Text = "서버에 연결할 수 없습니다. API 주소, 인증서, 방화벽을 확인하세요."; }
                catch (Exception ex) when (ex is ArgumentException || ex is InvalidDataException || ex is InvalidOperationException) { output.Text = ex.Message; }
                catch (DownloadFailure ex) { output.Text = ex.Code + "\n" + DownloadDiagnostic.Guidance(ex.Code); }
                catch (Exception) { output.Text = "작업 실패. 폴더 접근 권한과 서버 응답을 확인하세요. 다운로드 실패만으로 다시 수락할 필요는 없습니다."; }
                finally
                {
                    operation.Dispose(); operation = null; busy = false;
                    actions.ForEach(b => b.IsEnabled = true); address.IsEnabled = claim.IsEnabled = assignments.IsEnabled = true;
                    if (client?.HasSession != true) ClearScreen(false);
                    else StartGradingWatch();
                    cancelButton.Visibility = Visibility.Collapsed; UpdateCompactState();
                }
            }).FileAndForget("Autograde/Action");
            actions.Add(button); panel.Children.Add(button);
            return button;
        }
        void UpdateOutputVisibility() => output.Visibility = string.IsNullOrWhiteSpace(output.Text) ? Visibility.Collapsed : Visibility.Visible;

        void UpdateCompactState()
        {
            UpdateHistoryActions();
            bool authenticated = client?.HasSession == true;
            loginPanel.Visibility = authenticated && !showClaim ? Visibility.Collapsed : Visibility.Visible;
            if (logoutButton != null) logoutButton.Visibility = authenticated ? Visibility.Visible : Visibility.Collapsed;
            assignmentManagement.Visibility = folderManagement.Visibility = acceptedManagement.Visibility = authenticated ? Visibility.Visible : Visibility.Collapsed;
            ((TabItem)pages.Items[1]).IsEnabled = ((TabItem)pages.Items[2]).IsEnabled = authenticated;
            if (!authenticated) pages.SelectedIndex = 0;
            var selected = (assignments.SelectedItem as AssignmentItem)?.Value;
            if (!updatingAssignmentList)
                examMode.SetScope(authenticated && address.Text == client.BaseUrl ? client : null,
                    authenticated ? client.BaseUrl : null, authenticated ? (string)selected?["assignment_id"] : null);
            identity.Text = selected == null ? "수령 코드로 과제를 시작하거나 기존 과제 폴더를 여세요." :
                "현재 제출 과제: " + (string)selected["course_key"] + " · " + (string)selected["title"] +
                (string.IsNullOrWhiteSpace(folder.Text) ? "\n연결된 제출 폴더 없음" : "\n제출 폴더: " + folder.Text);
            bool ready = false;
            if (authenticated && selected != null && !string.IsNullOrWhiteSpace(folder.Text))
                try { Bundle.VerifyWorkspace(folder.Text, client.BaseUrl, (string)selected["assignment_id"]); ready = true; } catch (Exception) { }
            if (downloadButton != null) downloadButton.Visibility = authenticated && selected != null && !ready ? Visibility.Visible : Visibility.Collapsed;
            if (submitButton != null) submitButton.Visibility = authenticated && ready && CanSubmitSelected() ? Visibility.Visible : Visibility.Collapsed;
            if (folderButton != null) folderButton.Visibility = authenticated && ready ? Visibility.Visible : Visibility.Collapsed;
            if (existingButton != null) existingButton.Visibility = ready ? Visibility.Collapsed : Visibility.Visible;
            if (downloadDiagnostic == null) downloadStatus.Text = ready ?
                (CanSubmitSelected() ? "기존 파일 연결 완료 · IDE에서 이 폴더를 열고 저장한 뒤 제출하세요." : "파일은 연결되어 있지만 현재 제출할 수 없습니다. 수락 이력에서 마감·공개 상태를 확인하세요.") :
                authenticated ? "처음이면 새로 다운로드 · 이미 받았다면 ‘기존 과제 이어하기’를 선택하세요." : "IDE 재시작 후에는 해당 과제의 새 수령 코드로 로그인하세요. 받은 파일은 그대로 사용할 수 있습니다.";
            UpdateDocumentNotice();
        }
        void UpdateDocumentNotice()
        {
            if (documentButton == null) return;
            var selected = (assignments.SelectedItem as AssignmentItem)?.Value;
            documentButton.Visibility = Visibility.Collapsed;
            if (client?.HasSession != true || selected == null) return;
            try
            {
                var metadata = DocumentMetadata.Parse(selected["document"]);
                if (metadata == null) return;
                documentButton.Content = new TextBlock { Text = documentSelection.Label(metadata) + " · 열기", TextWrapping = TextWrapping.Wrap };
                documentButton.IsEnabled = !busy;
            }
            catch (InvalidDataException)
            {
                documentButton.Content = new TextBlock { Text = "설명 정보 확인 실패 · 과제 새로고침", TextWrapping = TextWrapping.Wrap };
                documentButton.IsEnabled = false;
            }
            documentButton.Visibility = Visibility.Visible;
        }
        bool IsAssignmentCurrent(ServiceClient current, long generation, string id) => !disposed &&
            ReferenceEquals(client, current) && current.HasSession && documentSelection.IsCurrent(generation, id);
        async Task OpenDocumentAsync(CancellationToken ct)
        {
            RequireClient(); var current = client; string id = Id, title = (string)Selected["title"];
            long generation = documentSelection.Generation;
            AssignmentDocument document;
            try { document = await current.DocumentAsync(id, ct); }
            catch (Exception)
            {
                if (disposed || !ReferenceEquals(client, current) || !documentSelection.IsCurrent(generation, id)) return;
                throw;
            }
            if (!IsAssignmentCurrent(current, generation, id)) return;
            ct.ThrowIfCancellationRequested();
            if (document == null)
            {
                Selected["document"] = JValue.CreateNull(); UpdateDocumentNotice();
                output.Text = "이 과제 또는 서버는 별도 설명 보기를 지원하지 않습니다. 받은 README를 확인하세요. 파일은 변경하지 않았습니다.";
                return;
            }
            Selected["document"] = document.Metadata.ToJson();
            await jobs.SwitchToMainThreadAsync(ct);
            AssignmentDocumentDialog.Open(this, title, document);
            if (!IsAssignmentCurrent(current, generation, id)) return;
            documentSelection.MarkRead(generation, document); UpdateDocumentNotice();
        }
        async Task RefreshDocumentMetadataAsync(CancellationToken ct)
        {
            var current = client; string id = documentSelection.AssignmentId;
            long generation = documentSelection.Generation;
            if (busy || current?.HasSession != true || id == null) return;
            try
            {
                var items = await current.AssignmentsAsync(ct);
                if (!IsAssignmentCurrent(current, generation, id)) return;
                var selected = items.OfType<JObject>().FirstOrDefault(item => (string)item["assignment_id"] == id && (string)item["delivery_mode"] == "bundle");
                // Never substitute another assignment if the selected assignment became unavailable.
                Selected["document"] = selected?["document"]?.DeepClone() ?? JValue.CreateNull();
                UpdateDocumentNotice();
            }
            catch (Exception)
            {
                if (disposed || !ReferenceEquals(client, current)) return;
                // Network failures keep the last notice; the explicit open action can be retried.
                // Lost authentication belongs to this client, even if selection changed meanwhile.
                if (!current.HasSession && !busy)
                {
                    if (receiptWatch != null) ShowExpiredSession(receiptWatch);
                    else
                    {
                        ClearScreen(false); status.Text = "로그인이 만료되었습니다. 새 수령 코드로 로그인하세요.";
                        output.Text = "설명 자동 확인 중 로그인 갱신에 실패했습니다. 저장한 파일과 제출은 유지됩니다. 새 수령 코드로 로그인하세요.";
                    }
                }
            }
        }
        async Task DownloadAsync(CancellationToken ct)
        {
            RequireClient(); var selected = Selected; string id = Id;
            using (var dialog = new Forms.FolderBrowserDialog { Description = "새 과제 폴더를 만들 상위 폴더를 선택하세요." })
            {
                if (dialog.ShowDialog() != Forms.DialogResult.OK) return;
                var diagnostic = downloadDiagnostic = new DownloadDiagnostic();
                pages.SelectedIndex = 0; diagnosticDetails.Visibility = Visibility.Visible;
                var target = Path.Combine(WorkspaceBinding.DownloadParent(dialog.SelectedPath), "autograde-" + DateTime.Now.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N").Substring(0, 6));
                IProgress<string> progress = new Progress<string>(value => { if (downloadDiagnostic == diagnostic) downloadStatus.Text = diagnostic.Summary; });
                Action<string> stage = value => {
                    diagnostic.Stage = value;
                    progress.Report(value);
                };
                try {
                    stage("requesting"); await ReportDownloadAsync(id, diagnostic);
                    var bytes = await client.StarterAsync(selected, ct, stage);
                    stage("installing");
                    await Task.Run(() => Bundle.ExtractStarter(bytes, target, client.BaseUrl, id, ct), ct);
                    RememberWorkspace(target); diagnostic.Stage = "files_ready"; diagnostic.Outcome = "succeeded";
                    await ReportDownloadAsync(id, diagnostic);
                    diagnostic.Stage = "opening";
                    await OpenDownloadedFolderAsync(target, ct, diagnostic);
                }
                catch (Exception ex) { diagnostic.Fail(ex, ct.IsCancellationRequested); }
                await ReportDownloadAsync(id, diagnostic);
                ShowDownloadDiagnostic(diagnostic, target);
            }
        }
        void ShowDownloadDiagnostic(DownloadDiagnostic diagnostic, string target)
        {
            if (downloadDiagnostic != diagnostic) return;
            downloadStatus.Text = diagnostic.Summary + "\n" + DownloadDiagnostic.Guidance(diagnostic.Code);
            diagnosticText.Text = diagnostic.Details;
            output.Text = diagnostic.Summary + " · " + diagnostic.Delivery +
                (diagnostic.Code == null ? "" : "\n" + diagnostic.Code + " · " + DownloadDiagnostic.Guidance(diagnostic.Code));
            if (diagnostic.Outcome == "succeeded")
                output.AppendText("\n" + (diagnostic.OpenOutcome == "open_failed" || diagnostic.OpenOutcome == "open_cancelled"
                    ? DownloadDiagnostic.OpenRecoveryGuidance(target) : "저장 위치: " + target));
            diagnosticDetails.IsExpanded = diagnostic.Code != null;
        }
        async Task ReportDownloadAsync(string id, DownloadDiagnostic diagnostic)
        {
            diagnostic.Delivery = await client.ReportDownloadAsync(id, diagnostic.Payload(typeof(AssignmentControl).Assembly.GetName().Version.ToString(3)), lifetime.Token);
            if (downloadDiagnostic == diagnostic) diagnosticText.Text = diagnostic.Details;
        }
        async Task OpenDownloadedFolderAsync(string target, CancellationToken ct, DownloadDiagnostic diagnostic = null)
        {
            output.Text = "과제 파일 준비 완료: " + target;
            try
            {
                await WorkspaceOpener.OpenAsync(target, ct);
                diagnostic?.MarkOpened();
                output.AppendText("\n다운로드한 위치의 과제 폴더를 열었습니다. IDE의 저장·신뢰 확인이 표시되면 확인하세요.");
            }
            catch (OperationCanceledException ex)
            { diagnostic?.Fail(ex, true); output.AppendText("\n폴더 열기를 취소했습니다.\n" + DownloadDiagnostic.OpenRecoveryGuidance(target)); }
            catch (Exception ex)
            { diagnostic?.Fail(ex, false); output.AppendText("\n자동 열기가 완료되지 않았습니다.\n" + DownloadDiagnostic.OpenRecoveryGuidance(target)); }
        }
        void RequireClient()
        {
            if (client == null || ServiceClient.NormalizeAddress(address.Text) != client.BaseUrl)
                throw new InvalidOperationException("먼저 서버 주소를 적용하세요. 주소가 바뀌면 다시 로그인해야 합니다.");
        }
        string WorkspaceKey(string service, string id) => service + "\n" + id;
        void RememberWorkspace(string root)
        {
            var binding = WorkspaceBinding.Read(root);
            workspacePaths[WorkspaceKey(binding.Service, binding.AssignmentId)] = binding.Root;
            if (client?.HasSession == true && binding.Service == client.BaseUrl &&
                binding.AssignmentId == (string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"])
                folder.Text = binding.Root;
        }
        void RestoreWorkspace()
        {
            ThreadHelper.ThrowIfNotOnUIThread();
            folder.Clear();
            var id = (string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"];
            if (id == null || client == null) return;
            try
            {
                var opened = WorkspaceBinding.FromOpenDirectory(WorkspaceOpener.CurrentDirectory());
                if (opened != null && opened.Service == client.BaseUrl && opened.AssignmentId == id)
                { RememberWorkspace(opened.Root); return; }
                if (workspacePaths.TryGetValue(WorkspaceKey(client.BaseUrl, id), out var remembered))
                { Bundle.VerifyWorkspace(remembered, client.BaseUrl, id); folder.Text = remembered; }
            }
            catch (Exception ex) when (ex is IOException || ex is InvalidDataException || ex is ArgumentException)
            { output.Text = "이전에 연결한 과제 폴더를 확인할 수 없습니다. ‘기존 과제 이어하기’로 현재 위치를 선택하세요."; }
        }
        async Task AttachWorkspaceAsync(CancellationToken ct)
        {
            using (var dialog = new Forms.FolderBrowserDialog { Description = "받았던 과제 폴더를 선택하세요. 원본 파일을 그대로 열며 다시 다운로드하지 않습니다." })
            {
                if (dialog.ShowDialog() != Forms.DialogResult.OK) return;
                var binding = WorkspaceBinding.FromOpenDirectory(dialog.SelectedPath)
                    ?? throw new InvalidDataException("과제 연결 정보가 없습니다. .autograde 폴더가 있는 처음 받은 과제 폴더를 선택하세요.");
                RememberWorkspace(binding.Root);
                await OpenDownloadedFolderAsync(binding.Root, ct);
                if (client?.HasSession != true || binding.Service != client.BaseUrl ||
                    binding.AssignmentId != (string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"])
                {
                    showClaim = true; UpdateCompactState();
                    output.AppendText("\n이 폴더의 과제 제출에는 새 수령 코드로 재연결이 필요합니다. 서버: " + binding.Service +
                        "\n과제 번호: " + binding.AssignmentId + "\n현재 제출 과제는 아직 바뀌지 않았습니다.");
                }
                else output.AppendText("\n기존 파일을 제출 폴더로 연결했습니다. 저장한 뒤 제출하세요.");
            }
        }
        async Task ReloadAcceptedAsync(CancellationToken ct)
        {
            RequireClient(); var items = await client.AcceptedAssignmentsAsync(ct);
            acceptedAssignments.Items.Clear();
            if (items == null) { acceptedStatus.Text = "이 서버는 수락 이력 기능을 지원하지 않습니다. 서버 업데이트 후 다시 확인하세요. 기존 과제는 새 수령 코드와 받은 폴더로 이어갈 수 있습니다."; return; }
            foreach (var item in items.OfType<JObject>()) acceptedAssignments.Items.Add(new AcceptedItem { Value = item });
            acceptedStatus.Text = "수락 이력은 제출 권한과 별개입니다. 다른 과제는 새 수령 코드로 재연결하세요. 마감 과제의 재제출 가능 여부는 교수자에게 확인하세요.";
        }
        bool CanSubmitSelected()
        {
            var id = (string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"];
            var entry = acceptedAssignments.Items.Cast<AcceptedItem>().FirstOrDefault(item => (string)item.Value["assignment_id"] == id);
            // Old servers without the catalog still enforce permissions on submission.
            return entry == null || (bool?)entry.Value["can_submit"] == true;
        }
        void UpdateHistoryActions()
        {
            history.IsEnabled = !busy;
            var available = historyPage != null && !busy && client?.HasSession == true;
            inspectButton.IsEnabled = restoreButton.IsEnabled = available && history.SelectedItem is HistoryItem;
            historyFirst.IsEnabled = historyPrevious.IsEnabled = available && historyPage.Page > 1;
            historyNext.IsEnabled = historyLast.IsEnabled = available && historyPage.Page < historyPage.Pages;
            historyPager.Visibility = historyPage?.Pages > 1 ? Visibility.Visible : Visibility.Collapsed;
        }
        void ClearHistory()
        {
            historyPage = null;
            history.Items.Clear();
            history.Visibility = Visibility.Collapsed;
            historyStatus.Text = "제출 기록을 조회하고 결과를 보거나 복원할 버전을 선택하세요.";
            UpdateHistoryActions();
        }
        async Task LoadHistoryAsync(int page, SubmissionHistoryPage snapshot, CancellationToken ct)
        {
            RequireClient(); var current = client; string id = Id; long generation = documentSelection.Generation;
            ClearHistory();
            historyStatus.Text = $"제출 기록 {page}페이지를 불러오고 있습니다.";
            SubmissionHistoryPage result;
            try
            {
                result = await current.HistoryAsync(id, ct, page, snapshot);
                ct.ThrowIfCancellationRequested();
            }
            catch (ServiceError ex) when (ex.Status == 409 && ex.Code == "history_changed")
            {
                if (!IsAssignmentCurrent(current, generation, id)) return;
                historyStatus.Text = "기록이 바뀌어 선택을 해제했습니다. 제출 기록 조회를 눌러 첫 페이지부터 다시 확인하세요.";
                output.Clear();
                if (pages.SelectedIndex == 2) historyStatus.Focus();
                return;
            }
            catch
            {
                if (IsAssignmentCurrent(current, generation, id)) ClearHistory();
                throw;
            }
            if (!IsAssignmentCurrent(current, generation, id)) return;
            historyPage = result;
            foreach (var version in result.Submissions) history.Items.Add(new HistoryItem { Value = version });
            historyStatus.Text = history.Items.Count == 0 ? "접수된 제출 기록이 없습니다." :
                (result.Total.HasValue ? $"총 {result.Total}건 · {result.Page} / {result.Pages}페이지" :
                 result.HasMore ? "이 서버는 최근 100건까지 제공합니다." : $"총 {history.Items.Count}건") +
                "\n최신순 · 한국 시간 · 항목을 선택하세요.";
            output.Clear();
            if (pages.SelectedIndex == 2) historyStatus.Focus();
            if (history.Items.Count > 0)
            {
                history.Visibility = Visibility.Visible;
                history.ScrollIntoView(history.Items[0]);
                historyStatus.BringIntoView();
            }
        }
        void ClearDownloadState()
        {
            downloadDiagnostic = null; diagnosticText.Clear(); downloadStatus.Text = "";
            diagnosticDetails.IsExpanded = false; diagnosticDetails.Visibility = Visibility.Collapsed;
        }
        void ClearScreen(bool clearResults = true)
        {
            examMode.SetScope(null, null, null);
            workspacePaths.Clear(); // Never reuse another login's remembered local targets.
            documentSelection.Reset();
            PauseGradingWatch(); receiptWatch = null;
            showingInspected = false;
            liveResult.Clear(); inspectedResult.Clear();
            receiptStatus.Text = "이번 로그인에서 접수한 제출이 없습니다."; gradingOutput.Clear();
            assignments.Items.Clear(); acceptedAssignments.Items.Clear(); acceptedStatus.Text = "";
            ClearHistory(); folder.Clear(); claim.Clear(); if (clearResults) output.Clear();
            ClearDownloadState();
            UpdateCompactState();
        }
        void ShowExpiredSession(ReceiptWatch watch)
        {
            ClearScreen(false);
            status.Text = "로그인이 만료되었습니다. 새 수령 코드로 로그인하세요.";
            output.Text = "로그인 정보가 만료되거나 갱신되지 않아 자동 조회를 중단했습니다.\n" +
                "이미 접수된 제출과 저장한 파일은 유지됩니다.\n과제: " + watch.Title + "\n접수번호: " + watch.SubmissionId +
                "\n학생 웹에서 새 수령 코드를 발급받아 로그인한 뒤 최신 결과를 확인하세요.";
        }
        void PauseGradingWatch()
        {
            var old = gradingPoll; gradingPoll = null;
            old?.Cancel(); // Its running task owns disposal.
        }
        void StartGradingWatch()
        {
            var watch = receiptWatch; var current = client;
            if (disposed || busy || watch == null || watch.Stopped || gradingPoll != null || current?.HasSession != true) return;
            var cancellation = CancellationTokenSource.CreateLinkedTokenSource(lifetime.Token);
            gradingPoll = cancellation;
            bool IsCurrent() => !disposed && !cancellation.IsCancellationRequested &&
                ReferenceEquals(gradingPoll, cancellation) && ReferenceEquals(receiptWatch, watch) && ReferenceEquals(client, current);
            jobs.RunAsync(async () =>
            {
                try
                {
                    var ended = await GradingPoller.WatchAsync(async ct =>
                        {
                            // Don't start a new read while a foreground operation needs the client.
                            // Don't abort an in-flight token rotation just because a button was clicked.
                            while (busy) await Task.Delay(200, ct);
                            return await current.ResultAsync(watch.SubmissionId, ct);
                        },
                        result => { if (IsCurrent()) ShowResult(result, gradingOutput); },
                        message => { if (IsCurrent()) gradingOutput.Text = message; }, watch.Deadline, cancellation.Token,
                        hasSession: () => current.HasSession);
                    if (!IsCurrent()) return;
                    if (ended == GradingWatchEnd.SessionExpired || !current.HasSession) { ShowExpiredSession(watch); return; }
                    watch.Stopped = true;
                    if (ended == GradingWatchEnd.Expired)
                        gradingOutput.AppendText("\n자동 확인 종료 · 접수는 유지됩니다. 해당 과제를 선택하고 최신 결과를 확인하세요.");
                }
                catch (OperationCanceledException) when (cancellation.IsCancellationRequested) { }
                catch (Exception)
                {
                    if (IsCurrent())
                    {
                        if (!current.HasSession) ShowExpiredSession(watch);
                        else { watch.Stopped = true; gradingOutput.Text = "접수는 유지됩니다. 자동 조회를 중단했습니다. 해당 과제의 최신 결과를 직접 확인하세요."; }
                    }
                }
                finally
                {
                    if (ReferenceEquals(gradingPoll, cancellation)) gradingPoll = null;
                    cancellation.Dispose();
                }
            }).FileAndForget("Autograde/GradingWatch");
        }
        async Task ReloadAsync(string id, CancellationToken ct)
        {
            id = id ?? (string)(assignments.SelectedItem as AssignmentItem)?.Value["assignment_id"];
            RequireClient(); var items = await client.AssignmentsAsync(ct);
            ApplyAssignments(items, id);
        }
        void ApplyAssignments(JArray items, string id)
        {
            var selected = AssignmentSelection.Select(items, id);
            updatingAssignmentList = true;
            try
            {
                assignments.Items.Clear();
                foreach (var item in items.OfType<JObject>().Where(a => (string)a["delivery_mode"] == "bundle"))
                {
                    var row = new AssignmentItem { Value = item }; assignments.Items.Add(row);
                }
                assignments.SelectedItem = assignments.Items.Cast<AssignmentItem>().FirstOrDefault(row => ReferenceEquals(row.Value, selected));
            }
            finally { updatingAssignmentList = false; UpdateCompactState(); }
        }
        void ShowResult(JObject result, TextBox destination = null, string context = null)
        {
            if (destination == gradingOutput)
            {
                if (!showingInspected) liveResult.Show(result, "마지막 접수 · " + receiptWatch?.Title);
                gradingOutput.Text = "채점 상태 확인 · " + DateTime.Now.ToString("HH:mm:ss");
            }
            else
            {
                showingInspected = true;
                inspectedResult.Show(result, context ?? "직접 조회한 결과");
                liveResult.Clear(); pages.SelectedIndex = 1;
                inspectedResult.BringIntoView();
                output.Text = "상단에 결과 요약·수정 필요 항목·다음 할 일을 표시했습니다.";
            }
        }
        async Task ProbeAsync(CancellationToken ct)
        {
            var current = client;
            try { await current.HealthAsync(ct); if (!disposed && current == client) status.Text = "서버 응답 정상 · " + DateTime.Now.ToString("HH:mm:ss") + (current.HasSession ? " · 로그인됨" : " · 로그인 필요"); }
            catch (Exception) { if (!disposed && current == client) status.Text = "서버 연결 실패 · " + DateTime.Now.ToString("HH:mm:ss") + " (인증 상태와는 별개)"; }
        }
        void HealthTick(object sender, EventArgs args) => jobs.RunAsync(async () =>
        {
            if (busy || probing || disposed || client == null) return;
            probing = true;
            try { await ProbeAsync(lifetime.Token); await RefreshDocumentMetadataAsync(lifetime.Token); }
            finally { probing = false; }
        }).FileAndForget("Autograde/Health");
        public void Dispose()
        {
            if (disposed) return;
            disposed = true; examMode.Dispose(); documentSelection.Reset(); health.Stop(); PauseGradingWatch(); lifetime.Cancel();
            ThreadHelper.JoinableTaskFactory.Run(async () => await pendingTasks.JoinTillEmptyAsync());
            client?.Dispose(); lifetime.Dispose();
        }
    }
}
