"""Build the map page.

The page runs scripts in a frame that can reach the app, so it must never hold report
text or anything a model or a user wrote. It takes only MapPoint values. It loads
only the files listed here, each pinned by hash, and building it fails otherwise.
"""

from collections.abc import Sequence
from html import escape
from html.parser import HTMLParser

import folium
from branca.element import Element

from floodline.schemas import Urgency
from floodline.ui.view import MapPoint, point_summary, urgency_word

_CEBU = (10.33, 123.90)

# URL to subresource integrity hash, in load order
_SCRIPTS = {
    "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js": (
        "sha384-cxOPjt7s7Iz04uaHJceBmS+qpjv2JkIHNVcuOrM+YHwZOmJGBXI00mdUXEq65HTH"
    ),
    "https://code.jquery.com/jquery-3.7.1.min.js": (
        "sha384-1H217gwSVyLSIfaLxHbE7dRb3v4mYCKbpQvzx0cegeju1MVsGrX5xXxAvs/HgeFs"
    ),
}
_STYLES = {
    "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css": (
        "sha384-sHL9NAb7lN7rfvG5lfHpm643Xkcjzp4jFvuavGOndn6pjVqS6ny56CAt3nsEVT4H"
    ),
}

# Background and text colour. The marker also names the level.
_COLOURS = {
    Urgency.CRITICAL: ("#a50f15", "#ffffff"),
    Urgency.HIGH: ("#a63603", "#ffffff"),
    Urgency.MEDIUM: ("#fed976", "#000000"),
    Urgency.LOW: ("#08519c", "#ffffff"),
    None: ("#525252", "#ffffff"),
}


class _AssetCheck(HTMLParser):
    """Raise on any script or stylesheet link that is not pinned above."""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and "src" in values:
            allowed, url = _SCRIPTS, values["src"]
        elif tag == "link":
            allowed, url = _STYLES, values.get("href")
        else:
            return
        if (
            url not in allowed
            or values.get("integrity") != allowed[url]
            or values.get("crossorigin") != "anonymous"
        ):
            raise ValueError("the map page would load a file that is not pinned")


def check_assets(page_html: str) -> None:
    """Raise ValueError if the page loads anything that is not pinned."""
    checker = _AssetCheck()
    checker.feed(page_html)
    checker.close()


def _asset_tags() -> str:
    tags = [
        f'<script src="{url}" integrity="{digest}" crossorigin="anonymous"></script>'
        for url, digest in _SCRIPTS.items()
    ]
    tags += [
        f'<link rel="stylesheet" href="{url}" integrity="{digest}" '
        'crossorigin="anonymous"/>'
        for url, digest in _STYLES.items()
    ]
    return "\n".join(tags)


def map_html(points: Sequence[MapPoint]) -> str:
    """Return a full HTML page with one marker per point."""
    page = folium.Map(location=_CEBU, zoom_start=11)
    # Set on this map only: folium's own lists and icon stylesheet are left out
    page.default_js = []
    page.default_css = []
    page.glyphicons_css = ""
    page.get_root().header.add_child(Element(_asset_tags()), name="floodline_assets")
    for point in points:
        background, colour = _COLOURS[point.highest]
        label = f"{urgency_word(point.highest)}: {point.count}"
        summary = point_summary(point)
        folium.Marker(
            location=(point.latitude, point.longitude),
            tooltip=folium.Tooltip(escape(summary)),
            popup=folium.Popup(escape(summary), max_width=300),
            icon=folium.DivIcon(
                html=(
                    f'<div style="background:{background};color:{colour};'
                    "border:2px solid #000;border-radius:4px;text-align:center;"
                    'font:bold 12px sans-serif;line-height:20px;white-space:nowrap">'
                    f"{escape(label)}</div>"
                ),
                icon_size=(120, 24),
                icon_anchor=(60, 12),
                class_name="floodline-marker",
            ),
        ).add_to(page)
    if len(points) > 1:
        page.fit_bounds([(p.latitude, p.longitude) for p in points])
    rendered = page.get_root().render()
    check_assets(rendered)
    return rendered
