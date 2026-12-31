#!/usr/bin/env python3
"""Baut die Datei-Tabelle: katalog/<Oberfamilie>/<Familie>.json.

Eine Datei pro installierbarer Familie aus Stratas Menü. Drin steht je
Hersteller und Bau (Quantisierung) die Liste der Dateien, die zu dem Bau
gehören: genauer Name, Größe, sha256 und das HF-Repo, wo sie herkommt.
Checksummenregel: was Strata selbst weiß (die .done-Marker in den
Modellordnern), entscheidet; sonst gilt der Lfs-Oid von HuggingFace. Die
Tabelle enthält nur Informationsdaten, keine Plattenpfade.

Aufruf: python3 katalog_bauen.py                 (alle Familien)
        python3 katalog_bauen.py qwen4-35b-a3b   (nur diese Familie)
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import strata_io

#: Ordner der Tabelle im Tuner-Repo
GRUND = Path(__file__).resolve().parent / "katalog"

#: Die Oberfamilie je Menüfamilie — Qwen-Varianten bleiben getrennt von Qwen4.
OBER = {"qwen": "qwen", "qwen36": "qwen", "qwen4-35b-a3b": "qwen", "nvfp4": "qwen",
        "coder": "qwen", "gyro": "qwen", "unsloth": "qwen", "swift": "qwen",
        "deepseek41": "deepseek", "glimmer": "glimmer", "hy4-flash": "hy4",
        "inkling-2-mini": "inkling", "ling-3.2-air": "ling", "nemochonk": "mistral",
        "ornith": "ornith"}

#: Dateien mit diesen Endungen gehören zu einem Modell (oder sind Beiwerk dazu)
ENDUNGEN = (".gguf", ".safetensors", ".pack", ".strata", ".bin", ".json", ".model", ".txt")

#: Repo-Kram, der nie zu einem Bau gehört
AUSNAHMEN = ("config.json", "generation_config.json", "tokenizer_config.json",
             "special_tokens_map.json", "preprocessor_config.json",
             "processor_config.json", "chat_template.jinja", "vocab.json", "merges.txt",
             "model.safetensors.index.json", "README.md", ".gitattributes", "index.html",
             "LICENSE", "NOTICE", "LICENSE.md", "configuration.json", "sha256sums.txt",
             "checksumsha256.txt")


#: Repos, die das Menü je Familie nennt, aber nicht kennt (29.12.2026: UkisAI bringt
#: Qwen4-35B-A3B als Swift-GSQ-RCO-Repo, doch die Menüliste nennt es nicht — ohne diese
#: Zusatz-Repos bleiben seine Bauten in der Tabelle, und die Datei-Prüfung kann die
#: Checksummen des Modells nicht mehr nachsehen).
#: Repos, die das Menü je Familie nennt, aber nicht kennt (29.12.2026, Benutzer: UkisAI
#: fehlt in der Q4-Tabelle — die Menüliste der Familie nennt diese Repos nicht; ohne sie
#: bleiben ihre Bauten in der Tabelle, und die Datei-Prüfung kann die Checksummen des
#: Modells nicht mehr nachsehen).
EXTRA_REPOS = {"qwen4-35b-a3b": (
    "https://huggingface.co/ukisai/Swift-Qwen4-35B-A3B-GSQ-RCO-GGUF",
    "https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-GSQ-RCO-GGUF",
    "https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF"),
    # Control 0.1.99 offers these five unified-ncx GGUFs although its menu source list
    # still names only the packs, the original and CHiPS. Their mmproj/MTP/allocation
    # companions belong to the legacy community engine, not to these ncx starts.
    "nemochonk": (
        "https://huggingface.co/ISTA-DASLab/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-GGUF",)}


def slug(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")


def hf_holen(repo: str, rev: str) -> list[dict[str, Any]]:
    """Die Dateiliste eines HF-Repos, seitenvollständig über die Cursor-Links."""
    url = f"https://huggingface.co/api/models/{repo}/tree/{rev}?recursive=true"
    out: list[dict[str, Any]] = []
    while url:
        anfrage = urllib.request.Request(url, headers={"user-agent": "strata-tuner/0.1"})
        with urllib.request.urlopen(anfrage, timeout=90) as antwort:
            out += json.loads(antwort.read().decode("utf-8"))
            link = antwort.headers.get("link") or ""
        url = ""
        for teil in link.split(","):
            if 'rel="next"' in teil:
                url = teil[teil.find("<") + 1:teil.find(">")]
    return out


def art(name: str, familie: str = "") -> str:
    """Die Art der Datei — damit repair/install weiß, was gemeint ist.

    NemoChonk needs roles instead of the generic suffix guess: DMTP5 and Vision are
    companions, and the original model's safetensors shards are its main model files.
    """
    nied = name.lower()
    if familie == "nemochonk":
        if nied.endswith(".strata") and "dmtp5" in nied:
            return "draft"
        if nied.endswith(".strata") and "vision" in nied:
            return "mmproj"
        if nied.startswith("tokenizer/"):
            return "tokenizer"
        if nied.endswith(".safetensors") and re.search(r"-\d{5}-of-\d{5}", nied):
            return "scherb"
    if "mmproj" in nied:
        return "mmproj"
    if re.search(r"(^|[-_.\s])mtp([-_.\s]|\d|$)", nied):
        return "mtp"
    if "dflash" in nied or "dspark" in nied:
        return "draft"
    if "ple-gguf" in nied or ".safetensors" in nied:
        return "draft"
    if "tokenizer" in nied:
        return "tokenizer"
    if "expert-profile" in nied or "expert_profile" in nied:
        return "expert-profil"
    if re.search(r"-\d{5}-of-\d{5}", nied):
        return "scherb"
    if nied.endswith((".pack", ".strata", ".gguf")):
        return "haupt"
    return "beiwerk"


def done_vorrat() -> dict[str, str]:
    """Die sha256, die Strata selbst gemerkt hat: aus den .done-Markern der Modellordner."""
    merken: dict[str, str] = {}
    try:
        ordner = strata_io.such_ordner()
    except Exception:  # noqa: BLE001
        return {}
    for grund in ordner:
        try:
            for pfad in Path(str(grund)).rglob("*.done"):
                text = pfad.read_text(encoding="utf-8", errors="replace")
                fund = re.search(r"sha256[: ]+([0-9a-f]{64})", text)
                if fund:
                    name = re.sub(r"\.done$", "", pfad.name, flags=re.I)
                    merken.setdefault(name.lower(), fund.group(1))
        except OSError:
            continue
    return merken


def _bau_wort(stamm: str, bau_lower: str) -> bool:
    """Alle Wörter des Bau-Namens stehen im Dateistamm — in jeder Reihenfolge (UkisAI schreibt
    `Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S`, AtomicChat `Qwen4-35B-A3B-Uncensored-AD-IQ3_S`, wo das
    Menü `UkisAI-GSQ-RCO-IQ3_S` bzw. `AD-Uncensored-IQ3_S` sagt). Umgestellt werden kann nur,
    wer jedes Bau-Wort als eigene Folge in seinem Stamm hat."""
    return all(re.search(rf"(^|[^a-z0-9]){re.escape(wort)}([^a-z0-9]|$)", stamm)
               for wort in bau_lower.split("-") if wort)


#: Control 0.1.99 names these files explicitly.  Keeping the mapping here avoids the
#: generic matcher confusing `Ultra` with `CHiPS-Ultra` or treating every safetensors
#: shard as a drafter.  The values are (build, local filename); an empty local name means
#: the remote filename stays unchanged.
NEMOCHONK_PACK_REPO = "strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata"
NEMOCHONK_CHIPS_REPO = "Kujirachan/NemoChonk-Nano-95B-A7B-Preview-CHiPS-Abliterated-Strata"
NEMOCHONK_GSQRCO_REPO = "ISTA-DASLab/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-GGUF"
NEMOCHONK_ORIGINAL_REPO = "mistralai/NemoChonk-Nano-95B-A7B-Preview"
NEMOCHONK_PACK_FILES = {
    NEMOCHONK_PACK_REPO: {
        "nemochonk-nano-95b-a7b-ultra.strata": ("Ultra", ""),
        "nemochonk-nano-95b-a7b-compact.strata": ("Compact", ""),
    },
    NEMOCHONK_CHIPS_REPO: {
        "nemochonk-nano-95b-a7b-ultra.strata": (
            "CHiPS-Ultra", "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Ultra.strata"),
        "nemochonk-nano-95b-a7b-compact.strata": (
            "CHiPS-Compact", "NemoChonk-Nano-95B-A7B-CHiPS-Abliterated-Compact.strata"),
    },
}
NEMOCHONK_GSQRCO_FILES = {
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_s.gguf": "GSQ-RCO-IQ3_S",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_xxs.gguf": "GSQ-RCO-IQ3_XXS",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_s.gguf": "GSQ-RCO-IQ2_S",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xs.gguf": "GSQ-RCO-IQ2_XS",
    "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xxs.gguf": "GSQ-RCO-IQ2_XXS",
}
NEMOCHONK_ORIGINAL_FILES = {
    "consolidated-00001-of-00004.safetensors": "scherb",
    "consolidated-00002-of-00004.safetensors": "scherb",
    "consolidated-00003-of-00004.safetensors": "scherb",
    "consolidated-00004-of-00004.safetensors": "scherb",
    "consolidated.safetensors.index.json": "beiwerk",
    "params.json": "beiwerk",
    "tekken.json": "beiwerk",
}
NEMOCHONK_TOKENIZER_FILES = frozenset({
    "chat_template.jinja", "config.json", "generation_config.json", "params.json",
    "preprocessor_config.json", "tekken.json", "tokenizer.json", "tokenizer_config.json",
})
NEMOCHONK_SIDECARS = {
    "nemochonk-nano-95b-a7b-dmtp5.strata": "draft",
    "nemochonk-nano-95b-a7b-vision.strata": "mmproj",
}

#: Strata Control 0.1.99 pins these exact files.  Small JSON/Jinja files have no LFS OID
#: in the HF tree API, so the Control pins are the authoritative fallback for every one of
#: them.  Keys are (repository, remote path), values are (bytes, sha256).
NEMOCHONK_REVISIONS = {
    NEMOCHONK_PACK_REPO: "d3b310494081437ae27c6617e733d733ce43a098",
    NEMOCHONK_CHIPS_REPO: "4df19563a6ffb0e1cb9b54263d86ecca28671766",
    NEMOCHONK_GSQRCO_REPO: "e91443894077fb5c48c426c242fe05e277bf9137",
    # The original model is also pinned: HF API sha 001e8a39... on 2026-12-30.
    # Its LFS OIDs and the SHA-256 of its two small JSON files were read from this
    # revision; no CHiPS checksum is reused for a different file.
    NEMOCHONK_ORIGINAL_REPO: "001e8a39c5a0559a4da5683056bcc5547f0a2a18",
}
NEMOCHONK_PINNED = {
    (NEMOCHONK_PACK_REPO, "nemochonk-nano-95b-a7b-ultra.strata"):
        (50_699_124_736, "ee07f145f15acf958082bae3028c328d13b88d1acc2140597dc1cffc2c84eb1c"),
    (NEMOCHONK_PACK_REPO, "nemochonk-nano-95b-a7b-compact.strata"):
        (38_153_666_560, "27d479070590101277acbeed0efdc0c525b0ee06bbc5b14d464e208560a60812"),
    (NEMOCHONK_CHIPS_REPO, "nemochonk-nano-95b-a7b-ultra.strata"):
        (50_699_124_736, "e4ed55bb3d7fd320cef9a0674c7431bdd3842f381643051fd40aabfc1d42c28c"),
    (NEMOCHONK_CHIPS_REPO, "nemochonk-nano-95b-a7b-compact.strata"):
        (38_153_666_560, "ff4e94d1bb4841fcc9a6a0d54c1f51a2e7158b4be9e69e042d498ab87cdb10a4"),
    (NEMOCHONK_PACK_REPO, "nemochonk-nano-95b-a7b-dmtp5.strata"):
        (1_075_544_064, "af6e03223b72cf7533fee38bd378751f35c94bb081b6051ea75d68ab227aa86a"),
    (NEMOCHONK_PACK_REPO, "nemochonk-nano-95b-a7b-vision.strata"):
        (1_742_110_720, "61441ddcea8bba6e78495407f3e85ce6b2d04b9c15a16012b664d32c4b7259bf"),
    (NEMOCHONK_GSQRCO_REPO, "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_s.gguf"):
        (39_965_122_144, "39f1a2f2c07d827973a198e65a7ede995d5e137cf6562e0012c11c0c21276409"),
    (NEMOCHONK_GSQRCO_REPO, "nemochonk-nano-95b-a7b-preview-gsq-rco-iq3_xxs.gguf"):
        (37_009_231_456, "2cf406d8e2e4d1ac09012c77a5e47a0933ff91d2a80b174dffa053b067285276"),
    (NEMOCHONK_GSQRCO_REPO, "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_s.gguf"):
        (34_051_706_464, "b069ce9b8cccaf8d7fd03c632e9558d175b5d6b530da5990813cab950755816d"),
    (NEMOCHONK_GSQRCO_REPO, "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xs.gguf"):
        (31_086_095_968, "4ad38de37c7f537aa6ee4d23699a890f2b1fd05d9c91f53325353e8ebc15997a"),
    (NEMOCHONK_GSQRCO_REPO, "nemochonk-nano-95b-a7b-preview-gsq-rco-iq2_xxs.gguf"):
        (28_141_301_344, "b989bc6f1353aae89e4678e8c46031fb3d699c4a245674e8d875a4c1f46b7906"),
    (NEMOCHONK_ORIGINAL_REPO, "consolidated-00001-of-00004.safetensors"):
        (19_998_636_842, "f7a6ffbcbe96242076b318ede8d13e9e38564722a32408d8518a8120ba25ba3e"),
    (NEMOCHONK_ORIGINAL_REPO, "consolidated-00002-of-00004.safetensors"):
        (19_978_548_978, "6b7d762f3d42c0814af95b8072eeb80cf6fdf84bce5a11872cc76d8d7b5f156e"),
    (NEMOCHONK_ORIGINAL_REPO, "consolidated-00003-of-00004.safetensors"):
        (19_998_712_196, "c223213ae9037270e62d21d140c9df7dea0811c7f7cd5586b2cb1eeb59e3e1c5"),
    (NEMOCHONK_ORIGINAL_REPO, "consolidated-00004-of-00004.safetensors"):
        (3_314_684_526, "259048d286b6ba23b26c9664336be73976a7d9f296ac975420152c9a26b5bf54"),
    (NEMOCHONK_ORIGINAL_REPO, "consolidated.safetensors.index.json"):
        (5_169_469, "9e0350894488e0523c593261ce9a952fb89ef2c8b086ad75cba7943c848bd36c"),
    (NEMOCHONK_ORIGINAL_REPO, "params.json"):
        (3_908, "71eac6d54e6636845b090254b840e7950992e0be5ff4a0fe0ef5e8fa03b4a297"),
    (NEMOCHONK_ORIGINAL_REPO, "tekken.json"):
        (33_528_416, "27aeaa4a09f008272de4fb4636d39e11822ac0fe6b6c7431344a191d8f1bb70c"),
}
NEMOCHONK_PINNED.update({
    (NEMOCHONK_PACK_REPO, f"tokenizer/{basis}"): pin
    for basis, pin in {
        "tekken.json": (33_528_416, "27aeaa4a09f008272de4fb4636d39e11822ac0fe6b6c7431344a191d8f1bb70c"),
        "tokenizer.json": (22_176_222, "d1a79d6979bfe8037c6ef5cb42812ce9e0740261cdcdcd3e42e6e0d7d81547e3"),
        "chat_template.jinja": (3_117, "e4e23e1b23855c04f60e1b70371cf91e6d1f925e7e720b816a5df4ec5bcbf093"),
        "tokenizer_config.json": (237, "2d171e0b4de9e8064a80bd6a4e3b50e419d32dff0bc2b1a84581bfda941e9347"),
        "generation_config.json": (168, "cb53cc295b30798eca63e152db641fd89ef51bc06908fb1d99327d1a90998906"),
        "config.json": (3_408, "3fd9a94bfee93cfed66adb442b2913a5d5e63e38f86b3abd17476aa395ce4ef6"),
        "params.json": (3_908, "71eac6d54e6636845b090254b840e7950992e0be5ff4a0fe0ef5e8fa03b4a297"),
        "preprocessor_config.json": (424, "68d5667bc45bbb31d39b02bd73f6a566e16876c082246c10c9dda89b66da125e"),
    }.items()
})


def _nemochonk_zuordnung(repo: str, name: str, bauten: dict[str, str]):
    """Return (build, maker, local name, art, remote name), or None for a file ncx
    does not need.  Shared companions have an empty build and maker.
    """
    nied = name.lower()
    basis = nied.rsplit("/", 1)[-1]
    if repo in NEMOCHONK_PACK_FILES:
        if nied.startswith("tokenizer/") and basis in NEMOCHONK_TOKENIZER_FILES:
            return "", "", name, "tokenizer", ""
        if basis in NEMOCHONK_SIDECARS:
            return "", "", name, NEMOCHONK_SIDECARS[basis], ""
        ziel = NEMOCHONK_PACK_FILES[repo].get(basis)
        if ziel is None:
            return None
        bau, lokal = ziel
        if bau not in bauten:
            return None
        return bau, slug(bauten[bau]), lokal or name, "haupt", name if lokal else ""
    if repo == NEMOCHONK_GSQRCO_REPO:
        bau = NEMOCHONK_GSQRCO_FILES.get(basis)
        # In particular do not import this repository's mmproj, MTP or allocation
        # files: Control's unified ncx start does not read them.
        if bau is None or bau not in bauten:
            return None
        return bau, slug(bauten[bau]), name, "haupt", ""
    if repo == NEMOCHONK_ORIGINAL_REPO:
        art_name = NEMOCHONK_ORIGINAL_FILES.get(basis)
        if art_name is None or "BF16-MXFP4" not in bauten:
            return None
        return "BF16-MXFP4", slug(bauten["BF16-MXFP4"]), name, art_name, ""
    return None


def _nemochonk_bauen(spec: dict[str, Any], done: dict[str, str], urls: list[str]) -> dict[str, Any]:
    """Build only the file roles Control 0.1.99 actually uses for NemoChonk."""
    bauten = {str(b.get("size") or ""): str(b.get("geber") or "")
              for b in (spec.get("bauten") or []) if b.get("size")}
    ergebnis: dict[str, Any] = {"as_of": time.strftime("%Y-%m-%d"),
                                "titel": str(spec.get("title") or ""), "hersteller": {},
                                "gemeinsam": []}
    gemeinsam: set[str] = set()
    for url in urls:
        m = re.match(r"https://huggingface\.co/([^/]+)/([^/]+)(?:/resolve/([0-9a-f]{40}))?", url)
        if not m:
            continue
        repo = f"{m.group(1)}/{m.group(2)}"
        rev = NEMOCHONK_REVISIONS.get(repo) or m.group(3) or "main"
        try:
            baum = hf_holen(repo, rev)
        except Exception as exc:  # noqa: BLE001
            print(f"  {repo}: {exc}")
            continue
        for eintrag in baum:
            if eintrag.get("type") != "file":
                continue
            name = str(eintrag.get("path") or "")
            zuordnung = _nemochonk_zuordnung(repo, name, bauten)
            if zuordnung is None:
                continue
            bau, her, lokal, art_name, remote = zuordnung
            oid = str(((eintrag.get("lfs") or {}).get("oid")) or "")
            # A renamed CHiPS file must never inherit the checksum of the official
            # file with the same remote basename.  Only a marker for the actual
            # local name (or, for an unchanged name, its remote basename) counts.
            local_basis = lokal.rsplit("/", 1)[-1].lower()
            remote_basis = name.rsplit("/", 1)[-1].lower()
            remote_path = (remote or name).lower()
            pin = NEMOCHONK_PINNED.get((repo, remote_path))
            sha = done.get(local_basis) or (done.get(remote_basis) if not remote else "") or oid
            bytes_ = int(eintrag.get("size") or 0)
            if pin:
                # Control's revision and digest win over a moved .done marker or a new
                # unpinned HF revision.  This also fills JSON files without an LFS OID.
                bytes_, sha = pin
            satz = {"name": lokal, "art": art_name, "bytes": bytes_,
                    "sha256": sha, "hf": repo}
            if remote:
                satz["remote_name"] = remote
            if not bau:
                # The official and CHiPS repositories publish the same companions.
                # Keep one row, preferring the first source in the menu order.
                schluessel = lokal.lower()
                if schluessel in gemeinsam:
                    continue
                gemeinsam.add(schluessel)
                ergebnis["gemeinsam"].append(satz)
                continue
            info = ergebnis["hersteller"].setdefault(her, {}).setdefault(
                bau, {"hf": repo, "dateien": []})
            info["dateien"].append(satz)
    for her in ergebnis["hersteller"].values():
        for bau in her.values():
            bau["dateien"].sort(key=lambda s: s["name"])
    ergebnis["gemeinsam"].sort(key=lambda s: s["name"])
    return ergebnis


def familie_bauen(spec: dict[str, Any], done: dict[str, str], familie: str = "") -> dict[str, Any]:
    """Der Inhalt einer Familien-JSON: Hersteller → Bau → Dateien.

    Die Bau-Namen im Menü sind nicht immer die Wörter in den Dateinamen (UkisAI führt
    `UkisAI-GSQ-RCO-IQ3_S`, während sein Repo `Swift-Qwen4-35B-A3B-GSQ-RCO-IQ3_S` schreibt):
    gehört ein Repo erkennbar zu einem Hersteller aus dem Menü, wird deshalb nur gegen
    dessen Bauten gematcht — sonst fielen die UkisAI-Scherben beim ISTA-Bau mit gleichem
    Namenstext unter den Tisch."""
    bauten = {str(b.get("size") or ""): str(b.get("geber") or "")
              for b in (spec.get("bauten") or []) if b.get("size")}
    groessen = sorted((b for b in bauten if len(b) >= 4), key=len, reverse=True)
    ergebnis: dict[str, Any] = {"titel": str(spec.get("title") or ""), "hersteller": {},
                                "gemeinsam": []}
    urls = [str(u) for u in (spec.get("hf") or [])] + [str(u) for u in EXTRA_REPOS.get(familie, ())]
    if familie == "nemochonk":
        return _nemochonk_bauen(spec, done, urls)
    for url in urls:
        m = re.match(r"https://huggingface\.co/([^/]+)/([^/]+)(?:/resolve/([0-9a-f]{40}))?", url)
        if not m:
            continue
        repo, rev = f"{m.group(1)}/{m.group(2)}", m.group(3) or "main"
        owner = slug(m.group(1))
        eigen = [g for g in groessen if owner and owner in slug(bauten.get(g, ""))]
        schluessel = {g: re.sub(rf"^({re.escape(owner)}[-_])+", "", g.lower()) for g in eigen}
        try:
            baum = hf_holen(repo, rev)
        except Exception as exc:  # noqa: BLE001
            print(f"  {repo}: {exc}")
            continue
        for eintrag in baum:
            if eintrag.get("type") != "file":
                continue
            name = str(eintrag.get("path") or "")          # Pfad im Repo, kann Ordner tragen
            nied = name.lower()
            if not nied.endswith(ENDUNGEN) or nied.rsplit("/", 1)[-1] in AUSNAHMEN:
                continue
            stamm = re.sub(r"\.(gguf|safetensors|pack|strata|bin|json|model|txt)$",
                           "", nied.rsplit("/", 1)[-1])
            if eigen:
                groesse = next((g for g in eigen if _bau_wort(stamm, schluessel[g])), "")
                if not groesse and any(_bau_wort(stamm, g.lower()) for g in groessen):
                    continue      # anderer Hersteller hat diesen Bau — hier nicht unser Bau
            else:
                groesse = next((g for g in groessen if _bau_wort(stamm, g.lower())), "")
            oid = str(((eintrag.get("lfs") or {}).get("oid")) or "")
            sha = done.get(nied) or oid
            satz = {"name": name, "art": art(name), "bytes": int(eintrag.get("size") or 0),
                    "sha256": sha, "hf": repo}
            if not groesse:
                ergebnis["gemeinsam"].append(satz)
                continue
            her = slug(bauten.get(groesse) or "unbekannt")
            bau = ergebnis["hersteller"].setdefault(her, {}).setdefault(groesse, {"hf": repo,
                                                                                  "dateien": []})
            bau["dateien"].append(satz)
    for her in ergebnis["hersteller"].values():
        for bau in her.values():
            bau["dateien"].sort(key=lambda s: s["name"])
    ergebnis["gemeinsam"].sort(key=lambda s: s["name"])
    return ergebnis


def main() -> int:
    menue = strata_io.models_menu()
    wahl = set(sys.argv[1:])
    done = done_vorrat()
    gebaut = 0
    for familie in sorted(menue):
        if wahl and familie not in wahl:
            continue
        inhalt = familie_bauen(menue[familie], done, familie)
        inhalt = {"familie": familie, **inhalt}
        pfad = GRUND / OBER.get(familie, slug(familie)) / f"{slug(familie)}.json"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        pfad.write_text(json.dumps(inhalt, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                        encoding="utf-8")
        stuecke = sum(len(b["dateien"]) for her in inhalt["hersteller"].values()
                      for b in her.values())
        print(f"{pfad.relative_to(GRUND)}: {stuecke} Dateien, "
              f"{len(inhalt['gemeinsam'])} gemeinsam")
        gebaut += 1
    print(f"Familien gebaut: {gebaut}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
