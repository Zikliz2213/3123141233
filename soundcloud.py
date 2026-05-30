"""
SoundCloud API wrapper (unofficial)
Extracts client_id from SoundCloud's JS bundles and uses internal API v2
"""
import re
import logging
import asyncio
from typing import Optional, Dict, Any, List

import httpx

logger = logging.getLogger("soundcloud")

# Global client_id cache
_CLIENT_ID: Optional[str] = None

_ASSETS_SCRIPTS_RE = re.compile(r'src="(https://a-v2\.sndcdn\.com/assets/[^"]+\.js)"')
_CLIENT_ID_RE = re.compile(r'client_id:"([^"]+)"')

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/125.0.0.0 Safari/537.36"
)

HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://soundcloud.com/",
    "Origin": "https://soundcloud.com",
}

SC_API = "https://api-v2.soundcloud.com"


async def _generate_client_id() -> str:
    """Scrape a valid client_id from SoundCloud's JS bundles."""
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=20) as client:
        r = await client.get("https://soundcloud.com")
        r.raise_for_status()
        scripts = _ASSETS_SCRIPTS_RE.findall(r.text)
        if not scripts:
            raise RuntimeError("No SoundCloud asset scripts found")
        
        for url in reversed(scripts):
            r2 = await client.get(url)
            r2.raise_for_status()
            m = _CLIENT_ID_RE.search(r2.text)
            if m:
                cid = m.group(1)
                logger.info(f"Generated client_id: {cid[:8]}...")
                return cid
        raise RuntimeError("Could not extract client_id from scripts")


async def get_client_id() -> str:
    global _CLIENT_ID
    if _CLIENT_ID is None:
        _CLIENT_ID = await _generate_client_id()
    return _CLIENT_ID


async def refresh_client_id() -> str:
    global _CLIENT_ID
    _CLIENT_ID = None
    return await get_client_id()


async def sc_request(path: str, params: dict) -> dict:
    """Make a request to SoundCloud API v2 with automatic client_id retry."""
    cid = await get_client_id()
    params["client_id"] = cid
    
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=15) as client:
        r = await client.get(f"{SC_API}{path}", params=params)
        if r.status_code == 401:
            cid = await refresh_client_id()
            params["client_id"] = cid
            r = await client.get(f"{SC_API}{path}", params=params)
        r.raise_for_status()
        return r.json()


def format_artwork(url: Optional[str], size: str = "t500x500") -> Optional[str]:
    """Upscale artwork URL to desired size."""
    if not url:
        return None
    return url.replace("-large", f"-{size}")


def format_track(t: dict) -> dict:
    """Format a raw SoundCloud track dict."""
    user = t.get("user") or {}
    return {
        "id": t.get("id"),
        "title": t.get("title", "Unknown"),
        "artist": user.get("username", "Unknown"),
        "artwork_url": format_artwork(t.get("artwork_url")),
        "duration": t.get("full_duration") or t.get("duration", 0),
        "permalink_url": t.get("permalink_url"),
        "playback_count": t.get("playback_count"),
        "likes_count": t.get("likes_count"),
        "streamable": t.get("streamable", False),
        "genre": t.get("genre"),
    }


def _track_needs_resolve(t: dict) -> bool:
    """True if track stub lacks metadata and needs a full fetch."""
    if not t or not t.get("id"):
        return False
    title = t.get("title")
    return not title or title == "Unknown" or not t.get("user")


async def resolve_track(t: Optional[dict]) -> Optional[dict]:
    """Resolve playlist track entry to full track metadata."""
    if not t or not isinstance(t, dict):
        return None
    if isinstance(t.get("track"), dict):
        t = t["track"]
    if not t.get("id"):
        return None
    if not _track_needs_resolve(t):
        return format_track(t)
    try:
        full = await sc_request(f"/tracks/{t['id']}", {})
        return format_track(full)
    except Exception as e:
        logger.warning(f"Could not resolve track {t.get('id')}: {e}")
        return None


