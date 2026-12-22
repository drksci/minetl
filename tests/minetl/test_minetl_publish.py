"""S1.3: the Hub store adapter, the gate, editions, the changelog and the card data, all against the Hub fake."""

from __future__ import annotations

import hashlib
import io
import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hub_fake import Add, Delete, FakeHub

from minetl.cards.generate import generate
from minetl.cards.model import CardInputs, DatasetInfo
from minetl.core.editions import assemble_manifest, bump_data_version, diff_editions, next_edition_id
from minetl.core.errors import EditionError, GateRefusedError, StoreConflictError
from minetl.core.ids import Kind, Urn, to_urn
from minetl.core.paths import CHANGELOG, CURRENT, README, STATUS, card_path
from minetl.core.sourceinfo import SourceInfo
from minetl.core.status import Destination
from minetl.jobs.release import ReleaseRequest, TableInput, release_edition
from minetl.policy.gate import RedistributeGate, narrowest
from minetl.policy.ports import Gate, GateItem
from minetl.publish.config import CardText, PublishConfig, ShareAlike, load_config
from minetl.publish.edition import EditionPublisher
from minetl.publish.layout import store_location, table_location
from minetl.publish.staging import StagedFile, from_parquet
from minetl.publish.stores import HubStore, LocalStore
from minetl.services.hf import HfRepo
from minetl.sources.catalogue import load_source_infos

ROOT = Path(__file__).resolve().parents[2]
T0 = datetime(2026, 12, 22, 3, 0, tzinfo=UTC)
REGISTRY_ID, SOURCES_ID = "drksci/minetl", "drksci/minetl-sources"
SITES = Urn.parse("urn:minetl:table:registry/sites")
RAW = Urn.parse("urn:minetl:table:sources/au/qld/minocc/source")
HARM = Urn.parse("urn:minetl:table:sources/au/qld/minocc/harmonised")
NR_RAW = Urn.parse("urn:minetl:table:sources/au/xx/closed/source")


def info(source_id: str, *, redistribute: bool | None, evidence: str = "confirmed") -> SourceInfo:
    country, region, _ = source_id.split("_", 2)
    return SourceInfo(
        source_id=source_id,
        title=f"Title {source_id}",
        publisher="Publisher",
        country=country.upper(),
        country_name="Australia",
        admin1=f"{country.upper()}-{region.upper()}",
        admin1_name=region.upper(),
        kind="arcgis",
        licence="CC-BY-4.0",
        licence_evidence=evidence,
        attribution="© The State",
        redistribute=redistribute,
        entry_sha256=("ab" * 32),
    )


SOURCES = {
    "au_qld_minocc": info("au_qld_minocc", redistribute=True),
    "au_xx_closed": info("au_xx_closed", redistribute=False),
    "au_nsw_planned": info("au_nsw_planned", redistribute=True, evidence="inferred"),
}
CONFIG = PublishConfig(
    schema_version=1,
    datasets={"registry": REGISTRY_ID, "sources": SOURCES_ID},
    ops_bucket="drksci/minetl-ops",
    job="minetl-ingest",
    kinds={"registry": "materialised", "sources": "raw"},
    sources=("au_qld_minocc",),
    cards={
        "registry": CardText(title="minetl registry", about="One record a site."),
        "sources": CardText(title="minetl sources", about="As served."),
    },
)
CARDS = {"registry": ("minetl registry", "One record a site."), "sources": ("minetl sources", "As served.")}


def parquet(n: int, extra: bool = False) -> bytes:
    cols: dict[str, Any] = {"id": list(range(n)), "name": [f"n{i}" for i in range(n)]}
    if extra:
        cols["extra"] = [1.0] * n
    buf = io.BytesIO()
    pq.write_table(pa.Table.from_pydict(cols), buf)  # pyright: ignore[reportUnknownMemberType]
    return buf.getvalue()


def tables(n: int = 3, *, closed: bool = False, extra: bool = False) -> list[TableInput]:
    out = [
        TableInput(RAW, "source/au_qld_minocc/part-00000.parquet", parquet(n), "1"),
        TableInput(HARM, "harmonised/au_qld_minocc/part-00000.parquet", parquet(n, extra), "1"),
        TableInput(SITES, "registry/sites/part-00000.parquet", parquet(n), "1", source_ids=("au_qld_minocc",)),
    ]
    if closed:
        out.append(TableInput(NR_RAW, "source/au_xx_closed/part-00000.parquet", parquet(2), "1"))
    return out


