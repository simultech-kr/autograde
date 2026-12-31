"""Offline correlation of the two sharp packages with the six school portal profiles.

Package declarations, named versions, symbol definitions and shared string literals are
different observations. None of them independently establishes a complete build or a grant.
Only inputs matching pre-reviewed hashes enter the binary or archive readers.
"""
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
from struct import unpack_from
import tarfile

from scripts import deadlines_match as school, institution_wheel_lineage as objects
from scripts.institution_node_lineage import _tar
from scripts.portal_followup import arm_node
from scripts.qa_files import _require
from scripts.school_evidence import vips

ERROR = "이미지 처리 라이브러리의 기종, 원본과 학교 설치본을 다시 대조하세요."
# Exact names only. E.g. an unrelated libjpeg build may have the same jpeg_Create*
# interface. A shared symbol never implies a precise originating version.
SAMPLES = {
    "aom": ("aom_codec_av1_cx", "aom_codec_av1_dx"),
    "archive": ("archive_clear_error", "archive_read_new"),
    "cairo": ("cairo_append_path", "cairo_arc"),
    "cgif": ("cgif_addframe", "cgif_close"),
    "exif": ("exif_content_add_entry", "exif_data_new"),
    "expat": ("XML_ParserCreate", "XML_ParserFree"),
    "ffi": ("ffi_call", "ffi_call_plan_alloc"),
    "fontconfig": ("FcFontList", "FcFontMatch"),
    "freetype": ("FT_Init_FreeType", "FT_Activate_Size"),
    "fribidi": ("fribidi_get_bidi_type", "fribidi_get_bidi_type_name"),
    "glib": ("g_bytes_compare", "g_bytes_get_data"),
    "harfbuzz": ("hb_buffer_add", "hb_buffer_add_latin1"),
    "heif": ("heif_brand_to_fourcc", "heif_check_filetype"),
    "imagequant": ("liq_attr_copy", "liq_attr_create"),
    "jpeg": ("jpeg_CreateCompress", "jpeg_CreateDecompress"),
    "lcms": ("cmsAdaptToIlluminant", "cmsCreateContext"),
    "nsgif-release": ("nsgif_create", "nsgif_data_scan"),
    "pango": ("pango_layout_copy", "pango_layout_context_changed"),
    "pixman": ("pixman_image_composite", "pixman_image_composite32"),
    "png": ("png_create_read_struct", "png_create_info_struct"),
    "proxy-libintl": ("g_libintl_bindtextdomain", "g_libintl_dcgettext"),
    "rsvg": ("rsvg_handle_close", "rsvg_handle_free"),
    "tiff": ("TIFFReadBufferSetup", "TIFFReadDirectory"),
    "uhdr": ("uhdr_create_decoder", "uhdr_create_encoder"),
    "vips": ("vips_version", "vips_version_string"),
    "webp": ("WebPGetDecoderVersion", "WebPGetDemuxVersion"),
    "xml2": ("xmlAddAttributeDecl", "xmlAddChild"),
    "zlib-ng": ("zlibCompileFlags", "zlibVersion"),
}
# In particular, GLIBC_2.3.3 is not evidence of zlib-ng 2.3.3.
TAGS = {
    "archive": b"libarchive %s\0",
    "aom": b"AOMedia Project AV1 Decoder v%s\0",
    "glib": b"<!-- GDBus %s -->",
    "png": b"libpng version %s\n",
    "zlib-ng": b" zlib-ng %s\0",
}
SOURCE = (".h", ".c", ".cc", ".cpp", ".rs", ".hh", ".hpp")
OTHER = re.compile(r"(?:^|/)(?:tests?|testing|examples?|demo|benchmarks?|docs?|fuzz|tools?|"
                   r"subprojects|vendor|third[-_]party|contrib)(?:/|$)", re.I)


