from __future__ import annotations

import hashlib
import os
import random
import sys
import time
import xml.etree.ElementTree as ET
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlencode

import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs


ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo("id")
HANDLE = int(sys.argv[1])
BASE_URL = sys.argv[0]
MUSIC_PLAYLIST_DIR = "special://profile/playlists/music/"
PROFILE_DIR = xbmcvfs.translatePath(ADDON.getAddonInfo("profile"))
GENERATED_DIR = os.path.join(PROFILE_DIR, "stations")
M3U_PATH = os.path.join(PROFILE_DIR, "smart-playlist-radio.m3u")
EPG_PATH = os.path.join(PROFILE_DIR, "smart-playlist-radio.xml")
STATIONS_PATH = os.path.join(PROFILE_DIR, "established-stations.json")
STATION_ICONS_PATH = os.path.join(PROFILE_DIR, "station-icons.json")
STATION_ICONS_DIR = os.path.join(PROFILE_DIR, "station-icons")
STATION_NAMES_PATH = os.path.join(PROFILE_DIR, "station-names.json")
STATION_GROUPS_PATH = os.path.join(PROFILE_DIR, "station-groups.json")
ACTIVE_STATION_PATH = os.path.join(PROFILE_DIR, "active-station.json")
IPTV_SIMPLE_ID = "pvr.iptvsimple"
IPTV_PROFILE_DIR = "special://profile/addon_data/pvr.iptvsimple/"
IPTV_INSTANCE_NAME = "Radio Generator"
SUPPORTED_TYPES = {"songs", "albums", "artists", "mixed", "musicvideos"}


def log(message, level=xbmc.LOGINFO):
    xbmc.log("[{}] {}".format(ADDON_ID, message), level)


def plugin_url(**params):
    return "{}?{}".format(BASE_URL, urlencode(params))


def read_text(path):
    handle = xbmcvfs.File(path)
    try:
        return handle.read()
    finally:
        handle.close()


def write_text(path, content):
    handle = xbmcvfs.File(path, "w")
    try:
        handle.write(content)
    finally:
        handle.close()


def json_rpc(method, params=None):
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    try:
        return json.loads(xbmc.executeJSONRPC(json.dumps(payload)))
    except (TypeError, ValueError) as exc:
        log("JSON-RPC {} failed: {}".format(method, exc), xbmc.LOGWARNING)
        return {"error": {"message": str(exc)}}


def playlist_files():
    if not xbmcvfs.exists(MUSIC_PLAYLIST_DIR):
        return []
    _, files = xbmcvfs.listdir(MUSIC_PLAYLIST_DIR)
    return [MUSIC_PLAYLIST_DIR + name for name in files if name.lower().endswith(".xsp")]


def parse_playlist(path):
    try:
        root = ET.fromstring(read_text(path))
    except (ET.ParseError, OSError) as exc:
        log("Could not parse {}: {}".format(path, exc), xbmc.LOGWARNING)
        return None
    media_type = (root.get("type") or "").lower()
    if media_type not in SUPPORTED_TYPES:
        return None
    name = (root.findtext("name") or os.path.splitext(os.path.basename(path))[0]).strip()
    return {"name": name, "path": path, "type": media_type}


def stations():
    found = [item for item in (parse_playlist(path) for path in playlist_files()) if item]
    return sorted(found, key=lambda item: item["name"].casefold())


def load_established_paths():
    if not xbmcvfs.exists(STATIONS_PATH):
        return []
    try:
        data = json.loads(read_text(STATIONS_PATH))
        return [path for path in data if isinstance(path, str)]
    except (ValueError, TypeError) as exc:
        log("Could not read established stations: {}".format(exc), xbmc.LOGWARNING)
        return []


def save_established_paths(paths):
    xbmcvfs.mkdirs(PROFILE_DIR)
    write_text(STATIONS_PATH, json.dumps(sorted(set(paths)), indent=2))