def setup() -> tuple[FakeHub, EditionPublisher, RedistributeGate]:
    hub = FakeHub()
    repos: dict[str, HfRepo] = {}
    for name, rid in CONFIG.datasets.items():
        repos[name] = HfRepo(hub, rid, add_op=Add, delete_op=Delete)
        repos[name].ensure()
    return hub, EditionPublisher(repos), RedistributeGate(SOURCES)


def request(tbls: list[TableInput], now: datetime = T0, **kw: Any) -> ReleaseRequest:
    args: dict[str, Any] = {
        "sources": SOURCES,
        "config": CONFIG,
        "dataset_cards": CARDS,
        "catalogue_version": "cat1",
        "ontology_version": "0.14",
        "code_version": "abc1234",
        "libraries": {"cocoindex": "1.4.0"},
    }
    return ReleaseRequest(tables=tbls, now=now, **{**args, **kw})


def commits(hub: FakeHub) -> int:
    return sum(hub.commit_count(r) for r in (REGISTRY_ID, SOURCES_ID))


# ---------------------------------------------------------------------------------------------- gate


def test_gate_redistribute_only() -> None:
    gate = RedistributeGate(SOURCES)
    _: Gate = gate

    def verdict(sid: str, sensitivity: str | None = None) -> Destination:
        return gate.destination(GateItem(urn=to_urn(Kind.SOURCE, sid), sensitivity=sensitivity))

    assert verdict("au_qld_minocc") is Destination.PUBLIC
    assert verdict("au_nsw_planned") is Destination.PUBLIC  # inferred evidence does not gate (D109)
    assert verdict("au_xx_closed") is Destination.WITHHELD
    assert verdict("au_zz_unknown") is Destination.WITHHELD
    assert verdict("au_qld_minocc", "link_only") is Destination.LINK_ONLY
    assert verdict("au_qld_minocc", "mystery") is Destination.WITHHELD  # it only narrows
    assert gate.destination(GateItem(urn=SITES)) is Destination.WITHHELD  # not a source
    assert narrowest([Destination.PUBLIC, Destination.WITHHELD]) is Destination.WITHHELD
    assert gate.of_sources(["au_qld_minocc", "au_xx_closed"]) is Destination.WITHHELD
    assert gate.of_sources([]) is Destination.WITHHELD


def test_gate_policy_hash_follows_policy() -> None:
    a = RedistributeGate(SOURCES).policy_sha256
    flipped = {**SOURCES, "au_xx_closed": info("au_xx_closed", redistribute=True)}
    assert RedistributeGate(flipped).policy_sha256 != a
    assert RedistributeGate(SOURCES).policy_sha256 == a


def test_real_catalogue_gate_and_infos() -> None:
    infos = load_source_infos(ROOT / "catalog")
    assert infos["au_qld_minocc"].redistribute is True
    assert infos["au_qld_minocc"].admin1_name == "Queensland"
    assert RedistributeGate(infos).of_sources(["au_qld_minocc"]) is Destination.PUBLIC


def test_publisher_refuses_what_the_gate_did_not_pass() -> None:
    hub, publisher, _ = setup()
    bad = from_parquet(
        RAW, "source/au_qld_minocc/part-00000.parquet", parquet(1), destination=Destination.WITHHELD, schema_version="1"
    )
    good = from_parquet(
        SITES, "registry/sites/part-00000.parquet", parquet(1), destination=Destination.PUBLIC, schema_version="1"
    )
    manifest = assemble_manifest(
        edition="2026-12-22.1",
        created_at=T0,
        previous=None,
        files=[bad.entry(SOURCES_ID), good.entry(REGISTRY_ID)],
        sources={},
        catalogue_version="c",
        ontology_version="o",
        code_version="x",
        policy_sha256="p",
    )
    with pytest.raises(GateRefusedError):
        publisher.publish(manifest, [bad, good], {}, publisher.state())
    assert commits(hub) == 0


def test_withheld_source_never_reaches_the_hub() -> None:
    hub, publisher, gate = setup()
    out = release_edition(publisher=publisher, gate=gate, request=request(tables(closed=True)))
    assert out.withheld == (NR_RAW,)
    assert not any("au_xx_closed" in p for r in (REGISTRY_ID, SOURCES_ID) for p in hub.files(r))
    assert out.published is not None and out.published.manifest.withheld == (NR_RAW,)
    sources = json.loads(hub.files(REGISTRY_ID)[STATUS])["sources"]
    assert {s["id"]: s["status"] for s in sources}["au_xx_closed"] == "planned"


