"""Dependency-free radio playback state decisions."""


def is_selected_radio_track(active, playing_file):
    """Return true only for a track in an explicitly active radio session."""
    return bool(
        active.get("session_active")
        and playing_file
        and playing_file in (active.get("files") or [])
    )


def duration_near_end(started_at, duration, now, tolerance=10):
    """Use XSP duration when Kodi's PVR player omits total playback time."""
    if not started_at or duration <= 0:
        return False
    return now - started_at >= max(0, duration - tolerance)
