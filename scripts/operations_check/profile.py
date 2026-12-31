"""Release selection for the standalone checker only. Never change updater permissions."""
from types import SimpleNamespace

from scripts.grading_check import events, installation, report
from scripts.operations_check.guidance import PHASES
from scripts.portal_update import classwork_release as prior

RELEASE = "e27cbae6b2823a8b7250ffa010e7726a0f7cca09"
INSTALLERS = {
    **prior.INSTALLERS,
    ("standard", 3): "23843d5a51d6d2d2da0275287da89a7b17ffbac95cf64fa5bc3893ce18d13623",
    ("google", 3): "2a83eec19055b461d33f509703a6a707d886f53d7d4e08740beb190e5150771f",
}
COMMITS = {**prior.COMMITS, 3: RELEASE}
RELEASES = {
    **prior.RELEASES,
    "537e37e00545633a6bf5b028108732b7bccb785bfe6523a5fd24cd371e5efb6e": ("standard", 3),
    "9e11a090a9e7081f3361c76c4aa0e24e8cca6b12b6e842321140971778548593": ("google", 3),
}
MODULES = (*installation._MODULES, "platform_grader", "platform_runner_image")
BASE_PHASES = events._PHASES
BASE_HINTS = dict(report._EVENTS)


def activate():
    """Register the v2 output vocabulary once in the private PYZ interpreter."""
    installation.releases = SimpleNamespace(COMMITS=COMMITS, RELEASES=RELEASES)
    installation._MODULES = MODULES
    report._VERSIONS = tuple(commit[:12] for commit in COMMITS.values())
    events._PHASES = (*BASE_PHASES, *PHASES)
    report._EVENTS = {**{name: BASE_HINTS[name] for name in BASE_PHASES}, **PHASES,
                      "unknown": BASE_HINTS["unknown"], "ambiguous": BASE_HINTS["ambiguous"]}
