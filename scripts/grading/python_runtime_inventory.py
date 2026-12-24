"""Read the Python grading image as data and collect its installed notices.

Scope: a pinned OCI Python 3.12 slim Bookworm child, not an arbitrary overlay
filesystem. We never mount the image, extract a tree or resolve links on disk.
"""
from __future__ import annotations

from hashlib import sha256
import io
import json
from pathlib import Path
import re
import tarfile
import tempfile
import zlib


MIB = 1 << 20
MAX_ARCHIVE = 128 * MIB
MAX_LAYER = 160 * MIB
MAX_TOTAL = 256 * MIB
MAX_NOTICE = MIB
HEX = re.compile(r"[0-9a-f]{64}")
PACKAGE = re.compile(r"[a-z0-9][a-z0-9+.-]{0,127}")
VERSION = re.compile(r"[0-9a-zA-Z][a-zA-Z0-9.+:~_-]{0,126}")
OCI = "application/vnd.oci.image."
STATUS = "var/lib/dpkg/status"
DOC = "usr/share/doc/"
COMMON = "usr/share/common-licenses/"
PYTHON = "usr/local/lib/python3.12/"
SITE = PYTHON + "site-packages/"
PIP = re.compile(re.escape(SITE) + r"pip-([0-9.]{1,32})\.dist-info/(METADATA|LICENSE\.txt)")
VENDOR = SITE + "pip/_vendor/vendor.txt"
DOC_ALIAS = {"libstdc++6": "gcc-12-base", "libgcc-s1": "gcc-12-base", "libncursesw6": "libtinfo6"}
COMMON_ALIAS = {"GPL": "GPL-3", "LGPL": "LGPL-3", "GFDL": "GFDL-1.3"}


def _require(valid, reason="Unexpected Python OCI image layout"):
    if not valid:
        raise ValueError(reason)


def _unique(pairs):
    value = dict(pairs)
    _require(len(value) == len(pairs), "Duplicate OCI descriptor field")
    return value


def _json(data):
    _require(len(data) <= MIB)
    return json.loads(data.decode("utf-8"), object_pairs_hook=_unique)


def _members(archive, limit):
    seen = set()
    for item in archive:
        name = item.name
        _require(name and len(name) <= 512 and name not in seen and len(seen) < limit)
        _require(not re.search(r"[\x00-\x1f\\\x7f]", name) and
                 (name == "." and item.isdir() or
                  all(segment not in ("", ".", "..") and not segment.startswith(".wh.")
                      for segment in name.split("/"))), "Unsafe path or unsupported whiteout")
        _require(0 <= item.size <= MAX_LAYER and item.sparse is None and
                 set(item.pax_headers) <= {"path", "linkpath", "mtime", "atime", "ctime"},
                 "Unsupported overlay or extended header")
        seen.add(name)
        yield item
    # The tar iterator stops at the first empty block. Reject hidden second archives.
    archive.fileobj.seek(archive.offset)
    padding = archive.fileobj.read(MIB + 1)
    _require(1024 <= len(padding) <= MIB and not any(padding), "Invalid TAR ending")