def test_registry_table_withheld_if_any_source_is() -> None:
    _, publisher, gate = setup()
    mixed = [
        *tables()[:2],
        TableInput(SITES, "registry/sites/part-00000.parquet", parquet(1), "1", ("au_qld_minocc", "au_xx_closed")),
    ]
    out = release_edition(publisher=publisher, gate=gate, request=request(mixed))
    assert SITES in out.withheld


def test_a_share_alike_table_goes_to_its_own_dataset_under_its_licence() -> None:
    osm_id = "drksci/minetl-osm"
    config = CONFIG.model_copy(
        update={
            "datasets": {**CONFIG.datasets, "osm": osm_id},
            "kinds": {**CONFIG.kinds, "osm": "materialised"},
            "share_alike": {"ODbL-1.0": ShareAlike(dataset="osm", hub_licence="odbl")},
        }
    )
    sources = {
        **SOURCES,
        "au_nat_osm": info("au_nat_osm", redistribute=True).model_copy(
            update={"licence": "ODbL-1.0", "attribution": "© OpenStreetMap contributors"}
        ),
    }
    hub = FakeHub()
    repos = {name: HfRepo(hub, rid, add_op=Add, delete_op=Delete) for name, rid in config.datasets.items()}
    for repo in repos.values():
        repo.ensure()
    near = TableInput(
        Urn.parse("urn:minetl:table:derived/geo/site-places"),
        "facets/geo/site-places/part-00000.parquet",
        parquet(2),
        "1",
        ("au_qld_minocc", "au_nat_osm"),
    )
    raw = TableInput(
        Urn.parse("urn:minetl:table:sources/au/nat/osm/source/places"),
        "source/au_nat_osm/places/part-00000.parquet",
        parquet(2),
        "1",
    )
    release_edition(
        publisher=EditionPublisher(repos),
        gate=RedistributeGate(sources),
        request=request([*tables(), raw, near], sources=sources, config=config,
                        dataset_cards={**CARDS, "osm": ("OSM places", "© OpenStreetMap contributors, ODbL.")}),
    )  # fmt: skip
    osm, registry = hub.files(osm_id), hub.files(REGISTRY_ID)
    assert near.path in osm and raw.path in osm and near.path not in registry and raw.path not in hub.files(SOURCES_ID)
    readme = osm[README].decode()
    assert "license: odbl" in readme and "© OpenStreetMap contributors" in readme and "au_qld_minocc" in readme
    assert "OpenStreetMap" not in registry[README].decode().split("## Licence and attribution")[1].split("## More")[0]
    manifest = json.loads(registry["editions/2026-12-22.1.json"])
    assert {f["repo"] for f in manifest["files"] if f["table"] == str(near.table)} == {osm_id}


# ---------------------------------------------------------------------------------------------- layout and editions


def test_layout_is_derived_from_urns() -> None:
    assert table_location(SITES) == ("registry", "registry/sites")
    assert table_location(HARM) == ("sources", "harmonised/au_qld_minocc")
    assert store_location(Urn.parse("urn:minetl:edition:2026-12-22.1")) == ("registry", "editions/2026-12-22.1.json")
    assert card_path(Urn.parse("urn:minetl:source:au/qld/minocc")) == "cards/urn:minetl:source:au/qld/minocc.json"
    with pytest.raises(EditionError):
        table_location(Urn.parse("urn:minetl:table:sources/au/qld/minocc/weird"))
    with pytest.raises(EditionError):
        table_location(Urn.parse("urn:minetl:table:elsewhere/x"))


