using System;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Autograde.Core;
using Newtonsoft.Json.Linq;

internal static class SubmissionHistoryChecks
{
    const string Assignment = "asn_one", Claim = "AK1-AAAA-BBBB-CCCC";
    static readonly string Stamp = new string('a', 64);
    static readonly byte[] Source = Encoding.UTF8.GetBytes("immutable source");
    static JObject Page(int page = 1, int total = 201)
    {
        var rows = new JArray();
        for (int i = total - (page - 1) * 100; i > Math.Max(total - page * 100, 0); i--)
            rows.Add(new JObject {
                ["submission_id"] = "bsub_" + i, ["assignment_id"] = Assignment, ["state"] = "published",
                ["received_at"] = "2026-09-15T13:00:00.000000Z", ["source_sha256"] = Bundle.Digest(Source),
                ["source_size_bytes"] = Source.Length
            });
        return new JObject { ["page"] = page, ["total"] = total, ["version"] = Stamp,
            ["limit"] = 100, ["has_more"] = page * 100 < total, ["submissions"] = rows };
    }

    public static async Task<int> Run()
    {
        int checks = 0;
        void Check(bool ok, string name) { if (!ok) throw new Exception(name); checks++; }
        async Task Reject<T>(Func<Task> action, string name) where T : Exception
        {
            try { await action(); }
            catch (T) { checks++; return; }
            throw new Exception(name);
        }
        var server = new Server();
        using var client = new ServiceClient("https://grade.example.edu", server);
        var ct = CancellationToken.None;
        await client.LoginAsync(Claim, ct);
        var first = await client.HistoryAsync(Assignment, ct);
        Check(server.Last == "/v1/assignments/asn_one/history" && server.Reads == 1, "one compatible initial read");
        Check(first.Pages == 3 && first.Total == 201 && first.Page == 1 && first.HasMore, "full term count");
        Check(first.Submissions.Count == 100 && first.Submissions.First().Number == 201 &&
            first.Submissions.Last().Number == 102, "display version follows receipt order even when times tie");
        server.Response = Page(3);
        var last = await client.HistoryAsync(Assignment, ct, 3, first);
        Check(server.Reads == 2 && server.Last.EndsWith("/history?page=3&version=" + Stamp), "direct last page");
        var oldest = last.Submissions.Single();
        Check(last.Page == 3 && !last.HasMore && oldest.Id == "bsub_1" && oldest.Number == 1, "oldest receipt");
        Check((await client.SourceAsync(oldest, ct)).SequenceEqual(Source) && server.Last == "/v1/submissions/bsub_1/source",
            "download by receipt, never row number");
        Check((string)(await client.HistoricalResultAsync(oldest, ct))["submission_id"] == oldest.Id, "historical grade");
        server.Bytes = new byte[Source.Length];
        await Reject<InvalidDataException>(() => client.SourceAsync(oldest, ct), "mismatched source");
        server.Bytes = Array.Empty<byte>();
        await Reject<InvalidDataException>(() => client.SourceAsync(oldest, ct), "short source");
        server.Bytes = Source;
        server.Response = Page(2);
        var second = await client.HistoryAsync(Assignment, ct, 2, last);
        Check(second.Submissions[0].Number == 101 && second.Submissions[99].Number == 2, "previous page");
        server.Response = Page();
        await client.HistoryAsync(Assignment, ct, 1, second);
        Check(server.Last.EndsWith("/history?page=1&version=" + Stamp), "return to pinned first page");
        int reads = server.Reads;
        foreach (int page in new[] { -1, 0, 4, int.MaxValue })
            await Reject<ArgumentException>(() => client.HistoryAsync(Assignment, ct, page, first), "invalid page");
        await Reject<ArgumentException>(() => client.HistoryAsync("asn_other", ct, 2, first), "another assignment");
        await Reject<ArgumentException>(() => client.HistoryAsync(Assignment, ct, 2), "missing snapshot");
        Check(reads == server.Reads, "no requests for invalid destinations");
        foreach (Action<JObject> patch in new Action<JObject>[] {
            o => o.Remove("page"), o => o["page"] = 2, o => o["version"] = Stamp.ToUpperInvariant(),
            o => o["version"] = Stamp + "\n", o => o["total"] = 100000000000L, o => o["total"] = -1,
            o => o["total"] = "201", o => o["has_more"] = false, o => o["limit"] = 99,
            o => o["submissions"][0]["assignment_id"] = "asn_other",
            o => o["submissions"][0]["submission_id"] = "bsub_200",
            o => o["submissions"][1]["received_at"] = "2026-12-01T00:00:00Z",
            o => o["submissions"][0]["source_size_bytes"] = 0,
            o => o["submissions"][0]["source_sha256"] = "invalid",
            o => o["submissions"][0].Remove()
        })
        {
            server.Response = Page();
            patch(server.Response);
            await Reject<InvalidDataException>(() => client.HistoryAsync(Assignment, ct), "malformed history");
        }
        server.Response = Page(2);
        server.Response["submissions"][0]["submission_id"] = "bsub_201";
        await Reject<InvalidDataException>(() => client.HistoryAsync(Assignment, ct, 2, first), "overlapping results");
        server.Response = Page(2);
        server.Response["version"] = new string('b',64);
        await Reject<ServiceError>(() => client.HistoryAsync(Assignment, ct, 2, first), "unexpected replacement");
        server.Response = Page(2, 202);
        await Reject<ServiceError>(() => client.HistoryAsync(Assignment, ct, 2, first), "count changed");
        server.Status = 409;
        server.Response = new JObject { ["error"] = new JObject { ["code"] = "history_changed" } };
        try { await client.HistoryAsync(Assignment, ct, 2, first); throw new Exception("accepted changed snapshot"); }
        catch (ServiceError error) { Check(error.Status == 409 && error.Code == "history_changed" &&
            error.Message.Contains("첫 페이지"), "changed list recovery"); }
        server.Status = 200;
        server.Response = Page(1, 0);
        var empty = await client.HistoryAsync(Assignment, ct);
        Check(empty.Total == 0 && empty.Submissions.Count == 0 && empty.Pages == 1, "empty list");
        server.Response = Page();
        foreach (string key in new[] { "version", "page", "total" }) server.Response.Remove(key);
        var legacy = await client.HistoryAsync(Assignment, ct);
        Check(legacy.HasMore && legacy.Pages == 1 && legacy.Submissions.Count == 100 &&
            legacy.Submissions.All(row => row.Number == null), "old server stays bounded and unnumbered");
        await Reject<ArgumentException>(() => client.HistoryAsync(Assignment, ct, 2, legacy), "legacy paging unavailable");
        await Reject<ServiceError>(() => client.HistoryAsync(Assignment, ct, 2, first), "silent downgrade blocked");
        await client.LoginAsync(Claim, ct);
        reads = server.Reads;
        await Reject<ServiceError>(() => client.HistoryAsync(Assignment, ct, 2, first), "old list after seat change");
        await Reject<ServiceError>(() => client.SourceAsync(oldest, ct), "old source after seat change");
        await Reject<ServiceError>(() => client.HistoricalResultAsync(oldest, ct), "old grade after seat change");
        Check(server.Reads == reads, "previous student revisions stay off the network");
        return checks;
    }