def _read_oci(image, archive_sha256, manifest_sha256, arch):
    _require(arch in ("arm64", "amd64") and HEX.fullmatch(archive_sha256) and HEX.fullmatch(manifest_sha256))
    _require(not image.is_symlink() and image.is_file() and 0 < image.stat().st_size <= MAX_ARCHIVE)
    with image.open("rb") as stream:
        raw = stream.read(MAX_ARCHIVE + 1)
    _require(len(raw) <= MAX_ARCHIVE and sha256(raw).hexdigest() == archive_sha256, "Archive SHA-256 mismatch")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tar:
        for m in _members(tar, 256):
            if m.isdir() and m.name in ("blobs", "blobs/sha256"):
                continue
            _require(m.isfile() and (m.name in ("oci-layout", "index.json", "manifest.json")
                     or re.fullmatch(r"blobs/sha256/[0-9a-f]{64}", m.name)))
            data = tar.extractfile(m).read()
            if m.name.startswith("blobs/"):
                _require(sha256(data).hexdigest() == m.name.split("/")[-1], "OCI blob SHA-256 mismatch")
            files[m.name] = data

    def blob(desc, media):
        _require(desc["mediaType"] == OCI + media and re.fullmatch(r"sha256:[0-9a-f]{64}", desc["digest"]))
        contents = files["blobs/" + desc["digest"].replace(":", "/")]
        _require(type(desc["size"]) is int and desc["size"] == len(contents), "OCI descriptor size mismatch")
        return contents

    _require(_json(files["oci-layout"]) == {"imageLayoutVersion": "1.0.0"})
    index = _json(files["index.json"])
    _require(index["schemaVersion"] == 2 and isinstance(index["manifests"], list))
    selected = [d for d in index["manifests"] if d["digest"] == "sha256:" + manifest_sha256]
    _require(len(selected) == 1, "Expected a unique pinned child manifest")
    desc = selected[0]
    if "platform" in desc:
        _require(desc["platform"]["architecture"] == arch and desc["platform"]["os"] == "linux")
    manifest = _json(blob(desc, "manifest.v1+json"))
    _require(manifest["schemaVersion"] == 2 and manifest["mediaType"] == desc["mediaType"])
    config = _json(blob(manifest["config"], "config.v1+json"))
    _require(config["architecture"] == arch and config["os"] == "linux", "Runtime platform mismatch")
    layers = manifest["layers"]
    diffs = config["rootfs"]["diff_ids"]
    _require(config["rootfs"]["type"] == "layers" and 0 < len(layers) == len(diffs) <= 16)
    if "manifest.json" in files:
        docker = _json(files["manifest.json"])
        _require(any(d["Config"] == "blobs/" + manifest["config"]["digest"].replace(":", "/") and
                     d["Layers"] == ["blobs/" + layer["digest"].replace(":", "/") for layer in layers]
                     for d in docker), "Docker compatibility manifest mismatch")
    versions = [v.split("=", 1)[1] for v in config["config"]["Env"] if v.startswith("PYTHON_VERSION=")]
    _require(len(versions) == 1 and re.fullmatch(r"3\.12\.[0-9]{1,3}", versions[0]))
    return (versions[0], manifest["config"]["digest"][7:],
            [(blob(layer, "layer.v1.tar+gzip"), diff) for layer, diff in zip(layers, diffs)])


def _inflate(data, diff, stream, limit):
    """Bound expansion before parsing. zlib also checks the gzip CRC and ISIZE."""
    gzip = zlib.decompressobj(16 + zlib.MAX_WBITS)
    digest = sha256()
    for start in range(0, len(data), 65536):
        chunk = data[start:start + 65536]
        while chunk:
            block = gzip.decompress(chunk, min(MIB, limit - stream.tell() + 1))
            _require(not gzip.unused_data and stream.tell() + len(block) <= limit, "Invalid or oversized gzip layer")
            stream.write(block)
            digest.update(block)
            chunk = gzip.unconsumed_tail
    _require(gzip.eof and "sha256:" + digest.hexdigest() == diff, "Invalid uncompressed layer digest")
    return stream.tell()


def _link(item, kinds, aliases):
    name, target = item.name, item.linkname
    _require(target and len(target) <= 512 and not re.search(r"[\x00-\x1f\\\x7f]", target), "Unsafe runtime link")
    if name.startswith((DOC, COMMON)):
        prefix, allowed = (DOC, DOC_ALIAS) if name.startswith(DOC) else (COMMON, COMMON_ALIAS)
        _require(item.issym() and allowed.get(name[len(prefix):]) == target, "Unexpected notice link")
        aliases[name] = prefix + target
        return
    _require(name != STATUS and not name.startswith(PYTHON))
    if item.islnk():
        _require(kinds.get(target) == "file", "Unexpected hard link")
        return
    # Absolute system links (e.g. /etc/alternatives) are image-root relative.
    # Other than the aliases above, none of these links are ever followed.
    depth = 0 if target.startswith("/") else name.count("/")
    for part in target.split("/"):
        if part not in ("", "."):
            depth += -1 if part == ".." else 1
            _require(depth >= 0, "Runtime link escapes image")


