"""
Music search and streaming routes
"""
from fastapi import APIRouter, Query, HTTPException
import httpx

import soundcloud

router = APIRouter(prefix="/api", tags=["music"])


@router.get("/search")
async def search_tracks(
    q: str = Query(..., min_length=1, description="Search query"),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Search SoundCloud tracks"""
    try:
        result = await soundcloud.search_tracks(q, limit, offset)
        return result
    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=502, detail="SoundCloud API error")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/trending")
async def get_trending(
    genre: str = Query("all-music", description="Genre slug"),
    limit: int = Query(20, ge=1, le=100),
):
    """Get trending tracks"""
    try:
        tracks = await soundcloud.get_trending(genre, limit)
        return {"tracks": tracks}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/search/albums")
async def search_albums(
    q: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    """Search SoundCloud albums/playlists"""
    try:
        return await soundcloud.search_albums(q, limit, offset)
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="SoundCloud API error")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/albums/featured")
async def featured_albums(limit: int = Query(16, ge=1, le=50)):
    """Featured albums for discover page"""
    try:
        albums = await soundcloud.get_featured_albums(limit)
        return {"albums": albums}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/albums/{album_id}")
async def get_album(album_id: int):
    """Get album/playlist with tracks"""
    try:
        return await soundcloud.get_album(album_id)
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="SoundCloud API error")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/stream/{track_id}")
async def get_stream_url(track_id: int):
    """Get stream URL for a track"""
    try:
        url = await soundcloud.get_stream_url(track_id)
        if not url:
            raise HTTPException(status_code=404, detail="Stream not available")
        return {"stream_url": url}
    except HTTPException:
        raise
    except httpx.HTTPStatusError:
        raise HTTPException(status_code=502, detail="SoundCloud API error")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
