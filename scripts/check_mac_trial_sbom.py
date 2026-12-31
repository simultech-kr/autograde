"""Validate an exported Mac trial catalog and CycloneDX file against reviewed releases, offline."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import plistlib
import sys

if __package__:
    from . import mac_trial_notices as notices
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import mac_trial_notices as notices
    finally:
        sys.path.pop(0)


V13_CATALOG = "041a1841f9d58a653b4bfba5d50325c729f6d199f634f7c25e3e61d5fd83c9a4"
V13_SBOM = "eaa8086d6d283ecae23834b2e6c753f273169541714328baa66b13ca0bc6bd25"
V13_SUPPLEMENT_CATALOG = "c6e040eb33331add53a38c2715c4a7913fa420c62a84ffeda57259f14bcb48cb"
V13_SUPPLEMENT_SBOM = "5c23414b10eac108c00b10883715514d4af2bd8cd8b242dfdd508c6f122cd462"
V14_CATALOG = "c4f725991e794782b4b0f0859878ffaf9d9d2cd9a6ec16cba6ad201d2ef5aabd"
V14_SBOM = "960320511f66d8ec456b9fb22fc7d6b8c61b98c5ed999fdb8dfdaa9a7472d636"
V14_SUPPLEMENT_CATALOG = "a458426ba424e519ac8427a45c6acc9f1f899109c61b90f6c8c8c998494da77c"
V14_SUPPLEMENT_SBOM = "457826a280e0b1ed86833a77c033c49c71c6718b89ca83bf5b4bdc1b8c836811"
V1045_CATALOG = "cb352088a5bbd8fb92cc3c01bfb287fabb38d7bb5ae32c74e87c03883db714e8"
V1045_SBOM = "2b185041540cc83028a908f7b8d928f1b8315bd0a006cb880aad6c4382b390c1"
V1045_SUPPLEMENT_CATALOG = "ada1abc1b7afb55948e2629e64d9d693584218c2577a6021f275f2aad462e635"
V1045_SUPPLEMENT_SBOM = "d9d2214060fad76f5ad6ca1905f9bb824ed120c85e7f543de5d5549dbc258a76"
V1046_CATALOG = "3994605ff810333207dfbfb0268add03f9ee16faa3336664697156f21d2f11c5"
V1046_SBOM = "8c46840f6c60eaabcbcb745a71d40cca996a83479f71a3f0323b1cc4dd5bb466"
V1046_SUPPLEMENT_CATALOG = "59b904df2340b5592f8bc4d1333adf7f369b4e3a5be86191e64328d32a69facd"
V1046_SUPPLEMENT_SBOM = "78f0621f2be19f31e52613bc87987c17a59235c2357ae496e03c2ae3f14c071c"
V1046_1_CATALOG = "aa15a6e4446d4263696f2729a38041a897b1a1c5662b5ea33bf8508adf1b02bb"
V1046_1_SBOM = "e78ac164e040cc9465d919a0b339e3dec554f82c1f606631ce6775ef1de48948"
V1046_1_SUPPLEMENT_CATALOG = "41cafd1026d1f29601993f9f882d3def5a06e6576868f07272dfb2e03423ff72"
V1046_1_SUPPLEMENT_SBOM = "9ddbd6cc287c82b8e2ee35a2859800da1f661c56ce3be06b8287d52c7bc45cfe"
V1047_CATALOG = "285d732655874cffadad7e2a53e3e486837c0777ba0922bbac27432fbf103b54"
V1047_SBOM = "4996e2e8bf58842d09a855dde29455f342fcd5f19b76cff746ab1a0087d2e12e"
V1047_SUPPLEMENT_CATALOG = "fd72d86f2b33645a0b1b9988fac683a194f09919652d1b4d4e2d82fc864c2c18"
V1047_SUPPLEMENT_SBOM = "ba59023c772a93362c535cf45dc1ea1d9761b8305cbb42697fd9c5b7207d9bf2"
V1048_CATALOG = "71dae541dc8311c36d4760bc2b2c62b12df7ff3798149fc4d03d97bc6cc38e70"
V1048_SBOM = "7eadecb570424ded78871d4b2b2debb673f009bbc274459ea07e4570f5470fee"
V1048_SUPPLEMENT_CATALOG = "d593c5087849ae58eea6aadd8df43d791b0a291b07575139a3373b2c113edd24"
V1048_SUPPLEMENT_SBOM = "41af86c06bfadb98986b2f810be4816f8dc1e484d0297c9868b376d52836f5d9"
V1048_1_CATALOG = "3d6bc127251dcb66909cd6f98ff33b3c7eb3703a8198c351164b032b14fafd30"
V1048_1_SBOM = "fdf256c53a957a7b3ffa40b5c430ccca10490dbe53338919507b2c55123582fe"
V1049_CATALOG = notices.V1049_CATALOG
V1049_SBOM = notices.V1049_SBOM
V1049_SUPPLEMENT_CATALOG = "8a59f45d939ee79ddc2dc29b57ffd77f735d6ca5448ce53ceb2939c8e0abeaf6"
V1049_SUPPLEMENT_SBOM = "b813817a728c5d4d34ae525e6c9b37d9e2df7c2276d4d3d187e7d0d5d695523c"
V1049_2_SUPPLEMENT_CATALOG = "675f837bb192fd1a67cdc46b93ba95acc3d10b43ddd50151f7b74ec8eda5ed21"
V1049_2_SUPPLEMENT_SBOM = "dbe8ee80ba23b5320546d92b6a73723c1bdfb6fa5d6fde6f67598d65031a17a7"
V1048_1_SUPPLEMENT_CATALOG = "5f882897237d6328726268e85b5fa4525de9e63c89e6232fee0c1ead7162fe14"
V1048_1_SUPPLEMENT_SBOM = "fa2ff83d1f10e0b015f133582bc9481675393ab4f2e99df956882afa06bbf655"


def integrated_pins():
    # Same third-party components, distinct catalog references for each build.
    return {
        "10.45.0": (V1045_CATALOG, V1045_SBOM, V1045_SUPPLEMENT_CATALOG, V1045_SUPPLEMENT_SBOM),
        "10.46.0": (V1046_CATALOG, V1046_SBOM, V1046_SUPPLEMENT_CATALOG, V1046_SUPPLEMENT_SBOM),
        "10.46.1": (V1046_1_CATALOG, V1046_1_SBOM, V1046_1_SUPPLEMENT_CATALOG, V1046_1_SUPPLEMENT_SBOM),
        "10.47.0": (V1047_CATALOG, V1047_SBOM, V1047_SUPPLEMENT_CATALOG, V1047_SUPPLEMENT_SBOM),
        "10.48.0": (V1048_CATALOG, V1048_SBOM, V1048_SUPPLEMENT_CATALOG, V1048_SUPPLEMENT_SBOM),
        "10.48.1": (V1048_1_CATALOG, V1048_1_SBOM, V1048_1_SUPPLEMENT_CATALOG, V1048_1_SUPPLEMENT_SBOM),
        "10.49.0": (V1049_CATALOG, V1049_SBOM, V1049_SUPPLEMENT_CATALOG, V1049_SUPPLEMENT_SBOM),
        "10.49.2": (notices.CATALOG_PIN, notices.SBOM_PIN, V1049_2_SUPPLEMENT_CATALOG, V1049_2_SUPPLEMENT_SBOM),
    }


# https://github.com/CycloneDX/specification/tree/1.6/schema
SCHEMAS = {
    "bom-1.6.schema.json": "3e92dddbc30cf7f6a02b80f0942b1a4cfd4fb1c26f1dfc4310afa9d613cafb93",
    "spdx.schema.json": "baa9d3bd1ed57b6751b0887edead6b5063ff53ff7429cf85d476c6c94af0166e",
    "jsf-0.82.schema.json": "8bae002c25e723db7ee1f26afde680ae1a2b1a8f6b4b4b0fd65dc3becb090aae",
}


def _read(path, label):
    if (path.is_symlink() or not path.is_file() or path.resolve() != path.absolute()
            or not 0 < path.stat().st_size <= 2 << 20):
        raise ValueError(f"{label} 파일의 경로와 크기를 확인하세요.")
    with path.open("rb") as stream:
        data = stream.read((2 << 20) + 1)
    return data


def pinned(path, expected, label):
    data = _read(path, label)
    if notices.digest(data) != expected:
        raise ValueError(f"{label} 파일이 고정된 원본과 일치하지 않습니다.")
    return data


def validate_schema(folder, sbom):
    # The optional validator runs only on a developer machine. No URL retrieval.
    from jsonschema import Draft7Validator, ValidationError
    from referencing import Registry, Resource

    registry = Registry()
    documents = {}
    for name, pin in SCHEMAS.items():
        schema = json.loads(pinned(folder / name, pin, name))
        documents[name] = schema
        registry = registry.with_resource(schema["$id"], Resource.from_contents(schema))
    root = documents["bom-1.6.schema.json"]
    Draft7Validator.check_schema(root)
    validator = Draft7Validator(root, registry=registry, format_checker=Draft7Validator.FORMAT_CHECKER)
    try:
        validator.validate(sbom)
    except ValidationError as exc:
        raise ValueError("CycloneDX 1.6 스키마 검증에 실패했습니다.") from exc


def review_list(report, sbom, catalog_sha256):
    """Recompute pending work from the entire release, ignoring UI filters."""
    items = []
    components = {int(p["value"]): c for c in sbom["components"]
                  for p in c["properties"] if p["name"] == "autograde:catalog-row"}
    for pos, row in enumerate(report["components"], 1):
        basis = row.get("version_proof", {}).get("kind")
        component = components.get(pos)
        reasons = []
        if row.get("evidence", {}).get("scope") == "declaration":
            reasons.append("declaration_only")
        elif not row["notices"]:
            reasons.append("notice_missing")
        if component is not None and not component.get("version"):
            reasons.append("version_discrepancy" if basis == "discrepancy" else "version_unknown")
        if reasons:
            data = dict(catalog_row=pos, component=component["bom-ref"] if component else None, name=row["name"],
                        source=row["source"], reasons=reasons, version_basis=basis)
            items.append({key: value for key, value in data.items() if value is not None})
    return dict(schema="autograde.version-notice-review.v1", release=report["release"],
                production_approved=False, catalog_sha256=catalog_sha256, items=items)


def verify(catalog_path, sbom_path, schemas=None, review_path=None):
    # Select the exact pair by catalog digest, never by a user-supplied version
    # or filename. Each supplement and the original share a version.
    catalog = _read(catalog_path, "고지 목록")
    pairs = {V13_CATALOG: ("10.41.13", V13_SBOM),
             V13_SUPPLEMENT_CATALOG: ("10.41.13", V13_SUPPLEMENT_SBOM),
             V14_CATALOG: ("10.41.14", V14_SBOM),
             V14_SUPPLEMENT_CATALOG: ("10.41.14", V14_SUPPLEMENT_SBOM)}
    for release, (base, bom, updated, supplement) in integrated_pins().items():
        pairs[base] = (release, bom)
        pairs[updated] = (release, supplement)
    expected = pairs.get(notices.digest(catalog))
    if not expected:
        raise ValueError("고지 목록 파일이 고정된 원본과 일치하지 않습니다.")
    version, sbom_sha256 = expected
    data = pinned(sbom_path, sbom_sha256, "SBOM")
    report, sbom = json.loads(catalog), json.loads(data)
    if (report["release"] != version or report["production_approved"] or report["license_review_complete"]
            or notices.encode(notices.inventory.create(report, catalog)) != data):
        raise ValueError("SBOM과 설치본 고지 목록의 관계를 확인하세요.")
    if schemas is not None:
        validate_schema(schemas, sbom)
    items = sbom["components"]
    refs = {sbom["metadata"]["component"]["bom-ref"], *(c["bom-ref"] for c in items)}
    if len(refs) != 1 + len(items):
        raise ValueError("구성요소 식별자가 중복됩니다.")
    native = Counter(r["evidence"]["supplier_scope"] for r in report["components"] if r["group"] == "native")
    version_basis = Counter(prop["value"] for item in items for prop in item["properties"]
                            if prop["name"] == "autograde:version-basis")
    review = review_list(report, sbom, notices.digest(catalog))
    if review_path is not None:
        expected = json.dumps(review, ensure_ascii=False, indent=2).encode()
        pinned(review_path, notices.digest(expected), "검토 목록")
    return dict(release=report["release"], catalog_sha256=notices.digest(catalog), sbom_sha256=notices.digest(data),
                catalog_entries=len(report["components"]), components=len(items),
                documents_excluded=len(report["components"]) - len(items),
                unknown_versions=sum("version" not in item for item in items),
                version_basis=version_basis, package_urls=sum("purl" in item for item in items), supplier_scopes=native,
                review_items=len(review["items"]), review_verified=review_path is not None,
                schema_validated=schemas is not None, coverage=sbom["compositions"][0]["aggregate"],
                license_review_complete=False, production_approved=False, matched=True)


def verify_installed(root):
    """Bind the base catalog to the installed trial, independently of its folder name."""
    summary = verify(root / notices.CATALOG, root / notices.SBOM)
    release = summary["release"]
    info = plistlib.loads(_read(root / "Autograde Python.app/Contents/Info.plist", "Mac 앱 정보"))
    if info.get("CFBundleShortVersionString") != release:
        raise ValueError("설치된 Mac 앱과 고지 목록의 버전이 다릅니다.")
    original = {"10.41.13": V13_CATALOG, "10.41.14": V14_CATALOG}
    original.update({key: pins[0] for key, pins in integrated_pins().items()})
    if original[release] != summary["catalog_sha256"]:
        raise ValueError("설치본에 포함된 원본 고지 목록을 선택하세요.")
    if release in notices.WHEEL_PINS:
        pinned(root / notices.SERVER_WHEEL, notices.WHEEL_PINS[release], "서버 패키지")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--catalog", type=Path, required=True)
    parser.add_argument("--sbom", type=Path, required=True)
    parser.add_argument("--review", type=Path, help="Also verify the complete list of pending version and notice checks")
    parser.add_argument("--schemas", type=Path, help="Also check the three pinned local CycloneDX schema files")
    args = parser.parse_args()
    try:
        result = verify(args.catalog, args.sbom, args.schemas, args.review)
    except ImportError:
        parser.error("스키마 검증용 Python 환경에 jsonschema와 referencing을 준비하세요.")
    except OSError:
        parser.error("검증 파일과 읽기 권한을 확인하세요.")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
