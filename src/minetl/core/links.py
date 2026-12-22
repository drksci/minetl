"""How a document, record or place is tied to a site: the `link_level` and the method that found it (D160).

Only `site` and `group` links say a thing is *about* the site. A `field` link says it is about the district the site
lies in; a `region` link says it covers a wide area. A footprint (a bounding polygon) can never support a site link.
"""

from __future__ import annotations

from enum import StrEnum


class LinkLevel(StrEnum):
    SITE = "site"
    GROUP = "group"
    FIELD = "field"
    REGION = "region"

    @property
    def about_the_site(self) -> bool:
        return self in (LinkLevel.SITE, LinkLevel.GROUP)


class LinkMethod(StrEnum):
    """Methods in order of how much each can be trusted (D160)."""

    KEY = "key"  # the publisher's own cross-reference (the MINOCC database's Biblio and Company reports)
    TITLE_PHRASE = "title_phrase"
    PERMIT = "permit"
    PERMIT_NAME = "permit_name"  # filed under a tenement that covers the site, and it names the site
    NAME_AREA = "name_area"
    NAME_POSITION = "name_position"  # the same name, and the record lies close to the site
    POSITION = "position"  # a point or polygon contains or lies near the site
    FOOTPRINT = "footprint"


# The highest level a method may claim. A name alone never says a record is about the site (a district and its chief
# mine share a name); only a key, a position or a model's `about` judgement does.
# Footprint never supports a site link and is ignored over 1,000 km2.
MAX_LEVEL: dict[LinkMethod, LinkLevel] = {
    LinkMethod.KEY: LinkLevel.SITE,
    LinkMethod.TITLE_PHRASE: LinkLevel.FIELD,  # sampled on the exemplars: 1 of 80 name links was about the site
    LinkMethod.PERMIT: LinkLevel.FIELD,
    LinkMethod.PERMIT_NAME: LinkLevel.SITE,  # two independent ties: the tenure and the name
    LinkMethod.NAME_AREA: LinkLevel.FIELD,
    LinkMethod.NAME_POSITION: LinkLevel.SITE,
    LinkMethod.POSITION: LinkLevel.SITE,
    LinkMethod.FOOTPRINT: LinkLevel.FIELD,
}
_ORDER = (LinkLevel.SITE, LinkLevel.GROUP, LinkLevel.FIELD, LinkLevel.REGION)
FOOTPRINT_IGNORED_KM2 = 1000.0


def clamp(method: LinkMethod, level: LinkLevel) -> LinkLevel:
    """The level a method may actually claim: never higher (closer to the site) than its ceiling."""
    return _ORDER[max(_ORDER.index(level), _ORDER.index(MAX_LEVEL[method]))]
