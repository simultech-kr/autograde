"""Offline compatibility check for reviewed institution updates.

The caller verifies the two source manifests and the stopped installation.
Here we compare what *pip actually installs*, without importing either release,
opening a school database, or treating a shared package version as a promise.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile
import zlib


# Reviewed R4 declarations. New format families require an explicit migration
# and rollback rehearsal. In particular, MAX(platform_schema_migrations.version)
# does not cover course/identity initialization, JSON ledgers or on-disk blobs.
_DECLARATIONS = (
    'autograde/platform_state.py', 'autograde/state.py', 'autograde/instructor_identity.py',
    'autograde/rubric_store.py', 'autograde/deployment_backup.py', 'autograde/closure_history.py',
    'autograde/platform_bundle.py', 'autograde/content_contract.py', 'scripts/deploy/deployment_config.py',
)
_R4_DECLARATIONS = '1f430ccd3c92200294fb00849e140e012bee0cbb49e5e2bb4042085e521fcfcd'
# R8.4 checks the operator's review before activating a restored directory.
# Existing archives, rows and receipts have exactly the same on-disk format.
_R84_DECLARATIONS = '54e32944c32d5aad9014002d18c421b89871aa5f538af3bbeffb37cd8bf5d8a3'
# R8.9 changes SQLite connection setup and coalesces committed last-seen
# writes within one request. The migrations and persistent formats are unchanged.
_R89_DECLARATIONS = 'cc4482dd346bf88296d585d12e274f47eb2b3b48d7fb7a0abfed178993915d7f'
# R9.5 adds a SELECT-only instructor projection in platform_state.py. The
# stored receipt, rubric, diagnostics and migrations retain the R8.9 format.
_R95_DECLARATIONS = '3f4374a5c606f65570e1f350bf116ea0614b22e5c40d97794fdfc3709762ab50'
# Only list_bundle_dashboard_rows in platform_state changed, to filter
# read-only results by their opening time. No DDL or receipt changes.
_R1023_DECLARATIONS = 'b34b71342deb33a4f2e3e1b3903d6293a22294246dd73dd0936d7628777e1d84'
# R10.27 extracts the existing public grade decoder from platform_state.py.
# No changes to writers, migrations or persisted publication policies.
_R1027_DECLARATIONS = '1fa37281c0eab645c3541c054658a1e78381616b1c3977ddfe31f1e55ff85293'
# R10.30 shares bundle admission with authenticated web submissions. The
# immutable receipt schema and deterministic bundle format are unchanged.
_R1030_DECLARATIONS = '1b5733c8be4cd52441b259e6d15a3af000897603dc8aa32c8c7aaf5501117212'
# 947c4ce shares the existing receipt SELECT and reads two published results
# in one snapshot. No changes to writers or migrations. This is not approval
# of a new full-server upgrade pair.
_REVIEW_DECLARATIONS = 'eede64d1b6f52d2842f360a919d1afb034bb0249e0a4517aa8008d5d0ec9d6cb'
# Both R10.49.2 and R10.49.3 understand the optional Google installation
# setting. Neither the flag nor the institution ID is added during a switch.
_R1049_DECLARATIONS = '12c44707598be887268882e74a82816eb003fe0c23634f3b4be80dd0305bd895'
# Keep the two dependency sets separate, even with both plugins turned off.
# Each row is (edition, source manifest without this verifier). The manifest
# covers the wheel, Python dependencies, Nginx, installer and all web sources.
_CASE_RELEASES = {
    '5472bce1fa4d922e92f535554b5cbd3ea34c69810ea172dfe629ba9c85adb775':
        ('standard', '504e423e77a081e0c6d468c8070354c8d50a645a3a1cfd151cefb166265e0941'),
    'd1f087329c937c2ff6cba6a020840cca08d17d29529c40254f58b50f3a0c301d':
        ('standard', 'b57f7515718254457170343b01c0edcfaf993196dbf1152f8c0e416457d04ff1'),
    '37e29175b31392f4151e00dfe8d3b361b422f58d96944e0e352e3b1d9190f1ae':
        ('google', '2e8b4c265b8265506c4cc5c96ce692d9da8bfd5270dcfc4f6d077454802f519e'),
    '424777a7d49fa6cb6455b3fd2faf905385b62ab95c5867be674e2e3b6b35b718':
        ('google', '38d5ab6bcaaf5237f6d137293936dd06c7abc1d1f82c94ee4733a7806fe73334'),
}
_CASE_REVIEW = 'autograde/assignment_case_review.py'
_CASE_TRANSITION = 'python-case-review-r10.49.2-r10.49.3'
# The switcher runs outside both archived releases. Pin the complete source
# manifest (including each embedded switcher), not only the server wheel.
_LESSON_RELEASES = {
    'a242ce7237b72d28665216c18c85dbecb538e4fb2a3ca2a3ab7ea5f8f03cd3d1':
        ('standard', 6, 'd32668f78bd1d13058cfda37251fce1d42a329dffc5d6f952737ecfe255e3a61'),
    '2e0fd3737e7420a1fe84a79b0f01e3f2eebbd013e79d95b1d905bc16a829a71b':
        ('standard', 7, '4cb62403e17c689206947c7c4df94bf80db3019a5056a06884a90f38bf87d0d7'),
    'd3d57e23fd3110af8231d16c1f5ecc926204e989a057d88601dc31b0c970a633':
        ('google', 6, '4936b0c9200f61b89969a29dff35e8fa2acee7794bdebbe7dcda7fb605b15cb4'),
    'eaedc7681e26850451ef0c592dc863a917bb9f83d39b4ebb44a580301eddf237':
        ('google', 7, '9c6c0f385884f161eb42ee416c22b019eea55b3e0884234d7cb95355d49b1894'),
}
# Exact, reversible instructor preview transition. Job details gain an
# optional, sanitized "preview" member that R5 ignores. No schema changes.
# Fingerprints cover the full server payload, locked dependencies and config.
_PREVIEW_PAIR = frozenset({
    '844811473d356c49560e5afc97e66a519aeea6e2ae88129f25ea9e6766b63cad',
    'd9db46e9944bd0843249006e924e7da6eab7338e36d9536586104a71c4a49f3b',
})
# R8.1 and R8.2 share their backend. R8.3 adds only the in-memory TLS
# observation and explicit operator command. There is no storage migration.
_PUBLIC_CHECK_PAIR = frozenset({
    'd9db46e9944bd0843249006e924e7da6eab7338e36d9536586104a71c4a49f3b',
    '4e2ee5672f3ec55a9a7e144b54b9469ca0121fe2be48d031723e84493670b108',
})
_RESTORE_REVIEW_PAIR = frozenset({
    '4e2ee5672f3ec55a9a7e144b54b9469ca0121fe2be48d031723e84493670b108',
    '19e1a8487c159f0009237e1084afab5471cd1ec518cb56f5244b83c20bdaa906',
})
# Only the proxy template changes. Existing school proxies remain operator-owned.
_CLASSROOM_PROXY_PAIR = frozenset({
    '19e1a8487c159f0009237e1084afab5471cd1ec518cb56f5244b83c20bdaa906',
    '95daf1037eb696e830907762dd65c3c37a0b9c20e197bf466911ad2302adae58',
})
# The instructor-only teaching view reads existing published drafts and
# results. No schema, grading, stored data or reverse proxy changes.
_TEACHING_PAIR = frozenset({
    '95daf1037eb696e830907762dd65c3c37a0b9c20e197bf466911ad2302adae58',
    'f581b6eb681180f4f81b1ec70e70737d5e1fdd34d60f2684282f12ebb061e1bf',
})
# Direct assignment handoff, request scheduling and grader client waits.
# The direct claims location changes independently of the live school proxy.
_CLASSROOM_START_PAIR = frozenset({
    'f581b6eb681180f4f81b1ec70e70737d5e1fdd34d60f2684282f12ebb061e1bf',
    '752eadffecc98465f43a0585566569efb3122866d7b32c678eff36238a51ec6b',
})
# R9.0 projects the existing published IDE examples. Failed validation
# cases may have a test_statuses list in details_json. R8.9 reads only
# known case fields, and R9.0 accepts older cases without this list.
# Both payloads use the R8.9 declarations, proxy and locked dependencies.
_INSTRUCTOR_PRACTICE_PAIR = frozenset({
    '752eadffecc98465f43a0585566569efb3122866d7b32c678eff36238a51ec6b',
    '30123a037fa4272e06b057721c82d7980f84fc26c317bc3c3667d3552d9065ca',
})
# R9.1 projects the two adjacent visible receipts in the current read
# transaction. No new persisted fields, rollout settings or dependencies.
_CASE_COMPARISON_PAIR = frozenset({
    '30123a037fa4272e06b057721c82d7980f84fc26c317bc3c3667d3552d9065ca',
    'd35ab9f138a16897c1114ca580e30e5f72d816209e9dbbb133a57453a440b2d1',
})
# R9.2 adds one optional read-only query and derives queue counts from
# existing receipts. No new tables, worker setting, proxy path or dependency.
_GRADING_PROGRESS_PAIR = frozenset({
    'd35ab9f138a16897c1114ca580e30e5f72d816209e9dbbb133a57453a440b2d1',
    '094da437c37db12f497448e9ef057a2e3798133317540517d7125d8c0ec5826f',
})
# R9.3 instantiates regular private drafts from bundled exercises. The
# precheck filter only projects existing results. No persisted preset key,
# schema, dependency, proxy or grading format change.
_WORKSHOP_CATALOG_PAIR = frozenset({
    '094da437c37db12f497448e9ef057a2e3798133317540517d7125d8c0ec5826f',
    'b60d1e2be057cae23e4e166d45ca88268777000766dd9511232fd420a9dfcc54',
})
# Selected-receipt feedback and source navigation only. R9.4 refreshed
# the Ubuntu installer, so the previous institutional server is R9.3.
_R95_SERVER = 'adf36af3c106d43c1f064965315166542de6c94194518e0d30c482e940305a6f'
_RECEIPT_FEEDBACK_PAIR = frozenset({
    'b60d1e2be057cae23e4e166d45ca88268777000766dd9511232fd420a9dfcc54',
    _R95_SERVER,
})
# R9.6 can grade R9.5 assignments. The reverse depends on which recipes
# are already stored in the institution's data directory.
_R96_SERVER = 'f0a0c45d83ded9b4e70330845c6cf9a6ee15a5b244552d8f8db75a633a5d7750'
_PYTHON_FIRST_CASE_PAIR = frozenset({_R95_SERVER, _R96_SERVER})
# R9.7 was a Mac workshop refresh. The web and CLI now share the writer
# for the same two CSV fields. No database, proxy or recipe change.
_R98_SERVER = 'c60bbc16d275c1fde3126b3fdeb4a389dee990e2fe8e999fd7a8841b3acde43e'
_RESULTS_SCOPE_PAIR = frozenset({_R96_SERVER, _R98_SERVER})
# Per-assignment portal opt-in uses existing course events. The browser
# runtime is release-owned, so switching back restores the old source tree.
_R104_SERVER = 'fb1574bbed213b850beb5df0ad8daccc70f1354dcb73e95d54bc97d115ce12c5'
_PORTAL_PRACTICE_PAIR = frozenset({_R98_SERVER, _R104_SERVER})
# Static syntax lesson gated by current instructor results. No new records,
# permissions, grading rules, proxy paths or runtime dependencies.
_R108_SERVER = 'd700adcc6deba68a6b441a76055ad93a789f4d345a47d9aee1aa1048bc766216'
_PYTHON_PRECHECK_PAIR = frozenset({_R104_SERVER, _R108_SERVER})
# R10.9 was a teacher kit. R10.10 parses pasted cases in the browser
# and retries ZIP uploads using the existing draft fields and receipts.
# No new storage declarations, proxy settings or dependencies.
_R1010_SERVER = '0cda5e3b1173c50af372312c51ffa5a19ce60245055f133ec6f56d6beaac223a'
_PYTHON_TABLE_PAIR = frozenset({_R108_SERVER, _R1010_SERVER})
# R10.11 adds comparisons against the stopped reference during restore.
# No change to live storage, backup format, dependencies or server configuration.
_R1011_SERVER = '27385444b2a363589656416f3d95d125c2856212e59e45c6d8c98a82a77c6827'
_RECOVERY_PUBLICATIONS_PAIR = frozenset({_R1010_SERVER, _R1011_SERVER})
# R10.12 was a Mac teaching kit. R10.13 carries its editable Python exercise
# across installations via the existing direct draft and role ZIP formats.
# Preview is read-only. No change to schema, dependencies or proxy routes.
_R1013_SERVER = '1a12fb9da6f9d070d9fecf0b925a6bb69f8605fdcfa5236c06949be89c6ea85f'
_ASSIGNMENT_TRANSFER_PAIR = frozenset({_R1011_SERVER, _R1013_SERVER})
# The semester catalog uses ordinary drafts, role archives, creation request
# keys and existing opens_at/due_at fields. R10.13 can still edit the drafts,
# but its class report counts published exercises before their opening time.
_R1021_SERVER = '14b7e1fe526faa22d4a955c374f1db6964b0bad0703f26ef11d7020359732114'
_SEMESTER_PAIR = frozenset({_R1013_SERVER, _R1021_SERVER})
# R10.22 enqueues standard per-draft validation jobs and follows existing
# assignment revisions. Neither its batch selection nor progress view adds
# persistent fields. Pin both origins explicitly, never by transitivity.
_R1022_SERVER = '8dbd559b9ca71bdc3b6e03a0aa0f835484baf9cd062f8cbda88c30404c5b8dbe'
_SEMESTER_BATCH_PAIR = frozenset({_R1013_SERVER, _R1022_SERVER})
_SEMESTER_PLANNING_PAIR = frozenset({_R1021_SERVER, _R1022_SERVER})
_R1023_SERVER = 'b1c18df06da34062441682dc9ad6ac90eec6c650d40007271cb44557179fb992'
_OPENING_PAIR = frozenset({_R1022_SERVER, _R1023_SERVER})
# R10.28 ships the same R10.27 application with an updated offline installer.
_R1027_SERVER = '219f099844fa83f3eb4636cb62926ba36d7e71be8593b3f0107c2dee3c2c9c0c'
_STUDENT_FEEDBACK_PAIR = frozenset({_R1023_SERVER, _R1027_SERVER})
# The previous app reads web submissions as ordinary receipts and cannot
# issue new web receipts. It may list the inert web actor as a revoked device.
_R1030_SERVER = 'f29283c7bba8afc6b8993a3471cfe760121c16cee7eea85f877087b668b06aeb'
_PYTHON_WEB_PAIR = frozenset({_R1027_SERVER, _R1030_SERVER})
# R10.31 distinguishes students who submitted via either channel from IDE
# acceptances and separates read-only polling in the example proxy. The
# installed proxy, underlying queries and persisted submissions are unchanged.
_R1031_SERVER = 'cf71ddb216cc5866fb4001d79711f54c794be665a784cf5ab1cc37e4a89aaaaf'
_WEB_CLASS_PAIR = frozenset({_R1030_SERVER, _R1031_SERVER})
# R10.32 added browser practice without changing the R10.31 server. Bind
# the predecessor to its editor entry and isolated frame in both directions.
# R10.33 changes only instructor_assignment_handoff.py and instructor_web.py.
_R1032_BROWSER = {
    'web/src/app/python-lab/frame/route.ts': '1c3fdda2fd01b0555b866e406f01e15d681f99593ac6fa7e64c7722a2a191c8d',
    'web/src/features/student/PracticeLaunch.tsx': 'b1262eee89b2e137ac06bbf5b181cc167dbef6e58dd77554ac4a261a4cfd6d89',
}
_R1033_SERVER = '4146a30eeda04d489a010a204c41d1bd881cabc8543a30b0ae18e8e123b162f3'
_BROWSER_HANDOFF_PAIR = frozenset({_R1031_SERVER, _R1033_SERVER})
# R10.34 records the two existing permission events in a single transaction.
# Receipt recovery only reads existing submission and idempotency records.
# No changes to storage formats, dependencies, proxy or grading rules.
_R1034_SERVER = '19e30a69715ba38ba9e61555c51ef96b7456e5c4405134de57ab6c55dd601f53'
_BROWSER_SETUP_PAIR = frozenset({_R1033_SERVER, _R1034_SERVER})
# Instructor-only authoring tools and student ZIP guidance change no stored
# recipes or submissions. The new ZIP shell needs the paired student decoder.
_R1035_SERVER = '4c883d1654756f7c0d0fccc7d4f251d827c0d449d145b663d9eab7ef8d2d2f12'
_FACULTY_PAIR = frozenset({_R1034_SERVER, _R1035_SERVER})
# Drafts are local encrypted files. No changes to course storage, receipts or
# the published lab format. Verify both student surfaces for rollback as well.
_R1036_SERVER = '32fe95459b70e5f7fd5b92205c2303f218ece2d2dca41a87cb58cd3a85c0da67'
_DRAFT_PAIR = frozenset({_R1035_SERVER, _R1036_SERVER})
# Explicit shutdown acknowledgement and lock-free signal notification.
# No receipt, grade, worker job or settings format changes.
_R1037_SERVER = 'ea45ad47afd6fa9257c2928a7c6bf1fdfbe68bab1d177d70f184d3ddf1676907'
_DRAIN_PAIR = frozenset({_R1036_SERVER, _R1037_SERVER})
# The full instructor editor uses the fixed public runtime already in R10.37.
# Only the teacher UI, offline renderer and its six resources change.
_R1038_SERVER = 'b163c9bb6630887c2ed4a5dd3614e8e288d4d23244ecea36ff48e3930fa739d5'
_STUDIO_PAIR = frozenset({_R1037_SERVER, _R1038_SERVER})
# R10.39 reads existing receipts and adds a file inventory to the generated
# semester ZIP. Neither the original submissions nor the stored grades change.
# The new authenticated download needs manual review of the proxy template.
_R1039_SERVER = '07f3b851d713707a1a92193033765c9f105213c33b82a807034aa559d3fba1d2'
_SEMESTER_CHECK_PAIR = frozenset({_R1038_SERVER, _R1039_SERVER})
# R10.40 adds instructor-side setup and UTF-8 size guidance. Published
# permissions, underlying lab ZIP, scores and submission format are unchanged.
_R1040_SERVER = 'fb1a2ff78e261a54ad1d7da503b87dabcdfd43aad23d2d3bbb1f588e28dedaa5'
_RECEIPT_RECOVERY_PAIR = frozenset({_R1039_SERVER, _R1040_SERVER})
# R10.41 retains the packaged lab and course schema. The new ZIP suffix
# with 14 notices must be deployed together with the reviewed decoder.
_R1041_SERVER = 'd0f6039865b2de3a1303e952786651829bcf7fdf58248bc62ce1e6f2786f95bb'
_RESUME_PRACTICE_PAIR = frozenset({_R1040_SERVER, _R1041_SERVER})
# R10.42 creates ordinary Python drafts from a new teacher-only bank and
# compares two persisted results with SELECTs. Both releases use the R10.41
# student runtime, decoder, receipt recovery and deployment configuration.
_R1042_SERVER = '5562b29e34674940a625104d6bda301fd0ce599ebd62dc6a63f5223c020655fe'
_CAFE_PAIR = frozenset({_R1041_SERVER, _R1042_SERVER})
# Term transfers write ordinary private drafts, uploads and existing request
# rows. Older releases still see each semester marker. No job/grade migration.
_R1043_SERVER = '9692ebab8f8542a00442ec944a52880bd45f1c56ee4b5a85c98d77bdd4606aee'
_TRANSFER_PAIR = frozenset({_R1042_SERVER, _R1043_SERVER})
# R10.44 reuses opens_at and due_at in ordinary drafts. An older server
# preserves the opaque request digest and can still edit scheduled drafts.
_R1044_SERVER = 'efa2158786a7236e54986e6c98a1a1c4ac6479a38f115a896b9867011cbab0d3'
_SCHEDULE_PAIR = frozenset({_R1043_SERVER, _R1044_SERVER})
# R10.45 kept the R10.44 wheel. R10.46 changes only instructor_browser
# and instructor_check_feedback there. Neither the grade nor draft format changes.
_R1046_SERVER = 'd62d2f1feb15c18af04395d58ed9535da598ea84705af8271abe0ff3f82c9e1b'
_GUIDANCE_PAIR = frozenset({_R1044_SERVER, _R1046_SERVER})
# R10.47 shortens verbose feedback instead of removing test verdicts and
# rejects incomplete validation previews. R10.46 reads the bounded result
# unchanged. Renewed student drafts remain in the current browser tab.
_R1047_SERVER = '551c9b865ecd52e56aae160555014bcac8d59b97e2cbbca14f8ee6140e80c201'
_GRADE_CONTINUITY_PAIR = frozenset({_R1046_SERVER, _R1047_SERVER})
# R10.48 keeps the R10.47 web UI and schema. The updated evaluator
# fingerprint is accepted only by R10.48, so the reverse direction must
# also inspect the stopped site's actual assignment and receipt files.
_R1048_SERVER = '3a2ac033d6021d646611479bfbe5de89611fc9fc83c5bb71ff27d09bdbb5cffa'
_GRADING_BUDGET_PAIR = frozenset({_R1047_SERVER, _R1048_SERVER})
_DRAFT_UI = {
    'PracticeEditor.tsx': ('36ba101594326d92eb5833cf447ffde0c6b56ec0958ee53af832e7dc0e1bf659',
                           '3cf6460e530244e8b33303bee5239c45968e1b0e405c9e529666ee1ed644a6d3'),
    'StudentPortal.tsx': ('a79fb9098d6d430a0ff29060cd8b32ebe2899509762cfefbab60a0abf428a1e6',
                          '0ef69fbf6afaec536a24a509a71d32c42297d4438d4478a2763dd1b0a9d7a50d'),
    'student.module.css': ('6eb9374c6eb09ed5ddf3fe1de8508f16e7acaeb9e291b5ae6bdd0206153e22f2',
                           '484f9ae82c51c0b3318224ad30831011d26f907db4f285f2f2bafcc1337bf4f3'),
}
_COURSE_DECODER = '5ce50efda2449c2ceb17dc34537a49bb78aad781bab44cf6362e03ed7b4f8931'
_RESUME_UI = {
    'practicePackage.ts': (_COURSE_DECODER, '91d2196700ecc296d2a7259877f233e6da84e309b11904ef876481efe3dd0998'),
    'PythonSubmission.tsx': ('83255ddaf923c2ac35591fd2416f88445067cfd204b70528c22bf4c2d8e27be8',
                             '05d51c7ea8049e4813ad9023589729a5dcdcba45cb33d35c04850941ed0c1689'),
    'PracticeLaunch.tsx': ('0a6e96cb5ce07e15a09fabe7e2006d64763a28a0d1fa8341d22387437ea56332',
                           'bcdaa338ae053e738a27267085083ff2674f7739c1cd5966808ae1a4d37f1b63'),
}
_RECEIPT_UI = {
    'StudentPortal.tsx': (_DRAFT_UI['StudentPortal.tsx'][1],
                          '36867beccabbb86ec769e168a6822215b2556b63749fc1f176529e2d2e54eb52'),
    'PendingReceipt.tsx': ('f2114495373ca77201b236cba394baf3bbaeba29061688016053912648829b1b',
                           '92df8b18736f0a395f477aaf00295a038bad669a2a8b7352a7228ddd3b7ce469'),
    'StudentScores.tsx': ('efdd3f4ed8cad081b48e8e2d6006c4ee7de5a05fbea44c3871b5fb8b0db408ee',
                          '784a124390fa1211d5a739f861d83077fae76eae3abd2a500a0905441901c6d3'),
    'client.ts': ('db741beac7dc3a7f408f956ef68a1cd8477a86b38a2eb9def8a0a16e3e7dea64',
                  '75afa41f7ffa889e64aed3f2bff1e87988396f85986a280a2a76a30ca62c25f1'),
}
# Check both directions against the reviewed web builds. In particular a
# shared wheel alone cannot distinguish the R10.44 and R10.45 score views.
_R1045_UI = {
    **{key: pair[1] for key, pair in {**_DRAFT_UI, **_RECEIPT_UI, **_RESUME_UI}.items()},
    'StudentPortal.tsx': '16b9687f99b4404a6d0ec1ddff33434630d6971144874f8d704ccdca870f6fbc',
    'scoreboard.ts': '3627d988375f95fa72d868acddcca3f5ff9637744d78872aaaa6c42b9b764354',
}
_R1046_UI = {
    **_R1045_UI,
    'PracticeEditor.tsx': '4284db0d78761d2370452e836a17dc99f7756ea34f4ab0d70fe3ca2abe6a2302',
    'PracticeLaunch.tsx': '6e0b81c1eabe210fcf09199a211462a0a6a56ba3e9048e3dbfe8d45de1bfa4af',
    'PythonSubmission.tsx': 'f4eadaed7ade50e0f9321508770693c93fa8fd1b6e9207d423a0c3ae0101e5e7',
    'StudentPortal.tsx': '770b62e95b5941ff6bfffb275cf39938aae0a209e26ad9ffcc445f50dd475a1b',
    'SubmissionDeadline.tsx': '7ac0b40750f6a9c899562695c4af5b85d8b1a988da357ace99115e0675d9123a',
    'student.module.css': '7c1470f851c7e5217d6f7730dba0e824ef5a14a450af95124e31387ce3650670',
}
_R1047_UI = {
    **_R1046_UI,
    'StudentPortal.tsx': 'fdb0d65a5472d6e0d85d10a05b6f0f4bf62845074c9c2d1a9a5fb55ebe7fccc0',
}
# Facts about the reviewed installation pairs above, not the development
# checkout. Schema 28 adds private, individually acknowledged feedback.
_FORMATS = {
    'contract': 'autograde.institution.storage.v1',
    'platform_schema': 27, 'collector_schema': 6, 'instructor_schema': 1, 'rubric_schema': 1,
    'profile_schema': 'autograde.deployment.v1', 'backup_schema': 'autograde-backup-v1',
    'closure_schema': 'autograde-closure-history-v1', 'bundle_schema': 'autograde.bundle.v1',
    'content_schema': 'autograde.content.manifest.v1',
}
_CONFIG = (
    'scripts/deploy/deployment_config.py', 'scripts/configure_portal_ui.py',
    'config/nginx-autograde-portal.conf.example', 'config/nginx-autograde-next.locations.conf.example',
    'release/server-requirements.txt', 'uv.lock',
)
_WHEEL = re.compile(r'school_autograde-([0-9][0-9A-Za-z.+!_]*)-py3-none-any\.whl')
_DIST = {'METADATA', 'WHEEL', 'RECORD', 'entry_points.txt', 'top_level.txt'}
_LIMIT = 32 * 1024 * 1024


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _fingerprint(files):
    return _sha(json.dumps(files, sort_keys=True, separators=(',', ':')).encode())


def _file(root, name):
    path = root / name
    if path.resolve(strict=True) != path or not path.is_file() or not 0 < path.stat().st_size <= _LIMIT:
        raise ValueError('설치본의 파일과 경로를 확인하세요.')
    return path


def _server(root):
    candidates = list((root / 'release').glob('*.whl'))
    match = _WHEEL.fullmatch(candidates[0].name) if len(candidates) == 1 else None
    if not match:
        raise ValueError('업데이트할 두 설치본에 서버 wheel이 하나씩 필요합니다.')
    wheel = _file(root, 'release/' + candidates[0].name)
    prefix = f'school_autograde-{match[1]}.dist-info/'
    files, metadata = {}, {}
    with zipfile.ZipFile(wheel) as archive:
        items = archive.infolist()
        if len(items) > 2048 or sum(i.file_size for i in items) > _LIMIT:
            raise ValueError('서버 wheel의 파일 수나 크기가 확인 가능한 범위를 넘었습니다.')
        for item in items:
            name = item.filename
            if (item.orig_filename != name or item.is_dir() or stat.S_ISLNK(item.external_attr >> 16)
                    or '\\' in name or any(part in ('', '.', '..') for part in name.split('/'))):
                raise ValueError('서버 wheel의 파일 경로를 확인하세요.')
            data = archive.read(item)
            if name.startswith(prefix):
                key = name[len(prefix):]
                if key not in _DIST or key in metadata:
                    raise ValueError('서버 wheel의 패키지 정보가 올바르지 않습니다.')
                metadata[key] = data
                continue
            if not name.startswith('autograde/') or name in files:
                raise ValueError('서버 wheel에 중복되거나 지원하지 않는 파일이 있습니다.')
            if _file(root, 'src/' + name).read_bytes() != data:
                raise ValueError('서버 wheel과 설치본의 소스가 다릅니다. 같은 빌드의 파일을 사용하세요.')
            files[name] = _sha(data)
    if metadata.keys() != _DIST:
        raise ValueError('서버 wheel의 패키지 정보가 누락되었습니다.')
    # RECORD and the README change when the release is repacked. Compare the
    # executable entry points and dependency declarations, not the prose.
    header = metadata['METADATA'].split(b'\n\n', 1)[0].splitlines()
    if b'Name: school-autograde' not in header or b'Version: ' + match[1].encode() not in header:
        raise ValueError('서버 wheel의 이름이나 버전을 확인하세요.')
    files['METADATA'] = _sha(b'\n'.join(line for line in header if not line.startswith(b'Version: ')))
    for key in _DIST - {'METADATA', 'RECORD'}:
        files[key] = _sha(metadata[key])
    return files


def _inspect(path):
    if path.is_symlink():
        raise ValueError('설치본의 원본 경로를 사용하세요.')
    root = path.resolve(strict=True)
    files = {key: _sha(_file(root, key).read_bytes()) for key in _CONFIG}
    lab = 'release/Autograde-Python-Lab.zip'
    if (root / lab).exists() or (root / lab).is_symlink():
        files[lab] = _sha(_file(root, lab).read_bytes())
    files.update(_server(root))
    # Web frontend, standalone installer and static styling may change. No
    # exception for a Python module based on a "view" or "web" filename.
    files.pop('autograde/web_tokens.css', None)
    return files


def _case_edition(root, payload):
    """Require the actual reviewed portal and deployment files on both sides."""
    edition, expected = _CASE_RELEASES[_fingerprint(payload)]
    try:
        root = root.resolve(strict=True)
        manifest = json.loads(_file(root, '.autograde-source-manifest.json').read_bytes())
        verifier = 'scripts/deploy/upgrade_compatibility.py'
        # The enclosing archive pins this file. The previous release used
        # an older verifier. Never import its code or use it to make the plan.
        verifier_hash = manifest.pop(verifier)
        if (_fingerprint(manifest) == expected
                and _sha(_file(root, verifier).read_bytes()) == verifier_hash
                and all(_sha(_file(root, name).read_bytes()) == pin for name, pin in manifest.items())):
            return edition
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        pass
    raise ValueError('R10.49 설치본의 서버·웹·배포 파일이 일치하지 않습니다. 검증한 원본을 사용하세요.')


def _lesson_release(root, payload):
    edition, version, expected = _LESSON_RELEASES[_fingerprint(payload)]
    try:
        root = root.resolve(strict=True)
        manifest = json.loads(_file(root, '.autograde-source-manifest.json').read_bytes())
        if (_fingerprint(manifest) == expected
                and all(_sha(_file(root, name).read_bytes()) == pin for name, pin in manifest.items())):
            return edition, version
    except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
        pass
    raise ValueError('R10.49 설치본의 서버·웹·배포 파일이 일치하지 않습니다. 검증한 원본을 사용하세요.')


# R10.49.11 → R10.49.12 is the first additive schema change. Bind the
# reviewed server + dependencies and the entire browser + installer together.
# The v28 verifier is checked against the running tool separately to avoid
# embedding its own digest. These are not general approvals for v27/v28.
_GUIDANCE_RELEASES = {
    'd0081cf9d3cb60322dce61924aca5e8f9a1be374c775bd1911803b5a7dc31abe':
        ('standard', 27, '1f57449834e9da6903662d90a8a1fc8705f845ea4bffa1f4c6d4dfd9ac43235d'),
    '4ea6d88fad266a86d828dcffeeb5ee5df023172ce4bed700aecd5d619920aeb4':
        ('google', 27, '08ff678a1c0b31f36ace206259ad70721b69923fbe9d74aba9b5b96793f5b777'),
    'e41fdc36d1f27412afd94530ec992f6f03e88ca9e202e89442b5372f5cefd8bc':
        ('standard', 28, '34679727a3e02a694735dab47e8e013b9fd8e89f645c43a21eeb92b960852c7c'),
    '9975b1e49a37d3c2ed7567adf5d6711a354c822567f9d5a6f086a88e2059199b':
        ('google', 28, '0a8109f9bf0cd540dda87e3bbca8e282f7ed1ac1f41a6150c74fef689058aa04'),
}
_GUIDANCE_SCHEMA = 'autograde/submission_guidance_schema.py'
_GUIDANCE_TRANSITION = 'submission-guidance-r10.49.11-r10.49.12'
_GUIDANCE_NOTICE = ('스키마 28은 이전 프로그램으로 되돌릴 수 없습니다. 수업을 중지하고 최신 백업과 '
                    'SHA-256을 별도로 보존하세요. 갱신 중 사본으로 검증하고 최초 시작 때 원본에 적용합니다.')

# R10.49.13 keeps storage at 28. Bind its complete manifest except this
# verifier, which is checked separately against each release's original.
_R104912_VERIFIER = 'f755649ccbdf76885169bfff8a7f1ef431e88bcd1188d65961e4f5c4b89970d2'
_DASHBOARD_TRANSITION = 'dashboard-r10.49.12-r10.49.13'
_DASHBOARD_RELEASES = {
    '4b346ffe3a8cf22cab4611c377d351706dd187f64d3a9b7b6a82e28e0f9ab245':
        ('standard', '1f3b9e25908f07d40f67bc4a1a651dbdd53f77a8c61bb248ec4ca1e4ecda29a8'),
    'db6eb008618c8dfb9f45079d9010ba26ddf729b25b2905485f73ad5ab3aa63a1':
        ('google', '337d897bee8d788f964159f05e1e2d63a5ffc7509f255e1f1d959e8f9d2f381e'),
}

# .13 and .14 have identical server payloads. Every .14 pin belongs to a
# specific .13 server and edition. Never infer the web release or a no-op
# from the wheel, database schema or package version alone.
_R104913_VERIFIER = 'bd79752747fed72d050b9259ba10d9d35dc527c4bf68c4a27f845d822b0cebd2'
_SEAT_TRANSITION = 'seat-r10.49.13-r10.49.14'
_SEAT_RELEASES = {
    '4b346ffe3a8cf22cab4611c377d351706dd187f64d3a9b7b6a82e28e0f9ab245':
        '1d319a9191b06310a99ddea740abd448684ac779e51266987aabcdbcd9df77b8',
    'db6eb008618c8dfb9f45079d9010ba26ddf729b25b2905485f73ad5ab3aa63a1':
        'f58c6aa4b63cdc232fd22b1ab60e633038e4e23f76964761360d0db71427c461',
}


_R104914_VERIFIER = '5364df16d0eb38cad076ea6c0d5940e83cd71380d63c71fa9a4810d24a5dec05'
_BATCH_TRANSITION = 'batch-r10.49.14-r10.49.15'
# The batch writer uses the existing per-receipt table in schema 28.
# Pin each server and its matching UI, including capability and filter routes.
_BATCH_RELEASES = {
    '09c2610cfa20f27f9d7ae342ab6ca565a9390ee3dfd0c784eae731c7b74f9c40':
        ('standard', '4178a01e67376847e9d080e3ff24f3e7624defef84c34a844b1e79113ef46597'),
    '475b0091593a121618328c27da52c3af930dbf2861959cab1b4592af6b145c43':
        ('google', '393135e121240e534f4ddb510b53d74aa5af92ebd5b77a8da513082c13b8651c'),
}


_R104915_VERIFIER = '450ba07cd5e1c203fc44625f7422be3c31ffa258039a03950ce75c3dae055095'
_FOLLOWUP_TRANSITION = 'followup-r10.49.15-r10.49.16'
# The follow-up compares released attempts and notes already in schema 28.
# Its deployment includes both the read-only query and the portal entry points.
_FOLLOWUP_RELEASES = {
    'ccc03744309dd7595b7fd4c829701fa4982dd4b5db99a6350f54e33f60fe5b57':
        ('standard', '1c5fb2a585c6e0ac7cc7d0252ee9538e844ab3d3c49001a174f7f2d1c75805f2'),
    '9dc37ee4d7a1b878991737e8d4e4e52247568e173187469ebf4b17f663616d46':
        ('google', '88bdcd78622a8004c2177d006f3159d99991473a9a2127b259be822a69efe14b'),
}


# The .17 student editor uses the existing .16 receipt and practice APIs.
# Bind each edition's unchanged server to its own browser and upgrade tool.
_R104916_VERIFIER = 'bf53850295d4fadd798b2012224f0ccf719090a28e4d79aa31e3520cc4df8dcd'
_GUIDED_TRANSITION = 'guided-r10.49.16-r10.49.17'
_GUIDED_RELEASES = {
    'ccc03744309dd7595b7fd4c829701fa4982dd4b5db99a6350f54e33f60fe5b57':
        '0ae89f3c6e79b7bfd1a1d22631595d82c83ac219aed1cc9ff9561e8ab85f8890',
    '9dc37ee4d7a1b878991737e8d4e4e52247568e173187469ebf4b17f663616d46':
        '35349be4c1c301603fca255ddc0827d79c2ff62ae8da9e7c52e59d90b54e93e9',
}


_R104917_VERIFIER = 'fe3fe204165801fc87ae02ac552eee5527f9be94bb9b15bb6dc5ebe16647509e'
_MAINTENANCE_TRANSITION = 'maintenance-r10.49.17-r10.49.18'
# Pair the server payload with its complete edition-specific manifest. As for
# earlier releases the verifier is checked separately to avoid a self hash.
_MAINTENANCE_RELEASES = {
    '20acfa5911ab94da687aad2164854117a29fc3e10cb6775db200c820b2ba68f3':
        ('standard', 'db882f898ad1a4c0055c8c60dfe61b2d585a9ebecb473ccb589c0081c7425965'),
    '9c44d4882a6853e5ef2339125c904bc4ef6ecee0ad983242749160999068a85f':
        ('google', 'bf2d4e4a631bc177f5e57fa295965de1e6ddf89be8a900fd0dd0e107b3670068'),
}


# R10.49.19 ships a private web dependency and a more specific grader
# startup diagnostic. Both editions keep the same schema and receipt format.
_R104918_VERIFIER = '4d353580ecbc4287f335de671e6e200933c4c130de97f337ff1682f31b69c681'
_WEB_VENDOR_TRANSITION = 'web-vendor-r10.49.18-r10.49.19'
_WEB_VENDOR_RELEASES = {
    '96e85782af2bd41f5d38b79ed0496162a4aa0063862ef2c44df913c8f6d04c6f':
        ('standard', 'e4ec727715b9ad6aaf8bcdf1a51f4c86e488d14bbfe71fedc299562facf220e7'),
    '010bd69d502106f970ab7ee9f59fd6368213faa87b97acd3be5d31d8de67d7f9':
        ('google', 'a1ee8c9b9a3e90fc042190380ff059680c398a06d6ebbf4424587951cd581c9c'),
}


# R10.49.20 changes the student practice ZIP generator, not the database.
# Bind the prior verifier to its own release even after the new pins are added.
_R104919_VERIFIER = '750a693ad56070e45f402bc6c9b7800098a354b756062d55d3a1590163904036'
_LEARNER_TRANSITION = 'learner-save-r10.49.19-r10.49.20'
_LEARNER_RELEASES = {
    '2a8c6b3ecb1ae34bbcc87013dee6351f8044dc73ae293d222ae4bef9dad2775b':
        ('standard', '74933ea19a0e294918f4e2db446948798f63b8c252a283d031e3b3d527be5e78'),
    'e2faf88362aa15abb0a61dee9f77a034af167f626e77e751a750c883412aa77f':
        ('google', '249d4647940f64e5dca2a7a8358fc2e9915b51ba591cb2a5dd3f4aa2a8098b21'),
}


# R10.49.21 keeps the stored schema intact. The .20 verifier is pinned
# separately so the .19 -> .20 pair remains verifiable by this installer.
_R104920_VERIFIER = 'e985a7a407fe38cd33ce14ba2709c96c9f40e16b5f65009b6aa642cf7e0adb75'
_OPENING_TRANSITION = 'first-course-r10.49.20-r10.49.21'
_OPENING_RELEASES = {
    'e390925757cd0b15b6b39cc602e7e0959b4066e2c037a72ac9f152d313c14efd':
        ('standard', 'cff0f278013af83e097ca953964d9f7fa18ff58be76d6b58693e254a05463e6e'),
    'd170cb04f9ac96256c2ff41a4641ab05df0c22099d21952b97a3c337c34f6bd4':
        ('google', '88749951c746dc75045cb232ef6f8fb5cc446bffe93e6d3881085a0c1c5d7601'),
}


# Course readiness reads existing roster and assignment state in schema 28.
# Keep the original .21 verifier valid for both adjacent transitions.
_R104921_VERIFIER = '2b0ab8c743a1f586fb95844a319a905838d9b64b45bb5daf7d0c2b79fcb85ef2'
_READINESS_TRANSITION = 'course-readiness-r10.49.21-r10.49.22'
_READINESS_RELEASES = {
    '80fd8fcd93eefab3e8d69db8579acb384177ea6747d5c8badf85916fa2e179ca':
        ('standard', '763e27c52f122793ca68ab261c3adeb3dd64e90638ab180129ac623dc125e519'),
    'd8e54b3787b8d427c3f23704e57a597c4195e9efa71a9affc91b9ac90427db79':
        ('google', '8e99c5019e4f9573b4aac4e3c250fd3fbbc7ce9f14f8d09c36133f3359e4d67c'),
}


# The handout checks change the application, not stored academic records.
# Retain the .22 verifier for both adjacent upgrades.
_R104922_VERIFIER = 'c2be276a254be9fa4a4148427fffbe74371e4af75e2d7c1003056ea3c109bc25'
_DELIVERY_TRANSITION = 'student-delivery-r10.49.22-r10.49.23'
_DELIVERY_RELEASES = {
    '229d7cf5e51e1e940c4a96e83c29ff27a3321e70c987e57893b2a378d6656704':
        ('standard', 'd2883b3f2efb0bf4a088ee6a913d6cfb1e161188c4abfa518918fc4c104c56ac'),
    '1b47e3825ae1b9809c5cbfe95818c1bf062ea21bc3c1624e4c5a648ec023a161':
        ('google', '2ea75693a1809d3db21d90aa96972a13262518506d0c0000a947d343a8c379a7'),
}


# Cohort follow-up uses the existing schema 28. Keep the .23 verifier
# pinned for both its incoming and outgoing transitions.
_R104923_VERIFIER = 'eef902a3bd880255afcae11248cf6b1ec265ebd6a21762b5333f0ff7d02d7c50'
_COHORT_TRANSITION = 'feedback-cohort-r10.49.23-r10.49.24'
_COHORT_RELEASES = {
    '46a68081bd24f1a68e7de41956086c2c7d08b044af248387eeb9b2c57975ec6d':
        ('standard', '1389bc403bf7a465a8903b41a99ce84d8838b1fc2bdecf7e14b4763ac95e6fce'),
    '91b385de07b8bd19f97cc7d273250e044c09382cd8b00b4f071e256347907f71':
        ('google', 'ca36ba04896aab83814d7fd6120c289c2e70e0c4c2e991a8167a8d4aa7d9ee9e'),
}


# The bulk studio uses the same v28 storage as the cohort release.
_R104924_VERIFIER = 'a1d0abc9de73a877daf02539397cb9522b1d7e18866e1f04d6ff0fb23c051d8c'
_BULK_TRANSITION = 'bulk-studio-r10.49.24-r10.49.25'
_BULK_RELEASES = {
    '2d3b590519450f18735f40b776819b41fcf1c11ffdb68ee7e0d3b1acd7cda8f5':
        ('standard', '3c5e6fb7c75a5fc3425060eaef3372a9aa1e72c782023cf7be6cca4ca80e2c27'),
    '620c1a155fa34f10ea61381bd62bb6c2cbb33084b21446704b2e5a1609a40e92':
        ('google', '7e85e261552d64a7e297edefede4d347a85a5945292ae0d62bd185c9f24dd7a2'),
}

# These three archives shipped with the .25 verifier. The offline maintenance
# kit checks the frozen binaries; it never modifies a candidate to recognize it.
_R104925_VERIFIER = '5b45aac55b998daec8bd7a0a411e2879e0c3ca2c278b7cca74bfcdfc1532605e'
_HANDOFF_RELEASES = {
    'd65761a4390908a75fe747c72df1c14a5c49fc77286f8ab6e6ef96e951a4ee0c':
        ('standard', '15499a6b8611bd59b3d7a1e2c7803937225ec77c92fdaf8c8701aeb9917a9d2f'),
    '5cc3984490b8094a230260dea59c0d0402078608e679d1206ddd87f70440efb7':
        ('google', '21844440049fbe54e987b87612e3932194b9cc7e2da1e51efde0a9a82ba0a5e2'),
}
_POINTS_RELEASES = {
    'c58a94967922068891fe6f5c6c91694a26d3319b516d99a0eb4801b00de594bd':
        ('standard', '1b832144bf436e5bda84c37df8243bf393a2767cfb63b645932bbe48e0a36baa'),
    '2ac2ab3222d9d9c84bab480e89665cd9447d496fbc06d3b26f0c973305555ccd':
        ('google', '3f6be368554f4fe811f7a17742a94444d7c63c65852e35145d3100e9bbed981b'),
}
_POINTS_FROM_BULK = 'points-r10.49.25-r10.49.27'
_POINTS_FROM_HANDOFF = 'points-r10.49.26-r10.49.27'

# .28 changes the submission UI only. It shares .27's server fingerprint,
# but has a distinct reviewed source manifest and must use this verifier.
_RECEIPT_TRANSITION = 'receipt-recovery-r10.49.27-r10.49.28'
_R104928_VERIFIER = 'aa1840f6cd96a70edb96eaf3e1856c94449af514a2a6148937e3f66251c46884'
_R104929_VERIFIER = '562d72241cd6e2eff18c0826589b0678f6af720a0a266ea1ee76b4445c3dd246'
_FEEDBACK_TRANSITION = 'feedback-r10.49.29-r10.49.30'
_FEEDBACK_RELEASES = {
    '1d24f6cd5fa4735796789388fda3dc7d7ea2a1e55400e82bab9bde32fbae4fa9': (
        'standard', 'a606aa297ba0d2e33ea3363861947b7e355985250f5f0367082007f7bc2ce5f9'),
    '74e42c7c2e241ed96a4237269c40c117a05ed25d33389e9d8b880c120cb9bc91': (
        'google', 'cdf25a061c9a3f901d75589e5b5ddfbdc4987efa1c714e015941c7f5273368d4'),
}
_PORTAL_TRANSITION = 'portal-r10.49.28-r10.49.29'
# The full source manifest (excluding this verifier) and the payload installed
# by pip must BOTH match. The portal and draft fixes do not change schema 28.
_PORTAL_RELEASES = {
    '18e29dc638bb252c1d0aaa70339b5e77fb707e4e40a973952d85e622187d85f7': (
        'standard', 'cc8a6c1800bfaddbd0c5c7b96b2c871af2cc23c0e58d5b778e65608a39490ea6'),
    'c61dcd49001bd8e6e65a33b027e41c2ed5e6f5f9fb8e2a8bae690c7404748c2d': (
        'google', 'e36b1d61411d7fbce8fb98c8b57bce2a7416e98f15a52ec666a217d964e63f37'),
}
_RECEIPT_RELEASES = {
    'c58a94967922068891fe6f5c6c91694a26d3319b516d99a0eb4801b00de594bd':
        'b29774bd9b2c1646bf9a53e19c46bb35c4d61e6b11688fc3df65b9bd1fcb50fa',
    '2ac2ab3222d9d9c84bab480e89665cd9447d496fbc06d3b26f0c973305555ccd':
        'f98ac903d0479904b210a57ad5b1e9c2a60697a76c12880103fcb222cb64fa22',
}


def _guidance_edition(source, payload, *, dashboard=False):
    try:
        digest = _fingerprint(payload)
        if digest in _FEEDBACK_RELEASES:
            edition, pin = _FEEDBACK_RELEASES[digest]
            version = 28
        elif digest in _PORTAL_RELEASES:
            edition, pin = _PORTAL_RELEASES[digest]
            version = 28
        elif digest in _POINTS_RELEASES:
            edition, pin = _POINTS_RELEASES[digest]
            version = 28
        elif digest in _HANDOFF_RELEASES:
            edition, pin = _HANDOFF_RELEASES[digest]
            version = 28
        elif digest in _BULK_RELEASES:
            edition, pin = _BULK_RELEASES[digest]
            version = 28
        elif digest in _COHORT_RELEASES:
            edition, pin = _COHORT_RELEASES[digest]
            version = 28
        elif digest in _DELIVERY_RELEASES:
            edition, pin = _DELIVERY_RELEASES[digest]
            version = 28
        elif digest in _READINESS_RELEASES:
            edition, pin = _READINESS_RELEASES[digest]
            version = 28
        elif digest in _OPENING_RELEASES:
            edition, pin = _OPENING_RELEASES[digest]
            version = 28
        elif digest in _LEARNER_RELEASES:
            edition, pin = _LEARNER_RELEASES[digest]
            version = 28
        elif digest in _WEB_VENDOR_RELEASES:
            edition, pin = _WEB_VENDOR_RELEASES[digest]
            version = 28
        elif digest in _MAINTENANCE_RELEASES:
            edition, pin = _MAINTENANCE_RELEASES[digest]
            version = 28
        elif digest in _FOLLOWUP_RELEASES:
            edition, pin = _FOLLOWUP_RELEASES[digest]
            version = 28
        elif digest in _BATCH_RELEASES:
            edition, pin = _BATCH_RELEASES[digest]
            version = 28
        elif dashboard and digest in _DASHBOARD_RELEASES:
            edition, pin = _DASHBOARD_RELEASES[digest]
            version = 28
        else:
            edition, version, pin = _GUIDANCE_RELEASES[digest]
        root = source.resolve(strict=True)
        files = json.loads(_file(root, '.autograde-source-manifest.json').read_bytes())
        manifest = _fingerprint(files)
        seat = guided = receipt = False
        if version == 28:
            verifier = 'scripts/deploy/upgrade_compatibility.py'
            claimed = files.pop(verifier)
            expected = (_R104912_VERIFIER if dashboard and digest in _GUIDANCE_RELEASES
                        else _sha(Path(__file__).resolve(strict=True).read_bytes()))
            if digest in _PORTAL_RELEASES:
                expected = _R104929_VERIFIER
            if digest in _BATCH_RELEASES:
                expected = _R104915_VERIFIER
            if digest in _MAINTENANCE_RELEASES:
                expected = _R104918_VERIFIER
            if digest in _WEB_VENDOR_RELEASES:
                expected = _R104919_VERIFIER
            if digest in _LEARNER_RELEASES:
                expected = _R104920_VERIFIER
            if digest in _OPENING_RELEASES:
                expected = _R104921_VERIFIER
            if digest in _READINESS_RELEASES:
                expected = _R104922_VERIFIER
            if digest in _DELIVERY_RELEASES:
                expected = _R104923_VERIFIER
            if digest in _COHORT_RELEASES:
                expected = _R104924_VERIFIER
            if digest in _POINTS_RELEASES and _fingerprint(files) == _RECEIPT_RELEASES.get(digest):
                receipt = True
                expected = _R104928_VERIFIER
                pin = _RECEIPT_RELEASES[digest]
            elif digest in _BULK_RELEASES or digest in _HANDOFF_RELEASES or digest in _POINTS_RELEASES:
                expected = _R104925_VERIFIER
            if digest in _FOLLOWUP_RELEASES:
                guided = _fingerprint(files) == _GUIDED_RELEASES.get(digest)
                if guided:
                    pin = _GUIDED_RELEASES[digest]
                    expected = _R104917_VERIFIER
                else:
                    expected = _R104916_VERIFIER
            if dashboard and digest in _SEAT_RELEASES:
                seat = _fingerprint(files) == _SEAT_RELEASES[digest]
                if seat:
                    pin = _SEAT_RELEASES[digest]
                    expected = _R104914_VERIFIER
                else:
                    expected = _R104913_VERIFIER
            if claimed != expected or _sha(_file(root, verifier).read_bytes()) != expected:
                raise ValueError
        if (_fingerprint(files) == pin and (_GUIDANCE_SCHEMA in payload) == (version == 28)
                and all(_sha(_file(root, name).read_bytes()) == value for name, value in files.items())):
            return edition, version, seat, guided, receipt, manifest
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError):
        pass
    if dashboard:
        raise ValueError('스키마 28 전환에는 검증한 R10.49.12~R10.49.30 설치본의 원본 파일이 필요합니다.')
    raise ValueError('스키마 28 전환에는 검증한 R10.49.11과 R10.49.12 설치본의 원본 파일이 필요합니다.')


def _guidance_compatibility(source, old, target, new, operation):
    start, end = _fingerprint(old), _fingerprint(new)
    feedback = start in _FEEDBACK_RELEASES or end in _FEEDBACK_RELEASES
    portal = start in _PORTAL_RELEASES or end in _PORTAL_RELEASES
    points = any(key in _HANDOFF_RELEASES or key in _POINTS_RELEASES for key in (start, end))
    bulk = start in _BULK_RELEASES or end in _BULK_RELEASES
    cohort = start in _COHORT_RELEASES or end in _COHORT_RELEASES
    delivery = start in _DELIVERY_RELEASES or end in _DELIVERY_RELEASES
    readiness = start in _READINESS_RELEASES or end in _READINESS_RELEASES
    opening = start in _OPENING_RELEASES or end in _OPENING_RELEASES
    learner = start in _LEARNER_RELEASES or end in _LEARNER_RELEASES
    vendor = start in _WEB_VENDOR_RELEASES or end in _WEB_VENDOR_RELEASES
    maintenance = start in _MAINTENANCE_RELEASES or end in _MAINTENANCE_RELEASES
    followup = start in _FOLLOWUP_RELEASES or end in _FOLLOWUP_RELEASES
    batch = start in _BATCH_RELEASES or end in _BATCH_RELEASES
    later_step = feedback or portal or points or bulk or cohort or delivery or readiness or opening or learner or vendor or maintenance or followup or batch
    dashboard = later_step or start in _DASHBOARD_RELEASES or end in _DASHBOARD_RELEASES
    before, prior, was_seat, was_guided, was_receipt, current_pin = _guidance_edition(source, old, dashboard=dashboard)
    edition, version, seat, guided, receipt, target_pin = _guidance_edition(target, new, dashboard=dashboard)
    if before != edition:
        raise ValueError('표준판과 Google 선택판 사이에는 전환할 수 없습니다. 기존과 같은 판을 선택하세요.')
    if later_step:
        if feedback:
            allowed = end in _FEEDBACK_RELEASES and (start in _PORTAL_RELEASES or start == end)
            transition = _FEEDBACK_TRANSITION
            path = 'R10.49.29에서 같은 판의 R10.49.30'
        elif portal:
            # .27 and .28 have the same wheel. Only .28 passed the previous
            # portal upgrade, so comparing the server digest is insufficient.
            allowed = end in _PORTAL_RELEASES and (was_receipt or start == end)
            transition = _PORTAL_TRANSITION
            path = 'R10.49.28에서 같은 판의 R10.49.29'
        elif receipt or was_receipt:
            allowed = receipt and start == end
            transition = _RECEIPT_TRANSITION
            path = 'R10.49.27에서 같은 판의 R10.49.28'
        elif points:
            allowed = end in _POINTS_RELEASES and (start == end or start in _BULK_RELEASES or start in _HANDOFF_RELEASES)
            transition = _POINTS_FROM_BULK if start in _BULK_RELEASES else _POINTS_FROM_HANDOFF
            path = 'R10.49.25 또는 R10.49.26에서 같은 판의 R10.49.27'
        elif bulk:
            allowed = end in _BULK_RELEASES and (start == end or start in _COHORT_RELEASES)
            transition = _BULK_TRANSITION
            path = 'R10.49.24에서 같은 판의 R10.49.25'
        elif cohort:
            allowed = end in _COHORT_RELEASES and (start == end or start in _DELIVERY_RELEASES)
            transition = _COHORT_TRANSITION
            path = 'R10.49.23에서 같은 판의 R10.49.24'
        elif delivery:
            allowed = end in _DELIVERY_RELEASES and (start == end or start in _READINESS_RELEASES)
            transition = _DELIVERY_TRANSITION
            path = 'R10.49.22에서 같은 판의 R10.49.23'
        elif readiness:
            allowed = end in _READINESS_RELEASES and (start == end or start in _OPENING_RELEASES)
            transition = _READINESS_TRANSITION
            path = 'R10.49.21에서 같은 판의 R10.49.22'
        elif opening:
            allowed = end in _OPENING_RELEASES and (start == end or start in _LEARNER_RELEASES)
            transition = _OPENING_TRANSITION
            path = 'R10.49.20에서 같은 판의 R10.49.21'
        elif learner:
            allowed = end in _LEARNER_RELEASES and (start == end or start in _WEB_VENDOR_RELEASES)
            transition = _LEARNER_TRANSITION
            path = 'R10.49.19에서 같은 판의 R10.49.20'
        elif vendor:
            allowed = end in _WEB_VENDOR_RELEASES and (start == end or start in _MAINTENANCE_RELEASES)
            transition = _WEB_VENDOR_TRANSITION
            path = 'R10.49.18에서 같은 판의 R10.49.19'
        elif maintenance:
            allowed = end in _MAINTENANCE_RELEASES and (start == end or was_guided)
            transition = _MAINTENANCE_TRANSITION
            path = 'R10.49.17에서 같은 판의 R10.49.18'
        elif guided or was_guided:
            allowed = guided and start == end
            transition = _GUIDED_TRANSITION
            path = 'R10.49.16에서 같은 판의 R10.49.17'
        elif followup:
            allowed = end in _FOLLOWUP_RELEASES and (start == end or start in _BATCH_RELEASES)
            transition = _FOLLOWUP_TRANSITION
            path = 'R10.49.15에서 같은 판의 R10.49.16'
        else:
            allowed = end in _BATCH_RELEASES and (start == end or was_seat)
            transition = _BATCH_TRANSITION
            path = 'R10.49.14에서 같은 판의 R10.49.15'
        if operation not in ('upgrade', 'upgrade-plan') or prior != 28 or version != 28 or not allowed:
            raise ValueError(f'이전 버전 복귀 불가 · {path}로만 전환할 수 있습니다.')
        result = dict(_FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                      migration_required=False, rollback_supported=False, storage_sha256=start)
        if current_pin != target_pin:
            result.update(reviewed_transition=transition, target_sha256=end,
                          source_manifest_sha256=current_pin, target_manifest_sha256=target_pin)
        return result
    if was_seat or seat:
        if (operation not in ('upgrade', 'upgrade-plan') or not seat or start != end
                or prior != 28 or version != 28 or start not in _DASHBOARD_RELEASES):
            raise ValueError('이전 버전 복귀 불가 · R10.49.13에서 같은 판의 R10.49.14로만 전환할 수 있습니다.')
        result = dict(_FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                      migration_required=False, rollback_supported=False, storage_sha256=start)
        if not was_seat:
            result.update(reviewed_transition=_SEAT_TRANSITION, target_sha256=end,
                          source_manifest_sha256=current_pin, target_manifest_sha256=target_pin)
        return result
    if dashboard:
        if prior != 28:
            raise ValueError('먼저 같은 판의 R10.49.12 갱신 도구로 전환하고 최초 기동과 스키마 28 이전을 확인하세요.')
        if (operation not in ('upgrade', 'upgrade-plan') or end not in _DASHBOARD_RELEASES
                or (start != end and start in _DASHBOARD_RELEASES)):
            raise ValueError('이전 버전 복귀 불가 · R10.49.12에서 같은 판의 R10.49.13으로만 전환할 수 있습니다.')
        result = dict(_FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                      migration_required=False, rollback_supported=False, storage_sha256=start)
        if start != end:
            result.update(reviewed_transition=_DASHBOARD_TRANSITION, target_sha256=end)
        return result
    if operation not in ('upgrade', 'upgrade-plan') or version != 28 or (prior == 28 and new != old):
        raise ValueError('이전 버전 복귀 불가 · ' + _GUIDANCE_NOTICE)
    result = dict(_FORMATS, platform_schema=28, source_platform_schema=prior, edition=edition,
                  migration_required=prior == 27, rollback_supported=False, storage_sha256=_fingerprint(old))
    if prior == 27:
        result.update(reviewed_transition=_GUIDANCE_TRANSITION, target_sha256=_fingerprint(new),
                      migration_time='first-start', migration_notice=_GUIDANCE_NOTICE)
    return result


def check_compatibility(current_source: Path, candidate_source: Path, operation='upgrade') -> dict:
    """Return release format evidence, not a claim about actual school DB contents."""
    try:
        old, new = _inspect(current_source), _inspect(candidate_source)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error):
        raise ValueError('두 설치본과 서버 wheel의 무결성을 확인하세요.') from None
    if _GUIDANCE_SCHEMA in old or _GUIDANCE_SCHEMA in new:
        return _guidance_compatibility(current_source, old, candidate_source, new, operation)
    fingerprints = frozenset((_fingerprint(old), _fingerprint(new)))
    case_edition = None
    lesson = None
    if fingerprints & _LESSON_RELEASES.keys():
        if not fingerprints.issubset(_LESSON_RELEASES):
            raise ValueError('R10.49.7 갱신은 같은 판의 R10.49.6 원본에서만 지원합니다. '
                             'R10.49.3은 예약 과제 공개 정책이 달라 직접 전환할 수 없습니다.')
        case_edition, prior = _lesson_release(current_source, old)
        edition, target = _lesson_release(candidate_source, new)
        if edition != case_edition:
            raise ValueError('표준판과 Google 선택판 사이에는 전환할 수 없습니다. 기존과 같은 판을 선택하세요.')
        if old != new:
            if {prior, target} != {6, 7}:
                raise ValueError('검증되지 않은 R10.49 버전 조합입니다.')
            if target < prior and operation not in ('rollback-plan', 'rollback'):
                raise ValueError('이전 버전 복귀는 보관한 설치본으로 rollback-plan 및 rollback을 사용하세요.')
            if target > prior and operation not in ('upgrade-plan', 'upgrade'):
                raise ValueError('새 버전은 원본 설치본으로 upgrade-plan 및 upgrade를 사용하세요.')
            lesson = 'python-live-room-r10.49.6-r10.49.7'
    elif fingerprints & _CASE_RELEASES.keys():
        if not fingerprints.issubset(_CASE_RELEASES):
            raise ValueError('R10.49.2와 R10.49.3의 같은 판끼리만 갱신·복귀를 시험할 수 있습니다.')
        case_edition = _case_edition(current_source, old)
        if case_edition != _case_edition(candidate_source, new):
            raise ValueError('표준판과 Google 선택판 사이에는 전환할 수 없습니다. 기존과 같은 판을 선택하세요.')
    transition = {_PREVIEW_PAIR: 'python-preview-r5-r8.1',
                  _PUBLIC_CHECK_PAIR: 'public-tls-r8.2-r8.3',
                  _RESTORE_REVIEW_PAIR: 'restore-review-r8.3-r8.4',
                  _CLASSROOM_PROXY_PAIR: 'classroom-proxy-r8.4-r8.5',
                  _TEACHING_PAIR: 'instructor-teaching-r8.5-r8.6',
                  _CLASSROOM_START_PAIR: 'classroom-start-r8.6-r8.9',
                  _INSTRUCTOR_PRACTICE_PAIR: 'instructor-practice-r8.9-r9.0',
                  _CASE_COMPARISON_PAIR: 'case-comparison-r9.0-r9.1',
                  _GRADING_PROGRESS_PAIR: 'grading-progress-r9.1-r9.2',
                  _WORKSHOP_CATALOG_PAIR: 'workshop-catalog-r9.2-r9.3',
                  _RECEIPT_FEEDBACK_PAIR: 'receipt-feedback-r9.3-r9.5',
                  _PYTHON_FIRST_CASE_PAIR: 'python-first-case-r9.5-r9.6',
                  _RESULTS_SCOPE_PAIR: 'results-scope-r9.6-r9.8',
                  _PORTAL_PRACTICE_PAIR: 'python-portal-practice-r9.8-r10.4',
                  _PYTHON_PRECHECK_PAIR: 'python-precheck-r10.4-r10.8',
                  _PYTHON_TABLE_PAIR: 'python-table-r10.8-r10.10',
                  _RECOVERY_PUBLICATIONS_PAIR: 'restore-publications-r10.10-r10.11',
                  _ASSIGNMENT_TRANSFER_PAIR: 'assignment-transfer-r10.11-r10.13',
                  _SEMESTER_PAIR: 'python-semester-r10.13-r10.21',
                  _SEMESTER_BATCH_PAIR: 'python-semester-r10.13-r10.22',
                  _SEMESTER_PLANNING_PAIR: 'semester-planning-r10.21-r10.22',
                  _OPENING_PAIR: 'semester-opening-r10.22-r10.23',
                  _STUDENT_FEEDBACK_PAIR: 'student-feedback-r10.23-r10.27',
                  _PYTHON_WEB_PAIR: 'python-web-r10.27-r10.30',
                  _WEB_CLASS_PAIR: 'web-class-r10.30-r10.31',
                  _BROWSER_HANDOFF_PAIR: 'browser-handoff-r10.32-r10.33',
                  _BROWSER_SETUP_PAIR: 'browser-setup-r10.33-r10.34',
                  _FACULTY_PAIR: 'faculty-editor-r10.34-r10.35',
                  _DRAFT_PAIR: 'faculty-draft-r10.35-r10.36',
                  _DRAIN_PAIR: 'portal-drain-r10.36-r10.37',
                  _STUDIO_PAIR: 'faculty-studio-r10.37-r10.38',
                  _SEMESTER_CHECK_PAIR: 'semester-check-r10.38-r10.39',
                  _RECEIPT_RECOVERY_PAIR: 'receipt-recovery-r10.39-r10.40',
                  _RESUME_PRACTICE_PAIR: 'resume-practice-r10.40-r10.41',
                  _CAFE_PAIR: 'cafe-review-r10.41-r10.42',
                  _TRANSFER_PAIR: 'python-term-import-r10.42-r10.43',
                  _SCHEDULE_PAIR: 'term-schedule-r10.43-r10.44',
                  _GUIDANCE_PAIR: 'practice-guidance-r10.45-r10.46',
                  _GRADE_CONTINUITY_PAIR: 'grade-continuity-r10.46-r10.47',
                  _GRADING_BUDGET_PAIR: 'grading-budget-r10.47-r10.48'}.get(fingerprints)
    if lesson:
        transition = lesson
    elif case_edition and old != new:
        if (_CASE_REVIEW in old) == (_CASE_REVIEW in new):
            raise ValueError('Python 출제 점검 도구가 포함된 버전을 확인하세요.')
        transition = _CASE_TRANSITION
    if fingerprints in (_DRAFT_PAIR, _DRAIN_PAIR, _STUDIO_PAIR, _SEMESTER_CHECK_PAIR,
                        _RECEIPT_RECOVERY_PAIR, _RESUME_PRACTICE_PAIR, _CAFE_PAIR, _TRANSFER_PAIR, _SCHEDULE_PAIR,
                        _GUIDANCE_PAIR, _GRADE_CONTINUITY_PAIR, _GRADING_BUDGET_PAIR):
        for root, payload in ((current_source, old), (candidate_source, new)):
            index = 0 if _fingerprint(payload) == _R1035_SERVER else 1
            expected = {name: pins[index] for name, pins in _DRAFT_UI.items()}
            expected['practicePackage.ts'] = _COURSE_DECODER
            if fingerprints == _GRADING_BUDGET_PAIR:
                expected = _R1047_UI
            elif fingerprints == _GRADE_CONTINUITY_PAIR:
                expected = _R1047_UI if _fingerprint(payload) == _R1047_SERVER else _R1046_UI
            elif fingerprints == _GUIDANCE_PAIR:
                expected = _R1046_UI if _fingerprint(payload) == _R1046_SERVER else _R1045_UI
            elif fingerprints == _RECEIPT_RECOVERY_PAIR:
                side = 1 if _fingerprint(payload) == _R1040_SERVER else 0
                expected.update({name: pins[side] for name, pins in _RECEIPT_UI.items()})
            elif fingerprints in (_RESUME_PRACTICE_PAIR, _CAFE_PAIR, _TRANSFER_PAIR, _SCHEDULE_PAIR):
                side = 1 if fingerprints != _RESUME_PRACTICE_PAIR or _fingerprint(payload) == _R1041_SERVER else 0
                expected.update({name: pins[1] for name, pins in _RECEIPT_UI.items()})
                expected.update({name: pins[side] for name, pins in _RESUME_UI.items()})
            try:
                matches = all(_sha(_file(root.absolute(), 'web/src/features/student/' + name).read_bytes()) == pin
                              for name, pin in expected.items())
            except (OSError, RuntimeError, ValueError):
                matches = False
            if not matches:
                if fingerprints == _GRADE_CONTINUITY_PAIR:
                    raise ValueError('R10.46과 R10.47의 학생 포털 버전이 일치하지 않습니다. '
                                     '각 설치본에 포함된 서버와 학생 포털 파일을 함께 사용하세요.')
                if fingerprints == _GUIDANCE_PAIR:
                    raise ValueError('R10.45와 R10.46의 학생 포털 버전이 일치하지 않습니다. '
                                     'R10.44 사용자는 먼저 R10.45로 갱신하세요.')
                raise ValueError('교수자 작업본 업데이트에 필요한 학생 포털 버전이 일치하지 않습니다.')
    if fingerprints == _FACULTY_PAIR:
        updated = current_source if _fingerprint(old) == _R1035_SERVER else candidate_source
        try:
            decoder = _file(updated.absolute(), 'web/src/features/student/practicePackage.ts')
            matches = _sha(decoder.read_bytes()) == _COURSE_DECODER
        except (OSError, RuntimeError, ValueError):
            matches = False
        if not matches:
            raise ValueError('R10.35 서버의 실습 ZIP과 학생 포털 버전이 일치하지 않습니다.')
    if old != new and transition is None:
        changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
        raise ValueError('서버 코드·저장 형식·의존성 또는 설정이 변경되었습니다. '
                         '별도 이전·복원 검증이 필요합니다. 변경 파일 ' + ', '.join(changed[:3]))
    if fingerprints == _BROWSER_HANDOFF_PAIR:
        previous = (current_source if _fingerprint(old) == _R1031_SERVER else candidate_source).absolute()
        try:
            matches = all(_sha(_file(previous, path).read_bytes()) == pin for path, pin in _R1032_BROWSER.items())
        except (OSError, ValueError, RuntimeError):
            matches = False
        if not matches:
            raise ValueError('R10.33 전환에는 R10.32의 브라우저 실습 화면이 필요합니다. '
                             'R10.31을 사용 중이면 먼저 R10.32로 갱신하세요.')
    for payload in (old, new):
        declarations = {key: payload.get(key) for key in _DECLARATIONS}
        if _fingerprint(declarations) not in (_R4_DECLARATIONS, _R84_DECLARATIONS, _R89_DECLARATIONS,
                                             _R95_DECLARATIONS, _R1023_DECLARATIONS, _R1027_DECLARATIONS,
                                             _R1030_DECLARATIONS, _REVIEW_DECLARATIONS, _R1049_DECLARATIONS):
            raise ValueError('검증된 기관 설치본의 저장 형식 선언과 일치하지 않습니다.')
    evidence = {**_FORMATS, 'migration_required': False, 'storage_sha256': _fingerprint(old)}
    if old != new:
        evidence.update(reviewed_transition=transition, target_sha256=_fingerprint(new))
    if case_edition:
        evidence['edition'] = case_edition
        if transition == _CASE_TRANSITION and _CASE_REVIEW not in new:
            evidence['semester_rollback_notice'] = (
                'R10.49.2에서는 입력 충돌·소수 배점 검증과 학기 정산 배점 차이 안내가 제한됩니다. '
                '기존 제출과 점수는 유지됩니다. 복귀 후 새 과제 공개와 성적 정산 전에 '
                '중복 입력, 오답 기대 점수와 제출 당시 만점을 직접 대조하세요.')
    if fingerprints in (_CLASSROOM_PROXY_PAIR, _CLASSROOM_START_PAIR, _WEB_CLASS_PAIR, _SEMESTER_CHECK_PAIR, _TRANSFER_PAIR):
        evidence.update(proxy_policy='manual-review-required')
    if fingerprints == _SCHEDULE_PAIR and _fingerprint(new) == _R1043_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.43에서는 학기 ZIP을 가져올 때 주간 일정을 설정할 수 없습니다. '
            '이미 저장한 수령 시작과 마감은 각 과제에서 확인하고 수정할 수 있습니다.')
    if fingerprints == _TRANSFER_PAIR and _fingerprint(new) == _R1042_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.42에서는 Python 학기 ZIP 가져오기와 저장 확인 화면을 사용할 수 없습니다. '
            '기존 초안과 가져온 과제는 과제 관리에서 열 수 있습니다.')
    if fingerprints == _SEMESTER_CHECK_PAIR and _fingerprint(new) == _R1038_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.38로 복귀하면 정산 대조 도구와 파일별 검증값이 제공되지 않습니다. '
            '학기 제출물은 500건씩 나눠 받고 Nginx의 정산 다운로드 경로를 확인하세요.')
    if fingerprints == _PYTHON_FIRST_CASE_PAIR and _fingerprint(new) == _R95_SERVER:
        evidence.update(requires_legacy_recipe_check=True)
    if fingerprints == _GRADING_BUDGET_PAIR and _fingerprint(new) == _R1047_SERVER:
        evidence.update(requires_r1047_recipe_check=True)
        evidence['student_rollback_notice'] = (
            'R10.47에서는 서버의 전체 채점 시간이 부족할 때 일부 항목이 감점될 수 있습니다. '
            '기존 점수는 유지됩니다. 복귀 후 중단된 채점은 한 건씩 복구하세요.')
    if fingerprints == _GRADE_CONTINUITY_PAIR and _fingerprint(new) == _R1046_SERVER:
        evidence['student_rollback_notice'] = (
            '학생에게 작업 중인 과제별 코드를 따로 저장하도록 안내하세요. R10.46에서는 로그인 연장 시 '
            '현재 과제 외의 초안이 사라질 수 있습니다. 기존 점수는 유지됩니다. 복귀 후 새로 채점할 때 '
            '긴 피드백으로 일부 평가 항목이 누락될 수 있으니 학생별 결과와 수업 통계를 대조하세요.')
    if fingerprints == _PYTHON_WEB_PAIR and _fingerprint(new) == _R1027_SERVER:
        evidence['student_rollback_notice'] = (
            'R10.27·R10.28에서는 웹 공식 제출이 중단됩니다. 제출 기록과 점수는 유지됩니다. '
            '복귀 전에 웹 제출 허용을 끄고 학생에게 IDE 제출을 안내하세요. '
            '허용 상태를 유지하면 재업데이트할 때 같은 과제의 웹 제출이 다시 열릴 수 있습니다.')
    if fingerprints == _STUDENT_FEEDBACK_PAIR and _fingerprint(new) == _R1023_SERVER:
        evidence.update(requires_feedback_check=True, student_rollback_notice=(
            'R10.23에서는 학생 웹의 버전별 채점 상세와 직전 점수 대비 증감이 사라집니다. '
            '제출 기록은 유지됩니다. 기존 점수와 공개 범위를 확인하고 상세 결과는 IDE에서 확인하세요.'))
    if fingerprints in (_SEMESTER_PAIR, _SEMESTER_BATCH_PAIR) and _fingerprint(new) == _R1013_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.13에서는 학기 일정표 대신 과제 관리에서 개별 일정을 확인하세요. '
            '이미 공개한 수령 예정 과제는 정산 범위에서 직접 제외한 뒤 성적표와 제출물을 받으세요.')
    if fingerprints == _CAFE_PAIR and _fingerprint(new) == _R1041_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.41로 복귀하면 캠퍼스 카페 초안 만들기와 제출 간 평가 항목 비교가 사라집니다. '
            '기존 초안은 과제 관리에서, 점수와 코드는 개별 제출에서 확인하세요.')
    if fingerprints == _OPENING_PAIR and _fingerprint(new) == _R1022_SERVER:
        evidence['semester_rollback_notice'] = (
            'R10.22로 복귀하면 수령 예정 과제가 미제출 집계에 포함될 수 있습니다. '
            '현재 수업의 성적과 제출물은 학기 과제 정산에서 확인하세요.')
    return evidence
