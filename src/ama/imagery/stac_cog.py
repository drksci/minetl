"""The `stac_cog` adapter (SPEC-IMAGERY section 2): any STAC API whose assets are COGs readable over HTTP range
requests (both Digital Earth Australia collections). Search with pystac-client, windowed reads with rasterio.

Both libraries are in the optional `imagery` dependency group and imported only when used. Reading is polite: range
requests on a public bucket, GDAL's own retries with a delay, no directory listing, an honest user agent; the
concurrency cap is the caller's (ama.imagery.capture).
"""

from __future__ import annotations

from datetime import date

from .port import Scene, properties_hash, write_cog

GDAL_ENV = {
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.TIF,.tiff",
    "GDAL_HTTP_MAX_RETRY": "4",
    "GDAL_HTTP_RETRY_DELAY": "3",
    "GDAL_HTTP_USERAGENT": "ama-imagery/0.1 (open-data research; range reads)",
    "AWS_NO_SIGN_REQUEST": "YES",
    "VSI_CACHE": "TRUE",
}


def rewrite(href: str, rules: dict) -> str:
    for old, new in (rules or {}).items():
        if href.startswith(old):
            return new + href[len(old) :]
    return href


class StacCogSource:
    def __init__(self, source_id: str, cfg: dict, client=None):
        self.id = source_id
        self.cfg = cfg
        self._client = client  # injected in tests; opened lazily otherwise
        self.searches = 0
        self.reads = 0

    def client(self):
        if self._client is None:
            import pystac_client

            self._client = pystac_client.Client.open(self.cfg["stac_url"])
        return self._client

    def scene(self, item: dict) -> Scene | None:
        """A provider item as a Scene, or None when a band asset the config names is missing."""
        props = item.get("properties", {})
        assets = item.get("assets", {})
        hrefs = {}
        for band, asset in self.cfg["bands"].items():
            if asset not in assets:
                return None
            hrefs[band] = rewrite(assets[asset]["href"], self.cfg.get("href_rewrite"))
        self_link = next(
            (ln["href"] for ln in item.get("links", []) if ln.get("rel") == "self"),
            f"{self.cfg['stac_url'].rstrip('/')}/collections/{item.get('collection')}/items/{item['id']}",
        )
        acquired = props.get("datetime") or props.get("start_datetime")
        return Scene(
            source_id=self.id,
            collection=item.get("collection", ""),
            item_id=item["id"],
            item_href=self_link,
            acquired_at=str(acquired),
            platform=str(props.get("platform", "")),
            instrument=",".join(props.get("instruments") or []) or str(props.get("instrument", "")),
            gsd_m=float(props.get("gsd") or self.cfg["gsd_m"]),
            cloud_cover=props.get("eo:cloud_cover"),
            bounds=tuple(float(x) for x in item["bbox"]),
            assets=hrefs,
            properties_hash=properties_hash(item),
        )

    def search(self, bounds, start: date, end: date):
        """One search over a bounding box and date range (the caller searches once per cell, never per site)."""
        self.searches += 1
        found = self.client().search(
            collections=list(self.cfg["collections"]),
            bbox=list(bounds),
            datetime=f"{start.isoformat()}T00:00:00Z/{end.isoformat()}T23:59:59Z",
            max_items=self.cfg.get("max_items_per_search", 2000),
        )
        for item in found.items_as_dicts():
            sc = self.scene(item)
            if sc is not None:
                yield sc

    def read(self, scene: Scene, centre, size_m: float, bands: list[str]) -> bytes:
        """The chip: aligned to the first band's pixel grid; other bands resampled (nearest) onto it."""
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.warp import transform as warp
        from rasterio.windows import Window, from_bounds

        self.reads += 1
        with rasterio.Env(**GDAL_ENV):
            with rasterio.open(scene.assets[bands[0]]) as src:
                xs, ys = warp("EPSG:4326", src.crs, [centre[0]], [centre[1]])
                res = src.res[0]
                n = int(round(size_m / res))
                col0 = int(round((xs[0] - size_m / 2 - src.transform.c) / res))
                row0 = int(round((src.transform.f - (ys[0] + size_m / 2)) / abs(src.transform.e)))
                window = Window(col0, row0, n, n)
                transform = src.window_transform(window)
                crs = src.crs
                first = src.read(1, window=window, boundless=True, fill_value=0)
            left, top = transform.c, transform.f
            box = (left, top - n * res, left + n * res, top)
            arrays = [first]
            for band in bands[1:]:
                with rasterio.open(scene.assets[band]) as s:
                    arrays.append(
                        s.read(
                            1,
                            window=from_bounds(*box, transform=s.transform),
                            out_shape=(n, n),
                            boundless=True,
                            fill_value=0,
                            resampling=Resampling.nearest,
                        )
                    )
        return write_cog(arrays, crs, transform, bands)