def load_station_icons():
    if not xbmcvfs.exists(STATION_ICONS_PATH):
        return {}
    try:
        data = json.loads(read_text(STATION_ICONS_PATH))
        return {
            path: icon
            for path, icon in data.items()
            if isinstance(path, str) and isinstance(icon, str)
        }
    except (ValueError, TypeError, AttributeError) as exc:
        log("Could not read station icons: {}".format(exc), xbmc.LOGWARNING)
        return {}


def save_station_icons(icons):
    xbmcvfs.mkdirs(PROFILE_DIR)
    write_text(STATION_ICONS_PATH, json.dumps(icons, indent=2, sort_keys=True))


def station_icon(path):
    icon = load_station_icons().get(path, "")
    return icon if icon and xbmcvfs.exists(icon) else ""


def load_station_names():
    if not xbmcvfs.exists(STATION_NAMES_PATH):
        return {}
    try:
        data = json.loads(read_text(STATION_NAMES_PATH))
        return {
            path: name.strip()
            for path, name in data.items()
            if isinstance(path, str) and isinstance(name, str) and name.strip()
        }
    except (ValueError, TypeError, AttributeError) as exc:
        log("Could not read station names: {}".format(exc), xbmc.LOGWARNING)
        return {}


def save_station_names(names):
    xbmcvfs.mkdirs(PROFILE_DIR)
    write_text(STATION_NAMES_PATH, json.dumps(names, indent=2, sort_keys=True))


def station_name(station):
    return load_station_names().get(station["path"], station["name"])


def load_station_groups():
    if not xbmcvfs.exists(STATION_GROUPS_PATH):
        return {}
    try:
        data = json.loads(read_text(STATION_GROUPS_PATH))
        return {
            path: [group.strip() for group in groups if isinstance(group, str) and group.strip()]
            for path, groups in data.items()
            if isinstance(path, str) and isinstance(groups, list)
        }
    except (ValueError, TypeError, AttributeError) as exc:
        log("Could not read station groups: {}".format(exc), xbmc.LOGWARNING)
        return {}


def save_station_groups(groups):
    xbmcvfs.mkdirs(PROFILE_DIR)
    write_text(STATION_GROUPS_PATH, json.dumps(groups, indent=2, sort_keys=True))


def station_groups(path):
    return load_station_groups().get(path, ["Smart Playlists"])


def established_stations():
    by_path = {station["path"]: station for station in stations()}
    return [by_path[path] for path in load_established_paths() if path in by_path]


def station_id(path):
    return hashlib.sha1(path.encode("utf-8")).hexdigest()[:12]


def shuffled_copy(station):
    """Create a generated copy so the user's original XSP is never modified."""
    xbmcvfs.mkdirs(GENERATED_DIR)
    root = ET.fromstring(read_text(station["path"]))
    order = root.find("order")
    if order is None:
        order = ET.SubElement(root, "order")
    order.set("direction", "ascending")
    order.text = "random"
    destination = os.path.join(GENERATED_DIR, station_id(station["path"]) + ".xsp")
    xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n'
    xml += ET.tostring(root, encoding="unicode")
    write_text(destination, xml)
    return destination


def add_station_item(station, removable=False):
    name = station_name(station)
    item = xbmcgui.ListItem(label=name)
    item.setInfo("music", {"title": name, "genre": "Radio Generator"})
    icon = station_icon(station["path"])
    if icon:
        item.setArt({"icon": icon, "thumb": icon})
    url = plugin_url(action="channel_settings", playlist=station["path"])
    if removable:
        item.addContextMenuItems(
            [
                ("Edit Station", "RunPlugin({})".format(
                    plugin_url(action="edit", playlist=station["path"])
                )),
                ("Set Station Icon", "RunPlugin({})".format(
                    plugin_url(action="set_icon", playlist=station["path"])
                )),
                ("Clear Station Icon", "RunPlugin({})".format(
                    plugin_url(action="clear_icon", playlist=station["path"])
                )),
                ("Delete Station", "RunPlugin({})".format(
                    plugin_url(action="delete", playlist=station["path"])
                )),
            ]
        )
    xbmcplugin.addDirectoryItem(HANDLE, url, item, False)


