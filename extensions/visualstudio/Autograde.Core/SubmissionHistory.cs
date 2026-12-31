using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text.RegularExpressions;
using Newtonsoft.Json.Linq;

namespace Autograde.Core
{
    // Bind every displayed revision to one login and its exact receipt. A
    // version number only describes its position in this snapshot.
    public sealed class SubmissionVersion
    {
        internal object Session { get; }
        public string Id { get; }
        public string AssignmentId { get; }
        public string Digest { get; }
        public long Size { get; }
        public long? Number { get; }
        public DateTimeOffset Received { get; }
        public string Status { get; }

        internal SubmissionVersion(object session, string assignment, JObject row, long? number)
        {
            Session = session;
            Id = ServiceClient.Required(row, "submission_id");
            AssignmentId = ServiceClient.Required(row, "assignment_id");
            Digest = ServiceClient.Required(row, "source_sha256");
            Size = SubmissionHistoryPage.Integer(row["source_size_bytes"], 1, Bundle.MaxArchive);
            if (!Regex.IsMatch(Id, @"\Absub_[A-Za-z0-9_-]{1,251}\z") || AssignmentId != assignment ||
                !Regex.IsMatch(Digest, @"\Asha256:[a-f0-9]{64}\z") ||
                !DateTimeOffset.TryParse(ServiceClient.Required(row, "received_at"), CultureInfo.InvariantCulture,
                    DateTimeStyles.AssumeUniversal, out var received))
                throw new InvalidDataException("제출 기록의 과제 또는 파일 정보가 일치하지 않습니다.");
            Number = number;
            Received = received;
            Status = GradingPoller.IsInterrupted(row) ? "채점 중단 · 접수 유지" :
                GradingPoller.Label(ServiceClient.Required(row, "state"));
        }
    }

    public sealed class SubmissionHistoryPage
    {
        const int Limit = 100;
        const int MaxPage = 999999999;
        internal object Session { get; }
        internal string Version { get; }
        public string AssignmentId { get; }
        public int Page { get; }
        public int Pages { get; }
        public long? Total { get; }
        public bool HasMore { get; }
        public IReadOnlyList<SubmissionVersion> Submissions { get; }

        internal static long Integer(JToken token, long min, long max)
        {
            if (token?.Type != JTokenType.Integer ||
                !long.TryParse(token.ToString(Newtonsoft.Json.Formatting.None), NumberStyles.None,
                    CultureInfo.InvariantCulture, out var number) || number < min || number > max)
                throw new InvalidDataException("서버의 제출 기록 수 또는 범위가 올바르지 않습니다.");
            return number;
        }

        internal static string Path(string assignment, int page, SubmissionHistoryPage snapshot)
        {
            if (assignment == null || !Regex.IsMatch(assignment, @"\A[A-Za-z0-9][A-Za-z0-9._~-]{0,255}\z"))
                throw new ArgumentException("과제를 다시 선택하세요.");
            var path = "/v1/assignments/" + Uri.EscapeDataString(assignment) + "/history";
            if (snapshot == null && page == 1) return path; // Also supported on older servers.
            if (snapshot?.Version == null || snapshot.AssignmentId != assignment || page < 1 || page > snapshot.Pages)
                throw new ArgumentException("이 과제의 제출 기록을 다시 조회하고 페이지를 확인하세요.");
            return path + "?page=" + page.ToString(CultureInfo.InvariantCulture) + "&version=" + snapshot.Version;
        }

        internal SubmissionHistoryPage(object session, string assignment, JObject response, int page, SubmissionHistoryPage snapshot)
        {
            Session = session;
            AssignmentId = assignment;
            Page = page;
            var rows = response["submissions"] as JArray;
            if (rows == null || rows.Count > Limit || response["has_more"]?.Type != JTokenType.Boolean)
                throw new InvalidDataException("제출 기록 응답 형식이 올바르지 않습니다.");
            HasMore = (bool)response["has_more"];
            bool legacy = response["page"] == null && response["total"] == null && response["version"] == null;
            if (legacy)
            {
                if (snapshot != null || page != 1) throw new ServiceError(409, "history_changed");
                Pages = 1; // With no proven total, display the receipt without a version number.
            }
            else
            {
                Version = ServiceClient.Required(response, "version");
                Total = Integer(response["total"], 0, (long)MaxPage * Limit);
                Pages = Math.Max(1, (int)((Total.Value + Limit - 1) / Limit));
                Integer(response["limit"], Limit, Limit);
                if (Integer(response["page"], 1, MaxPage) != page || page > Pages ||
                    !Regex.IsMatch(Version, @"\A[a-f0-9]{64}\z") ||
                    HasMore != (page < Pages) || rows.Count != Math.Min(Limit, Total.Value - (long)(page - 1) * Limit))
                    throw new InvalidDataException("요청한 페이지와 제출 기록이 일치하지 않습니다.");
                if (snapshot != null && (snapshot.Total != Total || snapshot.Version != Version))
                    throw new ServiceError(409, "history_changed");
            }

            var ids = new HashSet<string>(StringComparer.Ordinal);
            if (snapshot != null && page != snapshot.Page)
                foreach (var prior in snapshot.Submissions) ids.Add(prior.Id);
            var versions = new List<SubmissionVersion>(rows.Count);
            foreach (var item in rows)
            {
                var number = Total - (long)(page - 1) * Limit - versions.Count;
                var revision = new SubmissionVersion(session, assignment, item as JObject, number);
                if (!ids.Add(revision.Id) || (versions.Count != 0 && versions[versions.Count - 1].Received < revision.Received))
                    throw new InvalidDataException("중복된 제출 또는 잘못된 접수 순서입니다.");
                versions.Add(revision);
            }
            Submissions = versions.AsReadOnly();
        }
    }
}