    sealed class Server : HttpMessageHandler
    {
        public JObject Response = Page();
        public int Status = 200, Reads;
        public byte[] Bytes = Source;
        public string Last;
        static Task<HttpResponseMessage> Json(JObject body, int status = 200) =>
            Task.FromResult(new HttpResponseMessage((HttpStatusCode)status)
                { Content = new StringContent(body.ToString(), Encoding.UTF8, "application/json") });

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage req, CancellationToken token)
        {
            Last = req.RequestUri.PathAndQuery;
            if (Last == "/v1/device-authorizations") return Json(new JObject { ["device_code"] = "device" });
            if (Last == "/v1/assignment-claims/redeem") return Json(new JObject { ["assignment_id"] = Assignment, ["delivery_mode"] = "bundle" });
            if (Last == "/v1/device-authorizations/token") return Json(new JObject
                { ["access_token"] = "access", ["refresh_token"] = "refresh", ["expires_in"] = 3600 });
            if (req.Method != HttpMethod.Get || req.Headers.Authorization?.Parameter != "access")
                throw new Exception("authenticated reads only");
            Reads++;
            if (Last == "/v1/submissions/bsub_1/source")
            {
                var content = new ByteArrayContent(Bytes);
                content.Headers.ContentType = new System.Net.Http.Headers.MediaTypeHeaderValue("application/gzip");
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = content });
            }
            if (Last == "/v1/submissions/bsub_1/result")
                return Json(new JObject { ["result"] = new JObject { ["submission_id"] = "bsub_1", ["score"] = 100 } });
            if (!Last.StartsWith("/v1/assignments/asn_one/history")) throw new Exception("unexpected history path");
            return Json(Response, Status);
        }
    }
}
