"""Dependency-free checks for the on-disk add-on package."""
from pathlib import Path
import ast
import json
import sys
import tempfile
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "plugin.audio.smartplaylist.radio"
sys.path.insert(0, str(ADDON))
from storage import StationStore, merge_legacy  # noqa: E402
from playback import (  # noqa: E402
    duration_near_end,
    is_fresh_manual_session,
    is_selected_radio_track,
    next_from_snapshot,
)


class LocalFile:
    def __init__(self, path, mode="r"):
        self.handle = open(path, mode, encoding="utf-8")

    def read(self):
        return self.handle.read()

    def write(self, value):
        return self.handle.write(value)

    def close(self):
        self.handle.close()


class LocalVFS:
    File = LocalFile

    @staticmethod
    def exists(path):
        return Path(path).exists()

    @staticmethod
    def mkdirs(path):
        Path(path).mkdir(parents=True, exist_ok=True)


def test_addon_manifest_is_valid():
    root = ET.parse(ADDON / "addon.xml").getroot()
    assert root.attrib["id"] == "plugin.audio.smartplaylist.radio"
    assert root.attrib["version"] == "1.0.2"
    assert root.attrib["name"] == "Radio Generator"
    extensions = [node.attrib["point"] for node in root.findall("extension")]
    assert "xbmc.python.pluginsource" in extensions


def test_main_is_valid_python():
    ast.parse((ADDON / "main.py").read_text(encoding="utf-8"))
    ast.parse((ADDON / "service.py").read_text(encoding="utf-8"))
    ast.parse((ADDON / "storage.py").read_text(encoding="utf-8"))


def test_legacy_station_metadata_migrates_without_loss():
    records = merge_legacy(
        ["one.xsp", "two.xsp"],
        {"one.xsp": "Custom One"},
        {"one.xsp": "/icons/one.png"},
        {"one.xsp": ["Rock", " Favorites "], "two.xsp": []},
    )
    assert records == {
        "one.xsp": {
            "name": "Custom One",
            "icon": "/icons/one.png",
            "groups": ["Rock", "Favorites"],
        },
        "two.xsp": {"groups": []},
    }


def test_station_store_migrates_and_supports_crud():
    with tempfile.TemporaryDirectory() as profile:
        legacy = {
            "established-stations.json": ["one.xsp"],
            "station-names.json": {"one.xsp": "One"},
            "station-icons.json": {"one.xsp": "/one.png"},
            "station-groups.json": {"one.xsp": ["Group"]},
        }
        for name, value in legacy.items():
            Path(profile, name).write_text(json.dumps(value), encoding="utf-8")
        store = StationStore(profile, LocalVFS)
        assert store.load()["one.xsp"]["name"] == "One"
        assert Path(profile, "stations.json").is_file()
        store.update("one.xsp", name="Renamed", icon=None)
        store.move("one.xsp", "two.xsp", groups=["New Group"])
        store.add("three.xsp")
        store.remove("three.xsp")
        assert store.load() == {
            "two.xsp": {"name": "Renamed", "groups": ["New Group"]}
        }


def test_manifest_entrypoint_exists():
    root = ET.parse(ADDON / "addon.xml").getroot()
    plugin = next(node for node in root.findall("extension") if node.attrib["point"] == "xbmc.python.pluginsource")
    assert (ADDON / plugin.attrib["library"]).is_file()
    service = next(node for node in root.findall("extension") if node.attrib["point"] == "xbmc.service")
    assert (ADDON / service.attrib["library"]).is_file()
    metadata = next(node for node in root.findall("extension") if node.attrib["point"] == "xbmc.addon.metadata")
    assert (ADDON / metadata.findtext("assets/icon")).is_file()


def test_two_section_routes_exist():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert 'label="Established Radio Channels"' in source
    assert 'label="Select Smart Playlist to Convert to Radio"' in source
    assert 'action="established"' in source
    assert 'action="select"' in source


def test_iptv_simple_autoconfiguration_exists():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert 'label="[Automatically Configure IPTV Simple]"' in source
    assert 'action="configure_iptv"' in source
    assert '"m3uPathType", "0"' in source
    assert '"kodi_addon_instance_name", IPTV_INSTANCE_NAME' in source


def test_station_playback_resolves_real_tracks():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert '"Files.GetDirectory"' in source
    assert '"playlist": path' in source
    assert "setResolvedUrl(HANDLE, True, track_list_item(tracks[0]))" in source
    assert 'setMimeType("audio/x-xsp")' not in source
    assert 'radio="true" realtime="false"' in source