def _read_layers(layers):
    files, kinds, aliases = {}, {}, {}
    remaining = MAX_TOTAL
    retained = 0
    for data, diff in layers:
        with tempfile.TemporaryFile() as stream:
            remaining -= _inflate(data, diff, stream, min(remaining, MAX_LAYER))
            stream.seek(0)
            with tarfile.open(fileobj=stream, mode="r:") as tar:
                for item in _members(tar, 20000):
                    name = item.name
                    previous = kinds.get(name)
                    if item.isdir():
                        _require(previous in (None, "dir"))
                        kinds[name] = "dir"
                    elif item.issym() or item.islnk():
                        _require(previous is None and item.size == 0)
                        _link(item, kinds, aliases)
                        kinds[name] = "link"
                    else:
                        _require(item.isfile() and previous in (None, "file"), "Unsupported layer entry")
                        kinds[name] = "file"
                        if (name in (STATUS, VENDOR, PYTHON + "LICENSE.txt") or PIP.fullmatch(name)
                                or name.startswith(COMMON) or name.startswith(DOC) and name.endswith("/copyright")):
                            retained += item.size
                            _require(0 < item.size <= MAX_NOTICE and retained <= 16 * MIB)
                            content = tar.extractfile(item).read()
                            _require(b"\0" not in content and content.decode("utf-8").strip())
                            files[name] = content
    for name in kinds:
        parent = name.rpartition("/")[0]
        while parent:
            _require(kinds.get(parent, "dir") == "dir", "Link or non-directory in image path")
            parent = parent.rpartition("/")[0]
    for alias, target in aliases.items():
        _require(kinds.get(target) == ("dir" if alias.startswith(DOC) else "file"), "Missing notice target")
    return files, aliases


def _summarize(files, aliases, arch):
    packages, notices, missing = {}, {}, []
    for paragraph in files[STATUS].decode().strip().split("\n\n"):
        fields = _unique(re.findall(r"^([A-Za-z0-9-]+): (.+)$", paragraph, re.M))
        _require(fields["Status"] == "install ok installed", "Unexpected Debian package state")
        name = fields["Package"]
        _require(PACKAGE.fullmatch(name) and name not in packages and VERSION.fullmatch(fields["Version"])
                 and fields["Architecture"] in (arch, "all"), "Unexpected Debian package")
        origin = aliases.get(DOC + name, DOC + name) + "/copyright"
        dest = f"notices/debian/{name}.txt"
        if origin in files:
            notices[dest] = files[origin]
        else:
            missing.append(name)
        packages[name] = dict(name=name, version=fields["Version"], arch=fields["Architecture"],
                              notice=dest if origin in files else None)
    for origin in files.keys() | aliases.keys():
        if origin.startswith(COMMON):
            title = origin[len(COMMON):]
            _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.+_-]{0,95}", title))
            notices[f"notices/common-licenses/{title}.txt"] = files[aliases.get(origin, origin)]
    pip = [m.group(1) for name in files if (m := PIP.fullmatch(name)) and m.group(2) == "METADATA"]
    _require(len(pip) == 1 and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", pip[0]))
    dist = SITE + "pip-" + pip[0] + ".dist-info/"
    headers = files[dist + "METADATA"].decode().partition("\n\n")[0].splitlines()
    _require("Name: pip" in headers and "Version: " + pip[0] in headers)
    notices["notices/CPython.txt"] = files[PYTHON + "LICENSE.txt"]
    notices["notices/pip.txt"] = files[dist + "LICENSE.txt"]
    vendors = []
    for line in files[VENDOR].decode().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, version = line.strip().split("==")
        _require(PACKAGE.fullmatch(name.lower().replace("_", "-")) and VERSION.fullmatch(version))
        vendors.append(dict(name=name, version=version))
    _require(len({name.casefold() for name in notices}) == len(notices))
    _require(not any(re.match(r"(?:aux|prn|nul|con|com[0-9]|lpt[0-9])\.", name.rsplit("/", 1)[1], re.I)
                     for name in notices), "Reserved notice filename")
    return [packages[k] for k in sorted(packages)], pip[0], vendors, sorted(missing), dict(sorted(notices.items()))


def inventory(image: Path, *, archive_sha256: str, manifest_sha256: str, arch: str) -> tuple[dict, dict[str, bytes]]:
    """Return reviewed-shape metadata and original text, with no redistribution decision."""
    try:
        python, config, layers = _read_oci(image, archive_sha256, manifest_sha256, arch)
        packages, pip_version, vendors, missing, notices = _summarize(*_read_layers(layers), arch)
    except (OSError, KeyError, TypeError, AttributeError, IndexError, RecursionError,
            tarfile.TarError, zlib.error) as exc:
        raise ValueError("Invalid Python OCI runtime or metadata") from exc
    return {
        "schema": "autograde.python-runtime-inventory.v1",
        "archive_sha256": archive_sha256, "manifest_sha256": manifest_sha256, "arch": arch, "os": "linux",
        "config_sha256": config, "layer_count": len(layers),
        "debian_package_count": len(packages), "debian_packages": packages,
        "python_version": python, "pip_version": pip_version,
        "pip_vendored": vendors,
        "notice_count": len(notices), "notices": {k: sha256(v).hexdigest() for k, v in notices.items()},
        "missing_notices": missing, "license_review_complete": False, "production_approved": False,
    }, notices