def index():
    # Keep the PVR source current after add-on upgrades and playlist changes.
    generate_m3u(show_dialog=False)
    established = xbmcgui.ListItem(label="Established Radio Channels")
    established.setArt({"icon": "DefaultMusicSongs.png"})
    xbmcplugin.addDirectoryItem(
        HANDLE, plugin_url(action="established"), established, True
    )
    convert = xbmcgui.ListItem(label="Select Smart Playlist to Convert to Radio")
    convert.setArt({"icon": "DefaultMusicPlaylists.png"})
    xbmcplugin.addDirectoryItem(HANDLE, plugin_url(action="select"), convert, True)
    setup = xbmcgui.ListItem(label="[Automatically Configure IPTV Simple]")
    setup.setArt({"icon": "DefaultAddonPVRClient.png"})
    xbmcplugin.addDirectoryItem(HANDLE, plugin_url(action="configure_iptv"), setup, False)
    refresh = xbmcgui.ListItem(label="Force IPTV Simple Client Refresh")
    refresh.setArt({"icon": "DefaultAddonPVRClient.png"})
    xbmcplugin.addDirectoryItem(HANDLE, plugin_url(action="force_refresh"), refresh, False)
    xbmcplugin.setContent(HANDLE, "songs")
    xbmcplugin.endOfDirectory(HANDLE)


def list_established():
    found = established_stations()
    for station in found:
        add_station_item(station, removable=True)
    if not found:
        empty = xbmcgui.ListItem(label="No radio channels established yet")
        empty.setProperty("SpecialSort", "bottom")
        xbmcplugin.addDirectoryItem(HANDLE, plugin_url(action="select"), empty, True)
    xbmcplugin.setContent(HANDLE, "songs")
    xbmcplugin.endOfDirectory(HANDLE)


def list_candidates():
    established = set(load_established_paths())
    candidates = [station for station in stations() if station["path"] not in established]
    for station in candidates:
        item = xbmcgui.ListItem(label=station["name"])
        item.setInfo("music", {"title": station["name"], "genre": "Smart Playlist"})
        xbmcplugin.addDirectoryItem(
            HANDLE,
            plugin_url(action="add", playlist=station["path"]),
            item,
            False,
        )
    if not candidates:
        item = xbmcgui.ListItem(label="All available smart playlists are established")
        xbmcplugin.addDirectoryItem(HANDLE, "", item, False)
    xbmcplugin.setContent(HANDLE, "files")
    xbmcplugin.endOfDirectory(HANDLE)


def add_station(path):
    station = find_station(path)
    if not station:
        xbmcgui.Dialog().notification("Radio Generator", "Smart playlist was not found")
        return
    paths = load_established_paths()
    if path not in paths:
        paths.append(path)
        save_established_paths(paths)
    generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification("Radio Generator", "Established: {}".format(station["name"]))
    xbmc.executebuiltin("Container.Refresh")


def delete_station(path):
    station = find_station(path)
    name = station_name(station) if station else "station"
    if not xbmcgui.Dialog().yesno(
        "Delete established station",
        "Delete {} from Radio?\n\nThe original smart playlist will not be deleted.".format(name),
    ):
        return
    save_established_paths([item for item in load_established_paths() if item != path])
    icons = load_station_icons()
    icons.pop(path, None)
    save_station_icons(icons)
    names = load_station_names()
    names.pop(path, None)
    save_station_names(names)
    groups = load_station_groups()
    groups.pop(path, None)
    save_station_groups(groups)
    generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification("Radio Generator", "Deleted: {}".format(name))
    xbmc.executebuiltin("Container.Refresh")


def choose_station_icon(path, name):
    selected = xbmcgui.Dialog().browseSingle(
        2,
        "Select icon for {}".format(name),
        "files",
        ".png|.jpg|.jpeg|.webp",
        True,
        False,
        station_icon(path),
    )
    if not selected:
        return None
    extension = os.path.splitext(selected)[1].lower()
    if extension not in {".png", ".jpg", ".jpeg", ".webp"}:
        extension = ".png"
    xbmcvfs.mkdirs(STATION_ICONS_DIR)
    destination = os.path.join(
        STATION_ICONS_DIR,
        "{}-{}{}".format(station_id(path), int(time.time()), extension),
    )
    if not xbmcvfs.copy(selected, destination):
        xbmcgui.Dialog().notification("Radio Generator", "Could not copy the selected icon")
        return None
    return destination