def test_first_edition_layout_tags_and_pointer() -> None:
    hub, publisher, gate = setup()
    out = release_edition(publisher=publisher, gate=gate, request=request(tables()))
    result = out.published
    assert result is not None and out.edition == "2026-12-22.1" and not out.unchanged
    reg, src = hub.files(REGISTRY_ID), hub.files(SOURCES_ID)
    assert set(src) == {
        "source/au_qld_minocc/part-00000.parquet",
        "harmonised/au_qld_minocc/part-00000.parquet",
        README,
        CHANGELOG,
        "assets/lineage.svg",
        "badge/edition.json",
        "badge/rows.json",
        "badge/version.json",
    }
    assert {
        "registry/sites/part-00000.parquet",
        README,
        CHANGELOG,
        STATUS,
        CURRENT,
        "editions/2026-12-22.1.json",
    } <= set(reg)
    assert card_path(Urn.parse("urn:minetl:dataset:registry")) in reg
    pointer = json.loads(reg[CURRENT])
    assert len(reg[CURRENT]) < 1000  # DL2: the pointer stays small; the manifest it names is immutable
    assert pointer["manifest_sha256"] == hashlib.sha256(reg["editions/2026-12-22.1.json"]).hexdigest()
    assert json.loads(reg["editions/2026-12-22.1.json"])["commits"] == pointer["commits"]
    assert (
        pointer["data_version"] == "1.0.0" and pointer["commits"][SOURCES_ID] == hub.repos[SOURCES_ID].branches["main"]
    )
    assert all(hub.repos[r].tags["2026-12-22.1"] == hub.repos[r].branches["main"] for r in (REGISTRY_ID, SOURCES_ID))
    # one data commit per repository, then the manifest commit in the registry
    assert hub.commit_count(SOURCES_ID) == 1 and hub.commit_count(REGISTRY_ID) == 2
    assert result.changed == (SOURCES_ID, REGISTRY_ID)


def test_second_run_with_no_change_commits_nothing() -> None:
    hub, publisher, gate = setup()
    release_edition(publisher=publisher, gate=gate, request=request(tables()))
    before = (len(hub.calls), {r: dict(hub.repos[r].branches) for r in hub.repos})
    again = release_edition(
        publisher=publisher, gate=gate, request=request(tables(), now=T0 + timedelta(days=7), code_version="def")
    )
    assert again.unchanged and again.published is None
    assert (len(hub.calls), {r: dict(hub.repos[r].branches) for r in hub.repos}) == before


def test_changed_data_makes_edition_2_and_a_changelog() -> None:
    hub, publisher, gate = setup()
    release_edition(publisher=publisher, gate=gate, request=request(tables(3)))
    second = release_edition(publisher=publisher, gate=gate, request=request(tables(5), now=T0 + timedelta(hours=1)))
    assert second.edition == "2026-12-22.2" and second.published is not None
    m = second.published.manifest
    assert m.previous == "2026-12-22.1" and m.data_version == "1.0.1"
    log = hub.files(REGISTRY_ID)[CHANGELOG].decode()
    assert log.index("2026-12-22.2") < log.index("2026-12-22.1")  # newest first
    assert "`registry/sites`: +2 rows (3 to 5)." in log
    assert "First edition" in log
    sources_log = hub.files(SOURCES_ID)[CHANGELOG].decode()
    assert "registry/sites" not in sources_log and "sources/au/qld/minocc/source" in sources_log
    assert hub.repos[REGISTRY_ID].tags.keys() >= {"2026-12-22.1", "2026-12-22.2"}
    # the older manifest is untouched
    assert json.loads(hub.files(REGISTRY_ID, "2026-12-22.1")[CURRENT])["edition"] == "2026-12-22.1"


def test_added_column_is_minor_and_removed_table_is_major() -> None:
    hub, publisher, gate = setup()
    release_edition(publisher=publisher, gate=gate, request=request(tables(3)))
    minor = release_edition(
        publisher=publisher, gate=gate, request=request(tables(3, extra=True), now=T0 + timedelta(hours=1))
    )
    assert minor.published and minor.published.manifest.data_version == "1.1.0"
    assert "Columns added to `sources/au/qld/minocc/harmonised`: extra." in hub.files(SOURCES_ID)[CHANGELOG].decode()
    major = release_edition(
        publisher=publisher, gate=gate, request=request(tables(3, extra=True)[:2], now=T0 + timedelta(hours=2))
    )
    assert major.published and major.published.manifest.data_version == "2.0.0"
    assert "registry/sites/part-00000.parquet" not in hub.files(REGISTRY_ID)  # a managed file the edition dropped


def test_edition_ids_and_diff_units() -> None:
    assert next_edition_id(T0.date(), []) == "2026-12-22.1"
    assert next_edition_id(T0.date(), ["2026-12-22.1", "2026-12-22.9", "2026-12-21.4"]) == "2026-12-22.10"
    assert (
        bump_data_version(
            None,
            diff_editions(
                None,
                assemble_manifest(
                    edition="2026-12-22.1",
                    created_at=T0,
                    previous=None,
                    files=[],
                    sources={},
                    catalogue_version="c",
                    ontology_version="o",
                    code_version="x",
                    policy_sha256="p",
                ),
            ),
        )
        == "1.0.0"
    )
    with pytest.raises(ValueError, match="UTC"):
        assemble_manifest(
            edition="2026-12-22.1",
            created_at=datetime(2026, 1, 1),
            previous=None,
            files=[],
            sources={},
            catalogue_version="c",
            ontology_version="o",
            code_version="x",
            policy_sha256="p",
        )


