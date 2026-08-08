"""Publish the playing song as the active station's XMLTV programme title."""

import json
import os
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs


ADDON = xbmcaddon.Addon()
PROFILE_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
ACTIVE_STATION_PATH = os.path.join(PROFILE_DIR, "active-station.json")
EPG_PATH = os.path.join(PROFILE_DIR, "smart-playlist-radio.xml")
FULLSCREEN_RADIO_WINDOWS = {10801, 10803, 10805, 12006}


def read_json(path):
    try:
        source = xbmcvfs.File(path)
        try:
            return json.loads(source.read())
        finally:
            source.close()
    except (OSError, ValueError, TypeError):
        return {}


def write_json(path, value):
    destination = xbmcvfs.File(path, "w")
    try:
        destination.write(json.dumps(value))
    finally:
        destination.close()


def json_rpc(method, params=None):
    request = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        request["params"] = params
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(request)))
    except (TypeError, ValueError):
        return {}


def playing_song(active_files):
    players = json_rpc("Player.GetActivePlayers").get("result", [])
    audio = next((player for player in players if player.get("type") == "audio"), None)
    if not audio:
        return "", ""
    item = json_rpc(
        "Player.GetItem",
        {"playerid": audio["playerid"], "properties": ["title", "artist", "file"]},
    ).get("result", {}).get("item", {})
    playing_file = item.get("file") or ""
    if playing_file not in active_files:
        return "", ""
    title = item.get("title") or item.get("label") or ""
    artists = item.get("artist") or []
    if isinstance(artists, str):
        artists = [artists]
    artist = ", ".join(value for value in artists if value)
    song = "{} — {}".format(artist, title) if artist and title else title
    return song, playing_file


def seconds(value):
    value = value or {}
    return (
        value.get("hours", 0) * 3600
        + value.get("minutes", 0) * 60
        + value.get("seconds", 0)
        + value.get("milliseconds", 0) / 1000.0
    )


def playback_near_end():
    players = json_rpc("Player.GetActivePlayers").get("result", [])
    audio = next((player for player in players if player.get("type") == "audio"), None)
    if not audio:
        return False
    properties = json_rpc(
        "Player.GetProperties",
        {"playerid": audio["playerid"], "properties": ["time", "totaltime"]},
    ).get("result", {})
    total = seconds(properties.get("totaltime"))
    elapsed = seconds(properties.get("time"))
    return total > 0 and total - elapsed <= 10


class RadioPlayer(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.last_file = ""
        self.next_file = ""
        self.natural_end_ready = False
        self.restore_screensaver = False
        self.owns_radio_playback = False

    def deactivate_session(self):
        active = read_json(ACTIVE_STATION_PATH)
        active["session_active"] = False
        write_json(ACTIVE_STATION_PATH, active)
        self.next_file = ""
        self.natural_end_ready = False

    def queue_next(self):
        if self.next_file:
            return
        active = read_json(ACTIVE_STATION_PATH)
        if not active.get("session_active"):
            return
        files = active.get("files") or []
        current = active.get("current") or self.last_file
        if current not in files or not files:
            return
        index = files.index(current)
        self.next_file = files[(index + 1) % len(files)]
        active["current"] = self.next_file
        write_json(ACTIVE_STATION_PATH, active)

    def onPlayBackEnded(self):
        if self.owns_radio_playback:
            self.queue_next()
        self.owns_radio_playback = False

    def onPlayBackStopped(self):
        # Kodi reports a naturally exhausted PVR plugin stream as stopped
        # rather than ended. Only advance when polling observed its final
        # seconds; an earlier explicit Stop remains stopped.
        if self.owns_radio_playback and self.natural_end_ready:
            self.queue_next()
        elif self.owns_radio_playback:
            self.deactivate_session()
        self.owns_radio_playback = False


def update_epg(channel_id, station_name, programme_title):
    if not channel_id or not xbmcvfs.exists(EPG_PATH):
        return
    try:
        root = ET.parse(EPG_PATH).getroot()
        programme = next(
            (node for node in root.findall("programme") if node.get("channel") == channel_id),
            None,
        )
        if programme is None:
            return
        title = programme.find("title")
        description = programme.find("desc")
        if title is None:
            title = ET.SubElement(programme, "title", {"lang": "en"})
        if description is None:
            description = ET.SubElement(programme, "desc", {"lang": "en"})
        desired_title = programme_title or station_name
        if title.text == desired_title and description.text == station_name:
            return
        title.text = desired_title
        description.text = station_name
        xml = ET.tostring(root, encoding="unicode")
        destination = xbmcvfs.File(EPG_PATH, "w")
        try:
            destination.write('<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n")
        finally:
            destination.close()
    except (OSError, ET.ParseError, TypeError, ValueError) as exc:
        xbmc.log(
            "[Radio Generator] Could not update now-playing EPG: {}".format(exc),
            xbmc.LOGWARNING,
        )


def run():
    monitor = xbmc.Monitor()
    player = RadioPlayer()
    while not monitor.abortRequested():
        active = read_json(ACTIVE_STATION_PATH)
        song, playing_file = playing_song(set(active.get("files") or []))
        player.last_file = active.get("current") or player.last_file
        if playing_file:
            player.last_file = playing_file
            active["current"] = playing_file
            player.owns_radio_playback = bool(active.get("session_active"))
        if player.isPlaying():
            player.natural_end_ready = playback_near_end()
        if active.get("channel"):
            update_epg(active["channel"], active.get("station") or "Radio", song)
        if playing_file and xbmcgui.getCurrentWindowId() in FULLSCREEN_RADIO_WINDOWS:
            # Return through Kodi's navigation stack so the exact Radio channel
            # list and group remain visible while the station keeps playing.
            xbmc.executebuiltin("Action(Back)")
        if player.next_file and not player.isPlaying():
            next_file = player.next_file
            player.next_file = ""
            player.natural_end_ready = False
            player.restore_screensaver = xbmc.getCondVisibility("System.ScreenSaverActive")
            player.play(next_file)
        elif player.restore_screensaver and player.isPlaying():
            # Starting the next file is seen as activity by Kodi. Restore a
            # screensaver that was active before this automatic transition.
            xbmc.executebuiltin("ActivateScreensaver")
            player.restore_screensaver = False
        if monitor.waitForAbort(0.5):
            break


if __name__ == "__main__":
    run()
