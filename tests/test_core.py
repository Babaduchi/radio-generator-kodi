"""Dependency-free checks for the on-disk add-on package."""
from pathlib import Path
import ast
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "plugin.audio.smartplaylist.radio"


def test_addon_manifest_is_valid():
    root = ET.parse(ADDON / "addon.xml").getroot()
    assert root.attrib["id"] == "plugin.audio.smartplaylist.radio"
    assert root.attrib["version"] == "0.9.5"
    assert root.attrib["name"] == "Radio Generator"
    extensions = [node.attrib["point"] for node in root.findall("extension")]
    assert "xbmc.python.pluginsource" in extensions


def test_main_is_valid_python():
    ast.parse((ADDON / "main.py").read_text(encoding="utf-8"))
    ast.parse((ADDON / "service.py").read_text(encoding="utf-8"))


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
    assert "setResolvedUrl(HANDLE, True, track_list_item(tracks[0]))" in source
    assert 'setMimeType("audio/x-xsp")' not in source
    assert 'radio="true" realtime="false"' in source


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
    assert "self.owns_radio_playback and self.natural_end_ready" in source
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
    assert "STATION_NAMES_PATH" in source


def test_channel_settings_groups_refresh_and_epg():
    source = (ADDON / "main.py").read_text(encoding="utf-8")
    assert 'action="channel_settings"' in source
    assert '"Configure Radio Channel Groups"' in source
    assert '"Force IPTV Simple Client Refresh"' in source
    assert 'action == "force_refresh"' in source
    assert "set_iptv_enabled(False)" not in source[source.index("def force_iptv_refresh"):source.index("def find_station")]
    assert "STATION_GROUPS_PATH" in source
    assert '"epgPathType", "0"' in source
    assert '"epgPath"' in source
    assert 'def generate_epg(' in source
    assert "timedelta(days=2)" in source
    assert "timedelta(days=16)" in source
    assert "20000101000000" not in source
    assert "20991231235959" not in source
    assert "Radio setup instructions" not in source