# ---------------------------------------------------------------------------------------------- concurrency


def test_stale_parent_is_a_conflict_and_the_pointer_does_not_move() -> None:
    hub, publisher, gate = setup()

    def move_sources(h: FakeHub, repo_id: str) -> None:
        if repo_id == SOURCES_ID and h.before_commit is not None:
            h.before_commit = None
            repo = h.repos[SOURCES_ID]
            repo.branches["main"] = repo.new({"elsewhere.txt": b"x"}, "other writer")

    hub.before_commit = move_sources
    with pytest.raises(StoreConflictError):
        release_edition(publisher=publisher, gate=gate, request=request(tables()))
    assert CURRENT not in hub.files(REGISTRY_ID) and not hub.repos[REGISTRY_ID].tags
    # a rerun sees the new head, completes the edition, and removes only managed files
    out = release_edition(publisher=publisher, gate=gate, request=request(tables()))
    assert out.published is not None and CURRENT in hub.files(REGISTRY_ID)
    assert "elsewhere.txt" not in hub.files(SOURCES_ID)


def test_held_edition_goes_to_a_branch_and_moves_nothing() -> None:
    hub, publisher, gate = setup()
    release_edition(publisher=publisher, gate=gate, request=request(tables(3)))
    held = release_edition(
        publisher=publisher,
        gate=gate,
        request=request(tables(9), now=T0 + timedelta(hours=1), held=True, held_reason="row drop"),
    )
    assert held.published and held.published.revision == "held-2026-12-22.2" and held.published.held
    assert json.loads(hub.files(REGISTRY_ID)[CURRENT])["edition"] == "2026-12-22.1"
    assert "2026-12-22.2" not in hub.repos[REGISTRY_ID].tags
    assert "editions/2026-12-22.2.json" in hub.files(REGISTRY_ID, "held-2026-12-22.2")
    assert hub.repos[SOURCES_ID].branches["main"] == hub.repos[SOURCES_ID].tags["2026-12-22.1"]
    # the held id is taken: the next edition skips it
    nxt = release_edition(publisher=publisher, gate=gate, request=request(tables(4), now=T0 + timedelta(hours=2)))
    assert nxt.edition == "2026-12-22.3"


# ---------------------------------------------------------------------------------------------- stores


def test_stores_share_addresses_and_refuse_conflicts(tmp_path: Path) -> None:
    hub, publisher, _ = setup()
    data = parquet(2)
    for store in (LocalStore(tmp_path), HubStore(publisher._repos)):  # pyright: ignore[reportPrivateUsage]
        digest = store.write(HARM, data)
        assert store.write(HARM, data) == digest and store.hash(HARM) == digest and store.read(HARM) == data
        assert store.hash(RAW) is None
        with pytest.raises(StoreConflictError):
            store.write(HARM, parquet(3))
        assert list(store.list(Urn.parse("urn:minetl:table:sources/au/qld"))) == [HARM]
    assert hub.commit_count(SOURCES_ID) == 1  # the repeat write made no commit


# ---------------------------------------------------------------------------------------------- cards


def card_inputs(hub: FakeHub) -> CardInputs:
    _, publisher, gate = setup()
    out = release_edition(publisher=publisher, gate=gate, request=request(tables(4)))
    assert out.published is not None
    m = out.published.manifest.model_copy(update={"commits": {}})
    return CardInputs(
        manifest=m,
        datasets=tuple(
            DatasetInfo(name=n, repo=CONFIG.datasets[n], title=CARDS[n][0], about=CARDS[n][1], kind=CONFIG.kinds[n])
            for n in CARDS
        ),
        sources=tuple(SOURCES.values()),
    )


def test_card_bytes_are_identical_for_identical_inputs() -> None:
    inputs = card_inputs(FakeHub())
    first, second = generate(inputs), generate(inputs.model_copy(deep=True))
    assert first == second
    readme = first["registry"][README].decode()
    assert readme.startswith("---\n") and "license: other" in readme and "assets/lineage.svg" in readme
    assert "registry/sites/*.parquet" in readme and "| confirmed |" in readme
    assert "drksci.com/dossier/minetl/editions/" not in readme  # only run links are pages; none here
    assert re.search(r"Edition \| `2026-12-22.1`", readme)


