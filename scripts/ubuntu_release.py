"""Reviewed offline Ubuntu releases. Only these locally pinned records may authorize builds."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from scripts.qa_files import _read, _require
from scripts.portal_update import seat_release


ROOT = Path(__file__).resolve().parents[1]
DEFAULT = "43753621c90a"
COURSE = "ac34029ae9c2"
BOARD = "f199b2ad85c3"
SEAT = seat_release.COMMITS[2][:12]
FIRST_CLASS = "7b9bba1fb0d4"
_SEAT_MANIFESTS = MappingProxyType({
    "standard": "bd38d06145d2b9b1000b41ee507e9bfbe7c347226ccb9bc44dceb13e77effcd6",
    "google": "e8c8de028724bb27ad8f05d23d6fd929afc56628768dfadae0e22dee646971a6",
})
ERROR = "검토한 Ubuntu 설치판과 서버 시험 기록을 확인하세요."


@dataclass(frozen=True)
class Release:
    revision: str
    candidate: str
    archives: Mapping[str, str]
    manifests: Mapping[str, str]
    servers: Mapping[str, str]
    installer: str
    operations: str
    verification: str
    evidence: Mapping[str, str]

    def __post_init__(self):
        for key in ("archives", "manifests", "servers", "evidence"):
            object.__setattr__(self, key, MappingProxyType(dict(getattr(self, key))))

    @property
    def release(self):
        return self.revision[:12]

    @property
    def kit(self):
        return "Autograde-Ubuntu-Operations-" + self.release

    @property
    def catalog(self):
        return "Autograde-Ubuntu-Delivery-" + self.release

    def check_evidence(self):
        """Keep historical acceptance criteria bound to the release that was actually tested."""
        records = {}
        for name, pin in self.evidence.items():
            raw = _read(ROOT / "docs/testing/assets" / name, 65536)
            _require(sha256(raw).hexdigest() == pin, ERROR)
            records[name] = json.loads(raw)
        first, *lessons = records.values()
        _require(first["candidate_sha256"] == self.candidate and first["passed"] is True
                 and first["production_approved"] is False, ERROR)
        if self.release == FIRST_CLASS:
            self._check_first_class(first, lessons)
            return
        if self.release == SEAT:
            self._check_seats(first, lessons)
            return
        if self.release == DEFAULT:
            editions = first["editions"]
            _require(all(row["publication_states_verified"] for row in editions.values()), ERROR)
        else:
            _require(first["source_commit"] == self.revision and first["installers"] == self.archives
                     and first["scratch_removed"] is True and len(lessons) == 2, ERROR)
            editions = {item["edition"]: item for item in lessons}
            for row in lessons:
                _require(row["passed"] is True and row["production_approved"] is False
                         and row["synthetic"] is True and row["local_https"] is True
                         and row["next_build"] is True, ERROR)
                if self.release == BOARD:
                    _require(row["independent_ledger"] is True and row["loopback_browser"] is True
                             and row["students"] == row["logged_out"] == 40
                             and row["official_receipts"] == row["distinct_versions"] == 80
                             and row["google_signin"] is False, ERROR)
                    for phase, counts in (("first", {"100": 20, "60": 20}),
                                          ("second", {"100": 20, "0": 20})):
                        wave = row[phase]
                        _require(wave["students"] == wave["submissions"] == 40 and wave["replayed"] == 8
                                 and wave["score_counts"] == counts, ERROR)
                    last = row["samples"][-1]
                    _require(last["phase"] == "second" and last["errors"] == last["waiting"] == 0
                             and last["accepted"] == last["submitted"] == last["resubmitted"]
                             == last["published"] == 40, ERROR)
                else:
                    _require(self.release == COURSE and row["scores"] == [60, 100]
                             and row["previous_best"] == 60, ERROR)
        _require(editions.keys() == self.archives.keys() == self.servers.keys() == self.manifests.keys()
                 == {"standard", "google"}, ERROR)
        for ed, row in editions.items():
            _require(row["source_commit"] == self.revision and row["archive_sha256"] == self.archives[ed]
                     and row["server_sha256"] == self.servers[ed], ERROR)

    def _check_seats(self, candidate, lessons):
        # The two installed browser trials identify the outer archive, not its nested server.
        # Bind both layers to the input list already verified for the same-host updater.
        _require(candidate["source_commit"] == self.revision == seat_release.COMMITS[2]
                 and candidate["installers"] == self.archives and candidate["scratch_removed"] is True
                 and self.servers == seat_release.ARCHIVES and self.manifests == _SEAT_MANIFESTS
                 and len(lessons) == 2
                 and {row["operator_zip"] for row in lessons} == self.manifests.keys()
                 == self.archives.keys() == self.servers.keys(), ERROR)
        for row in lessons:
            edition = row["operator_zip"]
            _require(row["passed"] is True and row["production_approved"] is False
                     and row["synthetic"] is True and row["local_https"] is True
                     and row["modified"] is False and row["source_commit"] == self.revision
                     and row["candidate_sha256"] == self.candidate
                     and row["archive_sha256"] == self.archives[edition] == seat_release.INSTALLERS[edition, 2]
                     and row["release_id"] == "classroom-" + self.manifests[edition][:16]
                     and row["receipt_restored"] is True and row["private_column_hidden"] is True
                     and row["google_available"] is (edition == "google") and row["next_logout_cleared"] == 5
                     and row["submissions"] == row["distinct_marks"] == row["distinct_pdfs"] == 2
                     and row["current"] == 60 and row["prior_best"] == 100
                     and row["next_student_submissions"] == row["web_errors"] == 0
                     and "python-logout-clears-next" in row["additional_checks"], ERROR)

    def _check_first_class(self, candidate, records):
        # The HTTPS trials were executed from both sealed portal ZIPs. The outer
        # and nested server digests are checked again by reviewed() before use.
        _require(self == PROFILES[FIRST_CLASS] and len(records) == 3
                 and candidate["source_commit"] == self.revision and candidate["installers"] == self.archives
                 and candidate["scratch_removed"] is True, ERROR)
        *lessons, page = records
        _require(page["source_commit"] == self.revision and page["passed"] is True
                 and page["production_approved"] is False and page["external_requests"] == 0
                 and page["views"] == page["downloads"] == 16 and page["keyboard"] is True
                 and page["purposes"] == ["fresh", "replacement"]
                 and {row["operator_zip"] for row in lessons} == self.manifests.keys()
                 == self.archives.keys() == self.servers.keys() == {"standard", "google"}, ERROR)
        for row in lessons:
            edition = row["operator_zip"]
            _require(row["source_commit"] == self.revision and row["candidate_sha256"] == self.candidate
                     and row["production_approved"] is row["modified"] is False
                     and row["archive_sha256"] == row["installer_sha256"] == self.archives[edition]
                     == page["sha256"][f"Autograde-Portal-{edition}.zip"]
                     and row["google_available"] is (edition == "google")
                     and row["release_id"] == "classroom-" + self.manifests[edition][:16]
                     and row["first_admin"] == ["create", "create", "resume", "ready", "service-active", "ready"]
                     and all(row[key] is True for key in ("passed", "synthetic", "local_https", "mfa_verified",
                         "premature_start_blocked", "no_spurious_lock", "duplicate_prevented", "private_column_hidden",
                         "drafts_hidden", "second_student_no_submission"))
                     and row["trial_downloads"] == 4 and row["trial_kit_sha256"] == lessons[0]["trial_kit_sha256"]
                     and row["roster_activated"] == row["distinct_pdfs"] == row["distinct_marks"] == 2
                     and row["assignment"] == "python-addition" and row["submissions"] == 2
                     and row["current"] == 60 and row["prior_best"] == 100, ERROR)


PROFILES = MappingProxyType({
    FIRST_CLASS: Release(
        revision="7b9bba1fb0d4bc338b3d550fa9dc98d0f45dd409",
        candidate="4747ec622bb756fcd5391c8da16613780ce51394ad47582c83a13c3fb13a619b",
        archives={
            "standard": "965d7ed935bb3b5a9f96301b6cf826d966ff7a23088bdc4f767cc4c22f95ee0b",
            "google": "fa9a29a4d92930e669e4575512c71324fa478eded845fc9a4ab471ae5c5b10a2"},
        manifests={
            "standard": "cf18385c5ce44bcab5fa95ddc47e4b73a5fdbf1963cede54ac028ccddea15e62",
            "google": "919b502269c482856cd73a24638eede33119a841791ac5e9a0113a6c33e94533"},
        servers={
            "standard": "6b18d09d9ea4e71e5ca5ed73e614f062738a760893ecb0439ca1600b05def5a8",
            "google": "68f0e74f9d5def0b320b88c9770260d6ee423a7450f91d0b5bf999dc606ec724"},
        installer="77f5b61f3f67b7ef6ef233e098c5888f796dfa705a40f6fea8c1101810eca148",
        operations="15175806e9bf3186a46bdea1feaccba7e52dd32d4305fb61708dce3c3ed6707a",
        verification="3d799fa230265120f2ca44d57a8c1cc0b70a1470ea8befc3cf6df910bc23dd23",
        evidence={
            "seat153/candidate.json": "c2ea1754536eb14e5b5b73c719400c49b51cc981eb8efa60481aa173cedbda77",
            "seat153/standard.json": "32617ed27f4a22b604629f42733c99af5d90486cc552becc45550c479fdde8fe",
            "seat153/google.json": "c1d3fb14c316bc12b10263c696f326835f9c91529f0583b4ae2f8ede757833fc",
            "seat153/landing.json": "66896ae65d6d22a356ea55cb1430074fd9138d2a1ed39b5d8b707b693b35c0db"}),
    SEAT: Release(
        revision=seat_release.COMMITS[2],
        candidate="d39013b8ce3e8c3516ec9763e58627b0dd543c3d89723f9350e3c6f4cd1abbb4",
        archives={edition: seat_release.INSTALLERS[edition, 2] for edition in ("standard", "google")},
        manifests=_SEAT_MANIFESTS,
        servers=seat_release.ARCHIVES,
        installer="fc34d7636f41fc3275deaf6a9a9fefb49595a7bbaddc08b32c8312e041ca4714",
        operations="06f7b32cce789a95bbd1651b842c15c6b9de1149031097407afcff8b6c10468f",
        verification="2d5484b6e70f79694d8451b6087abd1e2ed80560d2e4ff5b6b15f38afe8e5bab",
        evidence={
            "seat148/candidate.json": "e41743713e0b2d268d7a1bc810fa4a571181044b6585597b5f2a03043fe80341",
            "seat148/standard.json": "e3725a5c1b78c8ad181abec5c134c4e4cd0aedbb3ff56e4235044143824aa3cc",
            "seat148/google.json": "43826f66d04cdf98386f1c3dd789b96884b3634ffed0a6a083435c7727e3da2f"}),
    DEFAULT: Release(
        revision="43753621c90ab935b443ec8664f1a3a6ebcd842f",
        candidate="794f567b283574f739cd89879e6c82321bed5cb0c79db9d85a3941c9f8be2c0b",
        archives=dict(standard="c3f948b732b371b56c7163d94d46ae547ceae41412dcbf66174e2ceb43cd79f9",
                      google="f9045a2b79000304c350b4aea73c0e61756bdbf729cbf5aeda18a12d9b3f07ea"),
        manifests=dict(standard="62eed62eb5a566133e7cdf030d1f41152064aff4bf266cc837f9ffc0413b6ea0",
                       google="69b97103828f10268114e5fa7c6ecb7829bfd447a29e99790ee52ca30f5f3fab"),
        servers=dict(standard="ac2f08802daa4de6b1ded3fe2a833aacd1a913a2bebd09c3d78c3def6360fe24",
                     google="84a98917c5b58eb7935eb83b935218a735558d1b0443f49b56d5f6a322181361"),
        installer="f8f8c05984ca7db2217187c624daa586c3992f1915ab8291beb1163c1fc968bd",
        operations="4724bdbecc02f2ac572291646a29ec65bba1979e73d0ad596f3de966769d1b4d",
        verification="f1a97e686af1e7f79079398ccfa04f3484ee5d9bf15606caf8e1038510e38422",
        evidence={"seat126/package/summary.json": "a6078b22a03b2f4f6eeb4391014e9470c5c778d7e1e7aeb4234cecd50bc3cb03"}),
    COURSE: Release(
        revision="ac34029ae9c2ef9cd8c85df8144e26a9a24e0ecf",
        candidate="9372253394e3043278fa73696fab269bb231196f9c923af7a4bd6fd56a97c2ce",
        archives=dict(standard="dbc3c664d693c87f0a4fe5b2e1d6f8e3f18b3b006823ec99a05117298e6945d6",
                      google="73e482307fe1d50e9b67c619a33cb732a30718d8811d553739689d94a855fc34"),
        manifests=dict(standard="4fa03db69c2584fc4dec45f1125c9b285727243ee6bd406de626a50486b2ba25",
                       google="1ed77ef87cd56a252a358a561b7ff3415bb21b689cd36a8b86cefe66a0217664"),
        servers=dict(standard="d9011905898d57ff093d5645fc61d382763c824dd16ccbac3d39785fd82cb1c2",
                     google="247af747e47f4223a8746f70d70e8f1bd4b4c01b492b5f94539975b994720cc3"),
        installer="1fd38416a4f2563fdddf8ebfb50bf9d73e746d9fb1b0c4ae09156faada7a4d7a",
        operations="91437fbb66ce2ab5118ee4779f23c13b3fcf1850e6a4be7dc786c0078d976972",
        verification="b575aee9d102a0c692fea6d5aba43e352e200a4a0788a34996512df9c83437b7",
        evidence={
            "seat129/build.json": "9f523b42c6eb997a1d0f01e2c7bf3f671739fcf21c01af02719bb172ee3b798d",
            "seat129/standard/verified.json": "051991ad74cd279e9dfe1595ff0d92024d551011aea43e0360389602cf91bbc2",
            "seat129/google/verified.json": "625f462c636de6146574c634e43a01f8829d5674b4d9816552a3ac3aaaf2cf85"}),
    BOARD: Release(
        revision="f199b2ad85c338aaf65f8ed2c83f99de96b45ca4",
        candidate="2fa8baf15c4b7f276b73ae392c1ed7bcdbcaa08c8408693d75802b23da1e85e9",
        archives=dict(standard="7551e60a73a53a5b70c99dd9ccce078c7850c0a6c5a3f09f10142f0fb19f14d6",
                      google="bcd7cbd01de593489d4cc554acd591a633d96006f40b4c7417b075df1431ea10"),
        manifests=dict(standard="2e02b10c8604d36c045bbaf01398b55c3704b27798a5704328090f185ebd81c8",
                       google="36beaee7124a946439b742dff4f489b93cacf86dc890278eddba6126e8bb5b69"),
        servers=dict(standard="c593fc0049ed2292f9ee36d01cb7ac6b4e146fd37d58bb64646bd3e175341384",
                     google="d8882f61a4dcd6baf933d284c79f3472043ee291638e743f84a41275a2f6f0e4"),
        installer="bea6192cd10d4f09f055ed7b6e87d897b2b43d166cf6f9fc90f31de9b1786ce4",
        operations="7b39834ac8583c6e2b5a781436c180c5d56e93a07f847220c5e179e340572d5b",
        verification="a882ddf5252d37dbf542dc6efe6646694c74626fe66341d7d4cc3f66dafe7180",
        evidence={
            "seat138/build.json": "fa9ab0df9d8df55b764a1f6a91616589126b9144e32a7cfe03debb5eb798aa75",
            "seat137/standard/verified.json": "c26efb1814ac2a899cca74dc23f281b76930b3df7f49ee28c7ac21a37125ef55",
            "seat137/google/verified.json": "3d2c80fb6b8d0574522adfee480e32aac36f4224658662daf186107e7fe49aaa"}),
})


def resolve(release: str) -> Release:
    _require(type(release) is str and release in PROFILES and PROFILES[release].release == release,
             "지원하는 설치판을 선택하세요.")
    return PROFILES[release]
