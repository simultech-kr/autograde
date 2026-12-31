"""Offline installer with the matching Python grader for a single institutional test host."""

# Bind the guide, selector, QA tools and handout to reviewed classroom versions.
RELEASES = (55, 56, 57, 58, 59)
# The server and installer can be checked before full classroom VM evidence exists.
BUILD_RELEASES = (*RELEASES, 60)


def mac_reference_folder(number: int) -> str:
    """Location of the independently reviewed server-only Mac install summaries."""
    if type(number) is not int or number not in BUILD_RELEASES:
        raise ValueError("Unknown classroom release")
    return {58: "ops-mac58", 59: "refresh-mac59", 60: "field-mac60"}.get(number, f"portal{number}")