async def search_tracks(query: str, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Search for tracks on SoundCloud."""
    data = await sc_request("/search/tracks", {
        "q": query,
        "limit": limit,
        "offset": offset,
    })
    tracks = [format_track(t) for t in data.get("collection", [])]
    return {
        "tracks": tracks,
        "total_results": data.get("total_results"),
        "next_href": data.get("next_href"),
    }


async def get_trending(genre: str = "all-music", limit: int = 20) -> List[dict]:
    """Get trending tracks."""
    data = await sc_request("/charts", {
        "kind": "trending",
        "genre": f"soundcloud:genres:{genre}",
        "limit": limit,
    })
    tracks = []
    for item in data.get("collection", []):
        t = item.get("track")
        if t:
            tracks.append(format_track(t))
    return tracks


def format_album(p: dict) -> dict:
    """Format a SoundCloud playlist/album."""
    user = p.get("user") or {}
    return {
        "id": p.get("id"),
        "title": p.get("title", "Unknown"),
        "artist": user.get("username", "Unknown"),
        "artwork_url": format_artwork(p.get("artwork_url")),
        "track_count": p.get("track_count") or len(p.get("tracks") or []),
        "duration": p.get("duration", 0),
        "permalink_url": p.get("permalink_url"),
    }


async def search_albums(query: str, limit: int = 20, offset: int = 0) -> Dict[str, Any]:
    """Search SoundCloud playlists/albums."""
    data = await sc_request("/search/playlists", {
        "q": query,
        "limit": limit,
        "offset": offset,
    })
    albums = [format_album(p) for p in data.get("collection", [])]
    return {
        "albums": albums,
        "total_results": data.get("total_results"),
    }


async def get_featured_albums(limit: int = 16) -> List[dict]:
    """Get featured albums/playlists from SoundCloud."""
    data = await sc_request("/search/playlists", {
        "q": "album",
        "limit": limit,
        "offset": 0,
    })
    return [format_album(p) for p in data.get("collection", [])]


async def get_album(playlist_id: int) -> Dict[str, Any]:
    """Get album/playlist with fully resolved tracks."""
    data = await sc_request(f"/playlists/{playlist_id}", {})
    tracks: List[dict] = []
    seen_ids = set()
    offset = 0

    while True:
        page = await sc_request(f"/playlists/{playlist_id}/tracks", {
            "limit": 50,
            "offset": offset,
        })
        collection = page.get("collection") or []
        if not collection:
            break
        resolved_batch = await asyncio.gather(*(resolve_track(item) for item in collection))
        for resolved in resolved_batch:
            if resolved and resolved.get("id") and resolved["id"] not in seen_ids:
                seen_ids.add(resolved["id"])
                tracks.append(resolved)
        offset += len(collection)
        if len(collection) < 50:
            break

    return {**format_album(data), "tracks": tracks}


async def get_stream_url(track_id: int) -> Optional[str]:
    """Get the direct stream URL for a track."""
    cid = await get_client_id()
    
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True, timeout=15) as client:
        # Get track info
        r = await client.get(f"{SC_API}/tracks/{track_id}", params={"client_id": cid})
        if r.status_code == 401:
            cid = await refresh_client_id()
            r = await client.get(f"{SC_API}/tracks/{track_id}", params={"client_id": cid})
        r.raise_for_status()
        track = r.json()
        
        # Find progressive transcoding
        transcodings = track.get("media", {}).get("transcodings", [])
        stream_url = None
        
        for tc in transcodings:
            fmt = tc.get("format", {})
            if fmt.get("protocol") == "progressive":
                stream_url = tc.get("url")
                break
        
        if not stream_url and transcodings:
            for tc in transcodings:
                fmt = tc.get("format", {})
                if fmt.get("protocol") == "hls" and "mp3" in fmt.get("mime_type", ""):
                    stream_url = tc.get("url")
                    break
        
        if not stream_url and transcodings:
            stream_url = transcodings[0].get("url")
        
        if not stream_url:
            return None
        
        # Resolve the transcoding URL
        track_auth = track.get("track_authorization", "")
        r2 = await client.get(stream_url, params={
            "client_id": cid,
            "track_authorization": track_auth,
        })
        r2.raise_for_status()
        return r2.json().get("url")