def test_changelog_text_from_a_diff() -> None:
    hub, publisher, gate = setup()
    release_edition(publisher=publisher, gate=gate, request=request(tables(3)))
    release_edition(
        publisher=publisher, gate=gate, request=request(tables(3, closed=True), now=T0 + timedelta(hours=1))
    )
    log = hub.files(SOURCES_ID)[CHANGELOG].decode()
    assert "Withheld by the gate: sources/au/xx/closed/source." in log


# The Worker's readers, mirrored from apps/minetl/src/lib/{card,manifest}.ts on claude/minetl-landing.
def worker_parse_card(obj: dict[str, Any], urn: str) -> None:
    assert obj["urn"] == urn
    assert obj.get("summary") is None or isinstance(obj["summary"], str)
    assert isinstance(obj.get("facts", []), list)
    for fact in cast("list[dict[str, Any]]", obj.get("facts", [])):
        assert isinstance(fact["label"], str) and isinstance(fact["value"], str)


def worker_parse_manifest(obj: dict[str, Any]) -> None:
    assert obj["product"] == "minetl"
    assert obj["generated_at"] is None or isinstance(obj["generated_at"], str)
    edition = re.compile(r"^\d{4}-\d{2}-\d{2}\.[1-9]\d*$")
    for s in obj["sources"]:
        assert all(
            isinstance(s[k], str) and s[k]
            for k in ("id", "urn", "name", "publisher", "kind", "licence", "country_name")
        )
        assert Urn.parse(s["urn"]).kind is Kind.SOURCE and s["urn"] == str(to_urn(Kind.SOURCE, s["id"]))
        assert re.fullmatch(r"[A-Z]{2}", s["country"])
        assert s["admin1"] is None or re.fullmatch(rf"{s['country']}-[A-Z0-9]{{1,3}}", s["admin1"])
        assert (s["admin1"] is None) == (s["admin1_name"] is None)
        assert s["status"] in ("planned", "in_progress", "live", "failed")
        assert s["edition"] is None or edition.match(s["edition"])
        assert s["rows"] is None or (isinstance(s["rows"], int) and s["rows"] >= 0)
        assert s["updated"] is None or isinstance(s["updated"], str)
    for d in obj["datasets"]:
        assert Urn.parse(d["urn"]).kind is Kind.DATASET and d["kind"] in ("raw", "materialised")
        assert d["status"] in ("planned", "in_progress", "live", "failed") and (
            d["edition"] is None or edition.match(d["edition"])
        )


def test_card_json_matches_the_worker_schema() -> None:
    inputs = card_inputs(FakeHub())
    reg = generate(inputs)["registry"]
    worker_parse_manifest(json.loads(reg[STATUS]))
    status = json.loads(reg[STATUS])
    by_id = {s["id"]: s for s in status["sources"]}
    assert by_id["au_qld_minocc"]["status"] == "live" and by_id["au_qld_minocc"]["rows"] == 4
    assert by_id["au_qld_minocc"]["edition"] == "2026-12-22.1" and by_id["au_nsw_planned"]["status"] == "planned"
    cards = {p: json.loads(b) for p, b in reg.items() if p.startswith("cards/")}
    assert {"dataset", "table", "source", "edition"} == {c["kind"] for c in cards.values()}
    for path, card in cards.items():
        urn = card["urn"]
        assert path == card_path(Urn.parse(urn))
        worker_parse_card(card, urn)
    assert len(cards) == 2 + 3 + len(SOURCES) + 1  # datasets, tables, sources, the edition
    table = cards[card_path(HARM)]
    assert [c["name"] for c in table["columns"]] == ["id", "name"]
    assert any(f == {"label": "Rows", "value": "4"} for f in table["facts"])


def test_publish_config_file_loads() -> None:
    cfg = load_config(ROOT / "catalog" / "minetl" / "publish.yaml")
    assert cfg.repo_id("registry") == "drksci/minetl" and cfg.dataset_of("drksci/minetl-sources") == "sources"
    assert cfg.job == "minetl-ingest" and cfg.ops_bucket == "drksci/minetl-ops"


def test_manifest_round_trips_through_json() -> None:
    inputs = card_inputs(FakeHub())
    text = inputs.manifest.model_dump_json()
    assert type(inputs.manifest).model_validate_json(text) == inputs.manifest
    _: StagedFile | None = None