def _definitions(blob, darwin):
    """Read defined entries, including no undefined imports or arbitrary string occurrences."""
    def symbol(offset, length, index):
        _require(0 < index < length and offset + length <= len(blob), ERROR)
        return objects._string(blob[offset + index:offset + min(index + 513, length)], 0)

    if darwin:
        # LC_SYMTAB, nlist_64. The caller already checked every command via _mach.
        cursor = 32
        for _ in range(unpack_from("<I", blob, 16)[0]):
            kind, size = unpack_from("<II", blob, cursor)
            if kind == 2:
                _require(size == 24, ERROR)
                base, count, pool, length = unpack_from("<IIII", blob, cursor + 8)
                _require(base + 16 * count <= len(blob), ERROR)
                for pos in range(base, base + 16 * count, 16):
                    ref, flags, section, _, address = unpack_from("<IBBHQ", blob, pos)
                    if flags & 0xEE == 0x0E and section and address and ref:  # N_SECT, no debug entries
                        yield symbol(pool, length, ref).removeprefix("_")
                return
            cursor += size
        raise ValueError(ERROR)
    # SHT_DYNSYM and its linked SHT_STRTAB. _elf has checked header and section bounds.
    offset, = unpack_from("<Q", blob, 40)
    count, = unpack_from("<H", blob, 60)
    sections = [unpack_from("<IIQQQQIIQQ", blob, offset + i * 64) for i in range(count)]
    dynamic, = [item for item in sections if item[1] == 11]
    _require(dynamic[6] < count and dynamic[9] == 24 and not dynamic[5] % 24, ERROR)
    strings = sections[dynamic[6]]
    start, size = dynamic[4:6]
    _require(strings[1] == 3 and start + size <= len(blob), ERROR)
    for pos in range(start, start + size, 24):
        ref, info, _, index, address, _ = unpack_from("<IBBHQQ", blob, pos)
        if info & 15 == 2 and 0 < index < count and address and ref:  # defined STT_FUNC
            yield symbol(strings[4], strings[5], ref)


def _native(target, addon, binary, name):
    darwin = target == "macos-arm64"
    if darwin:
        imports = objects._mach(addon)["direct"]
        needs = objects._mach(binary)["direct"]
        name = "@rpath/" + name
    elif target == "ubuntu-amd64":
        imports = objects._elf(addon)["direct"]
        needs = objects._elf(binary)["direct"]
    else:
        _require(target == "ubuntu-arm64", ERROR)
        imports = arm_node._elf(addon)["DT_NEEDED"]
        needs = arm_node._elf(binary)["DT_NEEDED"]
    _require([n for n in imports if "libvips" in n] == [name] and name.encode() + b"\0" in binary, ERROR)
    symbols = set(_definitions(binary, darwin))
    _require(set(SAMPLES["vips"] + SAMPLES["nsgif-release"]) <= symbols
             and b"load GIF with libnsgif\0" in binary, ERROR)
    return dict(library=name, required=sorted(needs)), symbols


def _matches(blobs, archives):
    """Find a bounded set of ASCII markers, keeping digests rather than source text."""
    present = defaultdict(set)
    for target, blob in blobs.items():
        for marker in re.finditer(rb"(?<=\x00)[ -~]{24,150}(?=\x00)", blob):
            text = marker.group()
            if len(re.findall(rb"[A-Za-z]", text)) >= 16 and len(set(text)) >= 10:
                present[text].add(target)
    seen = defaultdict(dict)
    for key, data in archives:
        with tarfile.open(fileobj=BytesIO(data)) as archive:
            for item in archive:
                path = item.name.partition("/")[2]
                if (not item.isfile() or item.size >= 1 << 20 or not path.endswith(SOURCE)
                        or OTHER.search(path)):
                    continue
                _require(not item.issparse() and not {"", ".", ".."}.intersection(path.split("/"))
                         and "\\" not in path, ERROR)
                body = archive.extractfile(item).read()
                for match in re.finditer(rb'"([ -!#-~]{24,150})"', body):
                    if match[1] in present:
                        seen[match[1]].setdefault(key, path)
    matches = defaultdict(list)
    for text in sorted(seen, key=lambda s: (-len(s), s)):
        owners = seen[text]
        if len(owners) == 1:
            (key, path), = owners.items()
            for target in present[text]:
                matches[target, key].append(dict(path=path, sha256=sha256(text).hexdigest()))
    return matches