def set_station_icon(path):
    station = find_station(path)
    if not station:
        xbmcgui.Dialog().notification("Radio Generator", "Station was not found")
        return
    destination = choose_station_icon(path, station_name(station))
    if not destination:
        return
    icons = load_station_icons()
    icons[path] = destination
    save_station_icons(icons)
    generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification("Radio Generator", "Station icon updated")
    xbmc.executebuiltin("Container.Refresh")


def configure_station_groups(path):
    station = find_station(path)
    if not station:
        xbmcgui.Dialog().notification("Radio Generator", "Station was not found")
        return
    current = "; ".join(station_groups(path))
    value = xbmcgui.Dialog().input(
        "Radio Groups (Separate With Semicolons)",
        current,
        type=xbmcgui.INPUT_ALPHANUM,
    )
    groups = []
    for group in value.split(";"):
        cleaned = group.strip()
        if cleaned and cleaned not in groups:
            groups.append(cleaned)
    mappings = load_station_groups()
    mappings[path] = groups
    save_station_groups(mappings)
    generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification(
        "Radio Generator",
        "Radio groups updated for {}".format(station_name(station)),
    )
    xbmc.executebuiltin("Container.Refresh")


def channel_settings(path):
    station = find_station(path)
    if not station:
        xbmcgui.Dialog().notification("Radio Generator", "Station was not found")
        return
    choice = xbmcgui.Dialog().select(
        station_name(station),
        [
            "Play Station",
            "Edit Station",
            "Configure Radio Channel Groups",
            "Set Station Icon",
            "Clear Station Icon",
            "Delete Station",
        ],
    )
    if choice == 0:
        xbmc.executebuiltin(
            "PlayMedia({})".format(plugin_url(action="play", playlist=path))
        )
    elif choice == 1:
        edit_station(path)
    elif choice == 2:
        configure_station_groups(path)
    elif choice == 3:
        set_station_icon(path)
    elif choice == 4:
        clear_station_icon(path)
    elif choice == 5:
        delete_station(path)


def clear_station_icon(path):
    icons = load_station_icons()
    if path in icons:
        del icons[path]
        save_station_icons(icons)
        generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification("Radio Generator", "Station icon cleared")
    xbmc.executebuiltin("Container.Refresh")


def edit_station(path):
    station = find_station(path)
    available = stations()
    if not station or not available:
        xbmcgui.Dialog().notification("Radio Generator", "Station or smart playlist was not found")
        return

    current_index = next(
        (index for index, item in enumerate(available) if item["path"] == path),
        0,
    )
    selected_index = xbmcgui.Dialog().select(
        "Smart Playlist Source",
        [item["name"] for item in available],
        preselect=current_index,
    )
    if selected_index < 0:
        return
    new_station = available[selected_index]
    new_path = new_station["path"]
    established = set(load_established_paths())
    if new_path != path and new_path in established:
        xbmcgui.Dialog().notification(
            "Radio Generator",
            "That smart playlist already has an established station",
        )
        return

    new_name = xbmcgui.Dialog().input(
        "Radio Channel Name",
        station_name(station),
        type=xbmcgui.INPUT_ALPHANUM,
    ).strip()
    if not new_name:
        new_name = new_station["name"]

    artwork_action = xbmcgui.Dialog().select(
        "Station Artwork",
        ["Keep Current Artwork", "Choose New Artwork", "Clear Artwork"],
        preselect=0,
    )
    if artwork_action < 0:
        return
    current_icon = station_icon(path)
    if artwork_action == 1:
        new_icon = choose_station_icon(new_path, new_name)
        if not new_icon:
            return
    elif artwork_action == 2:
        new_icon = ""
    else:
        new_icon = current_icon

    paths = [new_path if item == path else item for item in load_established_paths()]
    save_established_paths(paths)

    names = load_station_names()
    names.pop(path, None)
    if new_name != new_station["name"]:
        names[new_path] = new_name
    save_station_names(names)

    icons = load_station_icons()
    icons.pop(path, None)
    if new_icon:
        icons[new_path] = new_icon
    save_station_icons(icons)

    groups = load_station_groups()
    old_groups = groups.pop(path, ["Smart Playlists"])
    groups[new_path] = old_groups
    save_station_groups(groups)

    generate_m3u(show_dialog=False)
    xbmcgui.Dialog().notification("Radio Generator", "Station updated: {}".format(new_name))
    xbmc.executebuiltin("Container.Refresh")


