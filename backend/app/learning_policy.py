"""Versioned curriculum policy: which concepts are worth comparing, and why.

Policies are data, not code. A concept without a policy entry still gets the
generic recall path; it simply produces fewer recommendations.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from pathlib import Path

from app.comparison_evidence import comparison_groups

POLICY_DIR = Path(__file__).parent / "learning_policies"
MAX_PEERS = 4


def policy_fingerprint(directory: Path = POLICY_DIR) -> str:
    """Policy edits must invalidate lesson caches, even if a version label is forgotten."""
    digest = hashlib.sha256()
    for path in sorted(directory.glob("*.json")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return "lesson-policy." + digest.hexdigest()[:16]


@dataclass(frozen=True)
class PolicyPeer:
    semantic_key: str
    name: str
    priority: str
    reason_codes: tuple[str, ...]
    axes: tuple[str, ...]


@dataclass(frozen=True)
class PolicyConcept:
    semantic_key: str
    name: str
    peers: tuple[PolicyPeer, ...]
    reference_urls: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    version: str
    technology_version: str
    concepts: dict[str, PolicyConcept]

    def concept(self, semantic_key: str, name: str = "") -> PolicyConcept | None:
        key = normalize_key(semantic_key)
        direct = self.concepts.get(key)
        if direct:
            return direct
        namespace, separator, _ = key.partition(":")
        alias = normalize_key(name)
        return self.concepts.get(f"{namespace}:{alias}" if separator else alias)


@dataclass(frozen=True)
class Recommendation:
    semantic_key: str
    name: str
    priority: str
    reason_codes: tuple[str, ...]
    axes: tuple[str, ...]
    matched: bool
    source_heading: str = ""


def normalize_key(value: str) -> str:
    return (value or "").strip().lower().replace(" ", "")


def load_policies(directory: Path = POLICY_DIR) -> Policy:
    concepts: dict[str, PolicyConcept] = {}
    aliases: dict[str, PolicyConcept] = {}
    pairs: list[dict] = []
    versions: set[str] = set()
    technology: set[str] = set()
    if not directory.exists():
        return Policy(version="none", technology_version="unspecified", concepts={})
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        versions.add(str(data.get("policyVersion", path.stem)))
        technology.add(str(data.get("technologyVersion", "unspecified")))
        pairs.extend(data.get("comparisonPairs", []))
        for item in data.get("concepts", []):
            peers = tuple(
                PolicyPeer(
                    semantic_key=str(peer["semanticKey"]),
                    name=str(peer["name"]),
                    priority=str(peer.get("priority", "SUPPLEMENTARY")),
                    reason_codes=tuple(peer.get("reasonCodes", [])),
                    axes=tuple(peer.get("axes", [])),
                )
                for peer in item.get("peers", [])
            )
            concept = PolicyConcept(
                semantic_key=str(item["semanticKey"]),
                name=str(item.get("name", "")),
                peers=peers,
                reference_urls=tuple(item.get("referenceUrls", [])),
            )
            concepts[normalize_key(concept.semantic_key)] = concept
    for pair in pairs:
        left, right = pair["concepts"]
        for center, peer in ((left, right), (right, left)):
            key = normalize_key(center["semanticKey"])
            concept = concepts.get(key) or PolicyConcept(
                center["semanticKey"], center["name"], ()
            )
            if not any(
                normalize_key(item.semantic_key) == normalize_key(peer["semanticKey"])
                for item in concept.peers
            ):
                concepts[key] = replace(
                    concept,
                    peers=(
                        *concept.peers,
                        PolicyPeer(
                            peer["semanticKey"],
                            peer["name"],
                            "CORE",
                            ("CURATED_COMPARISON_PAIR",),
                            tuple(pair["axes"]),
                        ),
                    ),
                )
    for key, concept in concepts.items():
        if concept.name:
            name = normalize_key(concept.name)
            aliases.setdefault(f"{key.partition(':')[0]}:{name}", concept)
            aliases.setdefault(name, concept)
    return Policy(
        version="+".join(sorted(versions)) or "none",
        technology_version="+".join(sorted(technology)) or "unspecified",
        concepts={**aliases, **concepts},
    )


def recommend(
    policy: Policy,
    *,
    center_key: str,
    center_name: str,
    headings: list[str] | None = None,
    document_concepts: list[dict] | None = None,
    limit: int = MAX_PEERS,
) -> list[Recommendation]:
    """Select curated peers or explicitly contrasted concepts in the document."""

    concept = policy.concept(center_key, center_name)
    center = normalize_key(center_key)
    ordered: list[Recommendation] = []
    seen: set[str] = set()

    for peer in concept.peers if concept else ():
        key = normalize_key(peer.semantic_key)
        if key == center or key in seen:
            continue
        seen.add(key)
        heading = next(
            (
                title
                for title in headings or ()
                if comparison_groups(title, {"center": center_name, "peer": peer.name})
            ),
            "",
        )
        ordered.append(
            Recommendation(
                semantic_key=peer.semantic_key,
                name=peer.name,
                priority=peer.priority,
                reason_codes=peer.reason_codes
                + (("SOURCE_COMPARISON_SECTION",) if heading else ()),
                axes=peer.axes,
                matched=bool(heading),
                source_heading=heading,
            )
        )

    if not concept and center:
        concepts = {
            normalize_key(node["semanticKey"]): node
            for node in document_concepts or ()
            if node.get("semanticKey") and node.get("name")
        }
        names = {key: node["name"] for key, node in concepts.items()}
        names[center] = center_name
        for heading in headings or ():
            related = set().union(
                *(
                    group
                    for group in comparison_groups(heading, names)
                    if center in group
                )
            )
            for key in sorted(related - seen - {center}):
                peer = concepts[key]
                seen.add(key)
                ordered.append(
                    Recommendation(
                        semantic_key=peer["semanticKey"],
                        name=peer["name"],
                        priority="SUPPLEMENTARY",
                        reason_codes=("SOURCE_COMPARISON_SECTION",),
                        axes=(),
                        matched=True,
                        source_heading=heading,
                    )
                )

    # Policy order is curated: keep it among equally ranked peers instead of
    # re-sorting by name, which would silently move LinkedList behind peers.
    indexed = list(enumerate(ordered))
    indexed.sort(
        key=lambda pair: (
            0 if pair[1].priority == "CORE" else 1,
            0 if pair[1].matched else 1,
            pair[0],
        )
    )
    return [item for _, item in indexed][:limit]
