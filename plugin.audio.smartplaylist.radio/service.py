"""Publish the playing song as the active station's XMLTV programme title."""

import json
import os
import random
import time
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcgui
import xbmcvfs

from playback import (
    duration_near_end,
    is_fresh_manual_session,
    is_selected_radio_track,
    next_from_snapshot,
)


ADDON = xbmcaddon.Addon()
PROFILE_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
ACTIVE_STATION_PATH = os.path.join(PROFILE_DIR, "active-station.json")
EPG_PATH = os.path.join(PROFILE_DIR, "smart-playlist-radio.xml")
FULLSCREEN_RADIO_WINDOWS = {10801, 10803, 10805, 12006}
MANUAL_LAUNCH_WINDOW = 15


def log(message):
    xbmc.log("[Radio Generator] {}".format(message), xbmc.LOGINFO)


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


def evaluate_playlist(path):
    """Run the original XSP again so dynamic/random playlists keep generating."""
    response = json_rpc(
        "Files.GetDirectory",
        {
            "directory": path,
            "media": "music",
            "properties": ["duration"],
        },
    )
    entries = [
        item
        for item in response.get("result", {}).get("files", [])
        if item.get("file") and item.get("filetype") == "file"
    ]
    random.shuffle(entries)
    return entries


class RadioPlayer(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.last_file = ""
        self.next_file = ""
        self.natural_end_ready = False
        self.restore_screensaver = False
        self.owns_radio_playback = False
        self.track_started_at = 0.0
        self.expected_duration = 0.0
        self.session_id = ""

    def sync_manual_session(self, active):
        """Arm a newly selected PVR station without trusting its wrapper path."""
        session_id = active.get("session_id") or ""
        if not session_id or session_id == self.session_id:
            return
        self.session_id = session_id
        if not is_fresh_manual_session(active, time.time(), MANUAL_LAUNCH_WINDOW):
            self.owns_radio_playback = False
            log("Ignored stale or invalid radio session {}".format(session_id))
            return
        current = active.get("current") or ""
        self.last_file = current
        self.expected_duration = float(
            (active.get("durations") or {}).get(current) or 0
        )
        self.track_started_at = time.monotonic()
        self.owns_radio_playback = True
        log("Claimed manually selected radio session {}".format(session_id))

    def deactivate_session(self):
        active = read_json(ACTIVE_STATION_PATH)
        active["session_active"] = False
        write_json(ACTIVE_STATION_PATH, active)
        self.next_file = ""
        self.natural_end_ready = False
        self.track_started_at = 0.0
        self.expected_duration = 0.0
        log("Closed radio session after explicit stop")

    def observe_radio_track(self, active, playing_file):
        """Claim only a track belonging to the manually-created radio session."""
        if not is_selected_radio_track(active, playing_file):
            return
        if playing_file != self.last_file or not self.owns_radio_playback:
            self.track_started_at = time.monotonic()
        self.last_file = playing_file
        self.expected_duration = float(
            (active.get("durations") or {}).get(playing_file) or 0
        )
        self.owns_radio_playback = True

    def duration_near_end(self):
        return duration_near_end(
            self.track_started_at, self.expected_duration, time.monotonic()
        )

    def queue_next(self):
        if self.next_file:
            return
        active = read_json(ACTIVE_STATION_PATH)
        if not active.get("session_active"):
            return
        files = active.get("files") or []
        current = active.get("current") or self.last_file
        self.next_file = next_from_snapshot(files, current)
        if not self.next_file:
            playlist = active.get("playlist") or ""
            generated = []
            # A random XSP may deliberately return one item. Rerun it a few
            # times when it generates the song that just finished.
            for _attempt in range(5):
                generated = evaluate_playlist(playlist) if playlist else []
                alternatives = [item for item in generated if item["file"] != current]
                if alternatives:
                    generated = alternatives + [
                        item for item in generated if item["file"] == current
                    ]
                    break
            if not generated:
                log("Smart playlist returned no tracks during continuation")
                self.deactivate_session()
                return
            active["files"] = [item["file"] for item in generated]
            active["durations"] = {
                item["file"]: item.get("duration") or 0 for item in generated
            }
            self.next_file = active["files"][0]
        active["current"] = self.next_file
        write_json(ACTIVE_STATION_PATH, active)
        log("Queued next radio track: {}".format(self.next_file))

    def onPlayBackStarted(self):
        # The PVR player reports a pvr:// wrapper rather than the resolved song.
        # Claim it from the fresh selection token written immediately before
        # setResolvedUrl, not from Player.GetItem.file.
        self.sync_manual_session(read_json(ACTIVE_STATION_PATH))

    def onPlayBackEnded(self):
        if self.owns_radio_playback:
            self.queue_next()
        self.owns_radio_playback = False

    def onPlayBackStopped(self):
        # Kodi often reports an exhausted PVR plugin item as stopped and may
        # omit Player.GetProperties.totaltime. The XSP duration is therefore
        # a second natural-end signal. An earlier explicit Stop still closes
        # the session instead of restarting it.
        if self.owns_radio_playback and (
            self.natural_end_ready or self.duration_near_end()
        ):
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
            active["current"] = playing_file
            player.observe_radio_track(active, playing_file)
        if player.isPlaying():
            player.natural_end_ready = (
                playback_near_end() or player.duration_near_end()
            )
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
            player.last_file = next_file
            player.expected_duration = float(
                (active.get("durations") or {}).get(next_file) or 0
            )
            player.track_started_at = time.monotonic()
            player.owns_radio_playback = bool(active.get("session_active"))
            log("Starting queued radio track: {}".format(next_file))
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