def iptv_instance_files():
    if not xbmcvfs.exists(IPTV_PROFILE_DIR):
        return []
    _, files = xbmcvfs.listdir(IPTV_PROFILE_DIR)
    return sorted(
        IPTV_PROFILE_DIR + name
        for name in files
        if name.startswith("instance-settings-") and name.endswith(".xml")
    )


def radio_generator_instance():
    for path in iptv_instance_files():
        try:
            root = ET.fromstring(read_text(path))
        except (ET.ParseError, OSError):
            continue
        for setting in root.findall("setting"):
            if setting.get("id") == "kodi_addon_instance_name" and (setting.text or "") == IPTV_INSTANCE_NAME:
                return path
    return None


def next_instance_path():
    used = set()
    for path in iptv_instance_files():
        name = os.path.basename(path)
        try:
            used.add(int(name[len("instance-settings-"):-len(".xml")]))
        except ValueError:
            pass
    number = 1
    while number in used:
        number += 1
    return IPTV_PROFILE_DIR + "instance-settings-{}.xml".format(number)


def iptv_instance_xml():
    root = ET.Element("settings", {"version": "2"})
    values = [
        ("kodi_addon_instance_name", IPTV_INSTANCE_NAME),
        ("kodi_addon_instance_enabled", "true"),
        ("m3uPathType", "0"),
        ("m3uPath", "special://profile/addon_data/{}/smart-playlist-radio.m3u".format(ADDON_ID)),
        ("m3uCache", "false"),
        ("m3uRefreshMode", "1"),
        ("m3uRefreshIntervalMins", "1"),
        ("startNum", "1"),
        ("numberByOrder", "false"),
        ("epgPathType", "0"),
        ("epgPath", "special://profile/addon_data/{}/smart-playlist-radio.xml".format(ADDON_ID)),
        ("epgCache", "false"),
    ]
    for setting_id, value in values:
        node = ET.SubElement(root, "setting", {"id": setting_id})
        node.text = value
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n' + ET.tostring(root, encoding="unicode")


def iptv_simple_installed():
    result = json_rpc(
        "Addons.GetAddonDetails",
        {"addonid": IPTV_SIMPLE_ID, "properties": ["enabled"]},
    )
    return "result" in result


def set_iptv_enabled(enabled):
    return json_rpc(
        "Addons.SetAddonEnabled",
        {"addonid": IPTV_SIMPLE_ID, "enabled": enabled},
    )


def configure_iptv_simple():
    generate_m3u(show_dialog=False)
    if not iptv_simple_installed():
        xbmc.executebuiltin("InstallAddon({})".format(IPTV_SIMPLE_ID), wait=True)
        if not iptv_simple_installed():
            xbmcgui.Dialog().ok(
                "Radio Generator",
                "Kodi opened the IPTV Simple installation flow. Complete the installation, then run this setup action again.",
            )
            return

    target = radio_generator_instance() or next_instance_path()
    if not xbmcgui.Dialog().yesno(
        "Configure IPTV Simple",
        "Create or update the dedicated Radio Generator IPTV Simple configuration?\n\nExisting IPTV Simple configurations will not be changed.",
    ):
        return

    xbmcvfs.mkdirs(IPTV_PROFILE_DIR)
    # Stop the client before editing an existing instance so its shutdown does
    # not write an older in-memory copy over the new configuration.
    set_iptv_enabled(False)
    xbmc.sleep(500)
    write_text(target, iptv_instance_xml())
    set_iptv_enabled(True)
    xbmcgui.Dialog().ok(
        "Radio Generator",
        "IPTV Simple is configured. Kodi may take a moment to reload the Radio channels. If they do not appear, restart Kodi once.",
    )


