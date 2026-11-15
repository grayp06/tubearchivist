"""test channel artwork urls of the search processor"""

# pylint: disable=redefined-outer-name

import os

import pytest
from common.src.env_settings import EnvironmentSettings
from common.src.search_processor import DEFAULT_CHANNEL_ART, SearchProcess

CHANNEL_ID = "UCtestchannel0000000000a"


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    """empty cache folder with channels subfolder"""
    monkeypatch.setattr(EnvironmentSettings, "CACHE_DIR", str(tmp_path))
    os.makedirs(tmp_path / "channels")
    return tmp_path


def channel(**art):
    """minimal channel document"""
    doc = {
        "channel_id": CHANNEL_ID,
        "channel_last_refresh": 1700000000,
        "channel_banner_url": None,
        "channel_thumb_url": None,
        "channel_tvart_url": None,
    }
    doc.update(art)
    return doc


def test_artwork_from_youtube(cache_dir):
    """artwork with a source points to the cache"""
    result = SearchProcess._process_channel(
        channel(
            channel_banner_url="https://yt3.example/banner",
            channel_thumb_url="https://yt3.example/thumb",
            channel_tvart_url="https://yt3.example/tvart",
        )
    )
    for kind in ("banner", "thumb", "tvart"):
        expected = f"{cache_dir}/channels/{CHANNEL_ID}_{kind}.jpg"
        assert result[f"channel_{kind}_url"] == expected


def test_missing_artwork_uses_cached_fallback(cache_dir):
    """no source but a cached fallback image: use the cached file"""
    (cache_dir / "channels" / f"{CHANNEL_ID}_banner.jpg").write_bytes(b"x")
    result = SearchProcess._process_channel(channel())
    assert result["channel_banner_url"] == (
        f"{cache_dir}/channels/{CHANNEL_ID}_banner.jpg"
    )


@pytest.mark.parametrize("kind", ["banner", "thumb", "tvart"])
def test_missing_artwork_uses_standard_image(cache_dir, kind):
    """no source and nothing cached: standard image, never null"""
    result = SearchProcess._process_channel(channel())
    assert result[f"channel_{kind}_url"] == DEFAULT_CHANNEL_ART[kind]


def test_empty_string_counts_as_missing(cache_dir):
    """empty strings from old documents are treated like null"""
    result = SearchProcess._process_channel(channel(channel_banner_url=""))
    assert result["channel_banner_url"] == DEFAULT_CHANNEL_ART["banner"]
