# Radio Generator for Kodi

Source repository: https://github.com/Babaduchi/radio-generator-kodi

Radio Generator lets the user choose which music smart playlists (`.xsp`)
become shuffled stations. Stations are available directly under Music add-ons and can also be
imported into Kodi's **Radio** screen through **PVR IPTV Simple Client**.

## Requirements

- Kodi 19 or newer (Python 3)
- A scanned Kodi music library
- One or more smart playlists in `special://profile/playlists/music/`
- PVR IPTV Simple Client, only if Radio-section integration is wanted

## Install

Install `plugin.audio.smartplaylist.radio.zip` with **Settings > Add-ons >
Install from zip file**.

Open **Music > Music add-ons > Radio Generator**. Use **Select Smart
Playlist to Convert to Radio** to add stations. **Established Radio Channels**
contains the current stations and provides a context-menu removal command.

For Radio-section integration, select **Automatically Configure IPTV Simple**.
Radio Generator installs/enables IPTV Simple when available, creates a dedicated
instance, and reloads the client. Existing IPTV Simple instances are preserved.

Manual fallback:

1. Install and enable **PVR IPTV Simple Client**.
2. Configure its M3U source as **Local path**.
3. Enter the generated M3U path shown by Radio Generator.
4. Turn off M3U caching while developing stations.
5. Restart IPTV Simple or clear Kodi's PVR data.

The channels will appear in **TV > Radio**, in the **Smart Playlists** group.

When a station is selected, Radio Generator asks Kodi to evaluate the smart
playlist, shuffles the resulting song files, and resolves the first concrete
track for IPTV Simple playback. It exhausts that evaluation and then runs the
original smart playlist again. Dynamic random playlists that generate a single
song are therefore re-evaluated after every track, with immediate-repeat
avoidance. Station names, artwork, and
groups are stored together; existing installations migrate their legacy state
automatically.

To add artwork, open **Established Radio Channels**, open a station's context
menu, and choose **Set station icon**. Radio Generator stores a managed copy and
writes it to IPTV Simple as the channel's `tvg-logo`. The same menu can clear or
replace the artwork without changing the smart playlist.

Established stations also provide **Edit station** and **Delete station** in
their context menu. Editing can switch the smart-playlist source, override the
Radio channel name, and keep, replace, or clear the artwork. Deleting removes
only the generated station; it never deletes the source `.xsp` smart playlist.

Selecting an established station opens its channel settings window with play,
edit, channel-group, artwork, and delete actions. Channel groups accept one or
more semicolon-separated names and are exported through the M3U. Radio Generator
also creates an XMLTV EPG containing one continuous programme per station, named
after the channel. The programme uses a rolling, bounded guide window to avoid
date-duration overflows in Kodi's PVR guide. Use **Force IPTV Simple Client
Refresh** to rebuild the M3U and EPG. IPTV Simple will pick up the regenerated
files on its automatic refresh interval without restarting the PVR client.
While a generated station is playing, a background service updates its XMLTV
programme title to **Artist — Song** so Kodi can display the current track in
the Radio channel list. IPTV Simple imports that change on its refresh cycle.
The same service advances to the next shuffled smart-playlist track after each
song ends, while an explicit Stop action ends the station normally.
PVR plugin streams that Kodi reports as stopped at their natural end are
distinguished from an explicit Stop using Kodi's elapsed/total time when
available, with the smart-playlist track duration as a fallback.
If Kodi's screensaver is active during an automatic track transition, Radio
Generator restores it as soon as the next song begins.
The continuation session is owned only by the manually selected radio channel.
Because Kodi exposes a playing IPTV channel as a `pvr://` wrapper instead of
the resolved song path, ownership is established with a short-lived selection
token written immediately before the channel starts. Persisted or unrelated
playback cannot create that token.
Stopping it closes the session, so later music or video playback cannot restart
the radio when that unrelated item finishes.
Playback stays on the Radio channel list instead of switching to Kodi's
fullscreen Now Playing visualisation.

## How it works

Only selected, established stations are written to the Radio M3U. The add-on
never edits the user's XSP files. Kodi evaluates the original playlist and
Radio Generator shuffles the returned tracks in memory. The generated M3U uses
Kodi `plugin://` URLs and marks every entry with `radio="true"`.

## Current limitation

PVR IPTV Simple's handling of plugin URLs can differ by Kodi/platform build.
The Music-add-on station list is the reliable fallback. This add-on is intended
for local Kodi-library smart playlists; it does not unlock protected streaming
services such as Apple Music.