def test_radio_continuation_requires_manual_session_and_uses_duration_fallback():
    active = {"session_active": True, "files": ["one.mp3", "two.mp3"]}
    assert is_selected_radio_track(active, "one.mp3")
    assert not is_selected_radio_track(active, "other.mp3")
    active["session_active"] = False
    assert not is_selected_radio_track(active, "one.mp3")
    assert not duration_near_end(100, 180, 269)
    assert duration_near_end(100, 180, 270)
    assert not duration_near_end(0, 180, 999)
    manual = {
        "session_active": True,
        "session_id": "selection-1",
        "selected_at": 100,
        "current": "one.mp3",
        "files": ["one.mp3", "two.mp3"],
    }
    assert is_fresh_manual_session(manual, 110)
    assert not is_fresh_manual_session(manual, 116)
    manual["session_active"] = False
    assert not is_fresh_manual_session(manual, 105)
    assert next_from_snapshot(["one", "two"], "one") == "two"
    assert next_from_snapshot(["one", "two"], "two") == ""
    assert next_from_snapshot(["one"], "one") == ""
    manual["session_active"] = True
    manual["current"] = "unrelated.mp3"
    assert not is_fresh_manual_session(manual, 105)


def test_now_playing_service_updates_epg():
    source = (ADDON / "service.py").read_text(encoding="utf-8")
    assert '"Player.GetActivePlayers"' in source
    assert '"Player.GetItem"' in source
    assert '"title", "artist", "file"' in source
    assert "class RadioPlayer(xbmc.Player)" in source
    assert "def onPlayBackEnded(self)" in source
    assert "def onPlayBackStopped(self)" in source
    assert "player.play(next_file)" in source
    assert '"Player.GetProperties"' in source
    assert "def playback_near_end()" in source
    assert '"durations": {' in (ADDON / "main.py").read_text(encoding="utf-8")
    assert '"session_id": uuid.uuid4().hex' in (ADDON / "main.py").read_text(encoding="utf-8")
    assert '"selected_at": time.time()' in (ADDON / "main.py").read_text(encoding="utf-8")
    assert "def sync_manual_session(self, active)" in source
    assert "def evaluate_playlist(path)" in source
    assert "for _attempt in range(5):" in source
    assert "MANUAL_LAUNCH_WINDOW = 15" in source
    started = source[source.index("def onPlayBackStarted(self):"):source.index("def onPlayBackEnded(self):")]
    assert "self.sync_manual_session(read_json(ACTIVE_STATION_PATH))" in started
    assert "def duration_near_end(self)" in source
    assert "self.natural_end_ready or self.duration_near_end()" in source
    assert "def observe_radio_track(self, active, playing_file)" in source
    assert "is_selected_radio_track(active, playing_file)" in source
    assert "self.natural_end_ready or self.duration_near_end()" in source
    assert 'xbmc.getCondVisibility("System.ScreenSaverActive")' in source
    assert 'xbmc.executebuiltin("ActivateScreensaver")' in source
    assert "self.owns_radio_playback" in source
    assert "def deactivate_session(self)" in source
    assert 'active["session_active"] = False' in source
    assert "FULLSCREEN_RADIO_WINDOWS" in source
    assert 'xbmc.executebuiltin("Action(Back)")' in source
    assert "update_epg(" in source
    assert "programme_title or station_name" in source


def test_station_icons_are_selectable_and_exported():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert '"Set Station Icon"' in source
    assert '"Clear Station Icon"' in source
    assert "browseSingle(" in source
    assert 'tvg-logo="{}"' in source
    assert 'action == "set_icon"' in source


def test_established_stations_can_be_edited_and_deleted():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert '"Edit Station"' in source
    assert '"Delete Station"' in source
    assert 'action == "edit"' in source
    assert 'action in {"delete", "remove"}' in source
    assert '"Smart Playlist Source"' in source
    assert '"Radio Channel Name"' in source
    assert '"Station Artwork"' in source
    assert "STORE.move(" in source


def test_channel_settings_groups_refresh_and_epg():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert 'action="channel_settings"' in source
    assert '"Configure Radio Channel Groups"' in source
    assert '"Force IPTV Simple Client Refresh"' in source
    assert 'action == "force_refresh"' in source
    assert "set_iptv_enabled(False)" not in source[source.index("def force_iptv_refresh"):source.index("def find_station")]
    assert "STORE.update(path, groups=groups)" in source
    assert '"epgPathType", "0"' in source
    assert '"epgPath"' in source
    assert 'def generate_epg(' in source
    assert "timedelta(days=2)" in source
    assert "timedelta(days=16)" in source
    assert "20000101000000" not in source
    assert "20991231235959" not in source
    assert "Radio setup instructions" not in source
    index_body = source[source.index("def index():"):source.index("def list_established():")]
    assert "generate_m3u(" not in index_body