def _artifacts(media, inventory, target, info, pinned):
    """Read and compare both packages in both editions before inspecting any native bytes."""
    binaries = {}
    for package, pin in pinned["sha256"].items():
        row = inventory["packages"][pin]
        _require(row["name"] == package and row["sha256"] == pin, ERROR)

        def unpack(edition):
            profile = inventory["profiles"][edition + "-" + target]
            return school.vips_inventory._tarball(media, profile, row)

        raw = unpack("standard")
        _require(raw == unpack("google"), ERROR)
        files = _tar(raw)
        if package == info["package"]:
            binaries["core"] = files[info["native"]]
        else:
            meta = json.loads(files["package.json"])
            _require(package == "@img/sharp-" + vips.image.PLATFORMS[target]
                     and meta["optionalDependencies"] == {info["package"]: info["version"]}, ERROR)
            binaries["node"], = [data for path, data in files.items() if path.endswith(".node")]
    _require(sha256(binaries["core"]).hexdigest() == pinned["binary_sha256"] == info["native_sha256"]
             and sha256(binaries["node"]).hexdigest() == pinned["binding_sha256"], ERROR)
    return binaries["core"], binaries["node"]


def _rows(target, binary, symbols, matches, link, sources):
    rows = []
    for key, entry in sorted(sources.items()):
        version = entry["declared_version"]
        tagged = (key == "vips" and version in link or
                  key in TAGS and TAGS[key] % version.encode("ascii") in binary)
        found = [name for name in SAMPLES.get(key, ()) if name in symbols]
        observations = matches.get((target, key), [])
        # Proxy condition in the pinned recipe. Highway depends on an external option.
        selected = (None if key in ("highway", "nsgif-release") else
                    key != "proxy-libintl" or target == "macos-arm64")
        rows.append(dict(name=entry["notice_name"], version=version, tagged_version=tagged,
                         defined_symbols=found, recipe_selected=selected, source_markers=len(observations),
                         source_marker_examples=observations[:2]))
    return rows


def collect(media: Path, inventory: dict) -> dict:
    """Match both actual editions to the pinned source and package declarations."""
    declared = school.vips_inventory.collect(media, inventory)
    report = json.loads(vips._pinned(vips.REPORT, vips.REPORT_PIN, 128 << 10))
    inputs = vips.image.inputs()
    sources = report["library_sources"]
    _require(report["inputs"] == inputs and len(sources) == 29
             and report["production_approved"] is False and set(sources) == set(SAMPLES) | {"highway"}, ERROR)
    info = vips._targets(inventory, declared, report)

    def source(key):
        row = inputs[key]
        return vips._pinned(vips.CACHE / key, row["sha256"], row["size"])

    _require(b'if [ "${PLATFORM%-*}" == "linuxmusl" ] || [ "$DARWIN" = true ]; then' in source("recipe"), ERROR)
    blobs, symbols, targets = {}, {}, {}
    for target, item in info.items():
        _require({c["name"]: c["version"] or None for c in declared[target]["components"]} ==
                 {c["notice_name"]: c["declared_version"] for c in sources.values()}, ERROR)
        pinned = report["bundles"][target]
        binary, node = _artifacts(media, inventory, target, item, pinned)
        blobs[target] = binary
        links, symbols[target] = _native(target, node, binary, item["native"].split("/")[-1])
        targets[target] = dict(package=item["package"], sha256=item["sha256"],
                               native_sha256=item["native_sha256"], binding_sha256=pinned["binding_sha256"],
                               links=links)
    matches = _matches(blobs, ((key, source(key)) for key in sorted(sources)))
    for target, item in targets.items():
        rows = _rows(target, blobs[target], symbols[target], matches, item["links"]["library"], sources)
        item["components"] = rows
        item["totals"] = dict(declared_versions=sum(bool(r["version"]) for r in rows),
                              defined_symbols=sum(bool(r["defined_symbols"]) for r in rows),
                              tagged_versions=sum(r["tagged_version"] for r in rows),
                              source_markers=sum(bool(r["source_markers"]) for r in rows))
    return dict(release=school.VERSION, targets=targets, inputs_sha256=vips.image.LOCK,
                binaries_executed=False, original_build_reproduced=False, license_review_complete=False,
                production_approved=False, redistribution_approved=False)
