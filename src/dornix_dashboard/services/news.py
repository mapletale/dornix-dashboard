# -*- coding: utf-8 -*-
"""Background RSS poller. Exposes .items as a list of (source, title)."""
import threading
import time
import xml.etree.ElementTree as ElementTree

from dornix_dashboard import config
from dornix_dashboard.core.i18n import _
from dornix_dashboard.core.compat import string_types, to_text
from dornix_dashboard.core.utils import get_logger
from dornix_dashboard.services.network import fetch_url

log = get_logger("News")

# After a round where every feed failed, try again sooner.
RETRY_AFTER_FAILURE_SEC = 120


def _local(tag):
    """Tag name without its namespace: Atom feeds put every element in
    {http://www.w3.org/2005/Atom}, which ".//entry" never matched."""
    if not isinstance(tag, string_types):
        return u""
    return to_text(tag).rsplit(u"}", 1)[-1]


def parse_feed(raw, limit):
    """Headline texts from RSS or Atom bytes."""
    # Bytes go to the parser as they are, so a feed that declares
    # windows-1251 is decoded as such instead of being forced to UTF-8.
    root = ElementTree.fromstring(raw)
    nodes = [node for node in root.iter()
             if _local(node.tag) in ("item", "entry")]
    titles = []
    for node in nodes:
        if len(titles) >= limit:
            break
        for child in node:
            if _local(child.tag) == "title":
                text = to_text(u"".join(child.itertext())).strip()
                if text:
                    titles.append(u" ".join(text.split()))
                break
    return titles


class NewsWorker(object):
    def __init__(self):
        self.items = []
        # Kept per feed as well as flattened: the screen decides how many
        # to show once it knows its own height, and it can only share the
        # space out fairly if it knows which feed each headline came from.
        self.by_source = []
        self.headlines = u""
        self.error = None
        self.updated_at = None

        if not config.NEWS_ENABLED:
            return
        thread = threading.Thread(target=self._loop)
        thread.daemon = True
        thread.start()

    def _source_name(self, url):
        try:
            host = url.split("//", 1)[-1].split("/", 1)[0]
            parts = [p for p in host.split(".") if p not in ("www", "feeds", "rss")]
            return parts[0].upper()[:6] if parts else "RSS"
        except Exception:
            return "RSS"

    def _loop(self):
        while True:
            try:
                collected = self.update_once()
            except Exception:
                # The thread must outlive a surprise in a feed or a setting.
                log.exception("News update failed")
                collected = []
            if collected:
                time.sleep(config.NEWS_REFRESH_SEC)
            else:
                time.sleep(min(RETRY_AFTER_FAILURE_SEC,
                               config.NEWS_REFRESH_SEC))

    def update_once(self):
        """Read every feed once. Returns the headlines found."""
        collected = []
        by_source = []
        failures = []

        for url in config.RSS_FEEDS or []:
            source = self._source_name(url)
            raw = fetch_url(url)
            if not raw:
                failures.append(source)
                continue
            try:
                from_this_feed = []
                for text in parse_feed(raw, config.NEWS_FETCH_PER_FEED):
                    if len(text) > config.NEWS_TITLE_MAX_CHARS:
                        text = text[:config.NEWS_TITLE_MAX_CHARS - 3] + u"..."
                    from_this_feed.append((source, text))

                if from_this_feed:
                    by_source.append(from_this_feed)
                collected.extend(from_this_feed)
            except Exception as exc:
                log.warning("Could not parse %s: %s", source, exc)
                failures.append(source)

        if collected or not self.items:
            # A round where everything failed keeps the last headlines
            # on screen rather than blanking them.
            self.items = collected
            self.by_source = by_source
        if collected:
            self.updated_at = time.time()
        self.error = (_(u"No response from: {sources}").format(
            sources=u", ".join(failures)) if failures and not collected else None)
        self.headlines = u"\n".join(u"- %s (%s)" % (t, s)
                                    for s, t in self.items)
        return collected