def force_iptv_refresh():
    generate_m3u(show_dialog=False)
    if not iptv_simple_installed():
        xbmcgui.Dialog().ok(
            "Radio Generator",
            "IPTV Simple Client is not installed. Run Automatically Configure IPTV Simple first.",
        )
        return
    if not radio_generator_instance():
        xbmcgui.Dialog().ok(
            "Radio Generator",
            "The dedicated Radio Generator IPTV Simple configuration was not found. Run Automatically Configure IPTV Simple first.",
        )
        return
    # Do not disable/re-enable the PVR client here. Restarting it while Kodi is
    # loading PVR containers can leave both Live TV and Radio spinning. IPTV
    # Simple's configured repeated refresh will detect these regenerated files.
    xbmcgui.Dialog().ok(
        "Radio Generator",
        "Radio files were refreshed. IPTV Simple will reload them automatically within five minutes.",
    )


def find_station(path):
    return next((item for item in stations() if item["path"] == path), None)


def expanded_tracks(station):
    """Ask Kodi to evaluate the XSP and return concrete playable library files."""
    target = shuffled_copy(station)
    response = json_rpc(
        "Files.GetDirectory",
        {
            "directory": target,
            "media": "music",
            "properties": ["title", "artist", "album", "duration", "thumbnail"],
            "limits": {"start": 0, "end": 1000},
        },
    )
    files = response.get("result", {}).get("files", [])
    tracks = [entry for entry in files if entry.get("file") and entry.get("filetype") == "file"]
    random.shuffle(tracks)
    log("Expanded station '{}' to {} playable tracks".format(station["name"], len(tracks)))
    return tracks


def track_list_item(track):
    item = xbmcgui.ListItem(label=track.get("label") or track.get("title") or "Radio track")
    item.setPath(track["file"])
    item.setInfo(
        "music",
        {
            "title": track.get("title") or track.get("label") or "",
            "artist": track.get("artist") or [],
            "album": track.get("album") or "",
            "duration": track.get("duration") or 0,
        },
    )
    thumbnail = track.get("thumbnail")
    if thumbnail:
        item.setArt({"thumb": thumbnail})
    item.setProperty("IsPlayable", "true")
    return item


def play(path):
    station = find_station(path)
    if not station:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        xbmcgui.Dialog().notification("Radio Generator", "Station playlist was not found")
        return
    tracks = expanded_tracks(station)
    if not tracks:
        xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
        xbmcgui.Dialog().notification(
            "Radio Generator",
            "The smart playlist contains no playable song files",
        )
        return

    # Populate Kodi's music queue as well as resolving the first concrete file.
    # IPTV Simple needs a real media path; resolving the XSP itself is not valid.
    queue = xbmc.PlayList(xbmc.PLAYLIST_MUSIC)
    queue.clear()
    for track in tracks:
        queue.add(track["file"], track_list_item(track))
    write_text(
        ACTIVE_STATION_PATH,
        json.dumps(
            {
                "channel": "smartplaylist-{}".format(station_id(path)),
                "station": station_name(station),
                "files": [track["file"] for track in tracks],
            }
        ),
    )
    xbmcplugin.setResolvedUrl(HANDLE, True, track_list_item(tracks[0]))


def m3u_escape(value):
    return value.replace('"', "'").replace("\r", " ").replace("\n", " ")


