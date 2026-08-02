"""Publish the playing song as the active station's XMLTV programme title."""

import json
import os
import xml.etree.ElementTree as ET

import xbmc
import xbmcaddon
import xbmcvfs


ADDON = xbmcaddon.Addon()
PROFILE_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
ACTIVE_STATION_PATH = os.path.join(PROFILE_DIR, "active-station.json")
EPG_PATH = os.path.join(PROFILE_DIR, "smart-playlist-radio.xml")


def read_json(path):
    try:
        source = xbmcvfs.File(path)
        try:
            return json.loads(source.read())
        finally:
            source.close()
    except (OSError, ValueError, TypeError):
        return {}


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
        return ""
    item = json_rpc(
        "Player.GetItem",
        {"playerid": audio["playerid"], "properties": ["title", "artist", "file"]},
    ).get("result", {}).get("item", {})
    if item.get("file") not in active_files:
        return ""
    title = item.get("title") or item.get("label") or ""
    artists = item.get("artist") or []
    if isinstance(artists, str):
        artists = [artists]
    artist = ", ".join(value for value in artists if value)
    return "{} — {}".format(artist, title) if artist and title else title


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
    while not monitor.abortRequested():
        active = read_json(ACTIVE_STATION_PATH)
        song = playing_song(set(active.get("files") or []))
        if active.get("channel"):
            update_epg(active["channel"], active.get("station") or "Radio", song)
        if monitor.waitForAbort(2):
            break


if __name__ == "__main__":
    run()
