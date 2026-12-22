"""Language scope for new instructor materials, independent of old submissions."""


def authoring_languages(runtime, selected=None):
    allowed = (("c", "cpp"), ("python",), ("c", "cpp", "python"))
    if selected is None:
        return allowed[0] if runtime == "pilot-local" else allowed[2]
    if not isinstance(selected, (list, tuple)) or tuple(selected) not in allowed:
        raise ValueError("instructor_assignment_languages must be python, c+cpp, or c+cpp+python")
    languages = tuple(selected)
    if "python" in languages and runtime not in ("docker", "podman"):
        raise ValueError("Python in instructor_assignment_languages requires Docker or Podman grading")
    return languages