def generate_epg(found):
    # Keep the single continuous event inside a normal guide window. Extremely
    # long XMLTV events can overflow duration handling in Kodi/PVR clients.
    start = (datetime.now(timezone.utc) - timedelta(days=2)).replace(
        minute=0, second=0, microsecond=0
    )
    stop = start + timedelta(days=16)
    start_text = start.strftime("%Y%m%d%H%M%S +0000")
    stop_text = stop.strftime("%Y%m%d%H%M%S +0000")
    root = ET.Element("tv", {"generator-info-name": "Radio Generator"})
    for station in found:
        channel_id = "smartplaylist-{}".format(station_id(station["path"]))
        name = station_name(station)
        channel = ET.SubElement(root, "channel", {"id": channel_id})
        ET.SubElement(channel, "display-name").text = name
        icon = station_icon(station["path"])
        if icon:
            ET.SubElement(channel, "icon", {"src": icon})
        programme = ET.SubElement(
            root,
            "programme",
            {
                "start": start_text,
                "stop": stop_text,
                "channel": channel_id,
            },
        )
        ET.SubElement(programme, "title", {"lang": "en"}).text = name
        ET.SubElement(programme, "desc", {"lang": "en"}).text = name
        ET.SubElement(programme, "category", {"lang": "en"}).text = "Music"
    xml = ET.tostring(root, encoding="unicode")
    write_text(EPG_PATH, '<?xml version="1.0" encoding="UTF-8"?>\n' + xml + "\n")


def generate_m3u(show_dialog=True):
    found = established_stations()
    xbmcvfs.mkdirs(PROFILE_DIR)
    lines = ["#EXTM3U"]
    for number, station in enumerate(found, 1):
        name = m3u_escape(station_name(station))
        sid = station_id(station["path"])
        icon = station_icon(station["path"])
        logo_attribute = ' tvg-logo="{}"'.format(m3u_escape(icon)) if icon else ""
        groups = ";".join(station_groups(station["path"]))
        group_attribute = ' group-title="{}"'.format(m3u_escape(groups)) if groups else ""
        lines.append(
            '#EXTINF:-1 tvg-id="smartplaylist-{}" tvg-name="{}" '
            'tvg-chno="{}" radio="true" realtime="false"{}{},{}'.format(
                sid, name, number, group_attribute, logo_attribute, name
            )
        )
        lines.append(
            "plugin://{}/?{}".format(
                ADDON_ID, urlencode({"action": "play", "playlist": station["path"]})
            )
        )
    write_text(M3U_PATH, "\n".join(lines) + "\n")
    generate_epg(found)
    if show_dialog:
        xbmcgui.Dialog().ok(
            "Radio Generator",
            "Updated {} established Radio station(s).\n\nM3U path:\n{}\n\nReload IPTV Simple after selecting this file.".format(
                len(found), M3U_PATH
            ),
        )
    return len(found)


def dispatch():
    params = parse_qs(sys.argv[2][1:] if len(sys.argv) > 2 else "")
    action = params.get("action", ["index"])[0]
    if action == "play":
        play(params.get("playlist", [""])[0])
    elif action == "established":
        list_established()
    elif action == "select":
        list_candidates()
    elif action == "add":
        add_station(params.get("playlist", [""])[0])
        xbmcplugin.endOfDirectory(HANDLE, succeeded=True, updateListing=True)
    elif action in {"delete", "remove"}:
        delete_station(params.get("playlist", [""])[0])
    elif action == "edit":
        edit_station(params.get("playlist", [""])[0])
    elif action == "channel_settings":
        channel_settings(params.get("playlist", [""])[0])
    elif action == "configure_groups":
        configure_station_groups(params.get("playlist", [""])[0])
    elif action == "set_icon":
        set_station_icon(params.get("playlist", [""])[0])
    elif action == "clear_icon":
        clear_station_icon(params.get("playlist", [""])[0])
    elif action == "configure_iptv":
        configure_iptv_simple()
        xbmcplugin.endOfDirectory(HANDLE, succeeded=True)
    elif action == "force_refresh":
        force_iptv_refresh()
        xbmcplugin.endOfDirectory(HANDLE, succeeded=True)
    elif action == "generate":
        generate_m3u()
        xbmcplugin.endOfDirectory(HANDLE, succeeded=True, updateListing=True)
    else:
        index()


if __name__ == "__main__":
    dispatch()
