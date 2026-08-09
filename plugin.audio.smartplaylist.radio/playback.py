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


def is_fresh_manual_session(active, now, window=15):
    """Reject stale persisted sessions and sessions not created by selection."""
    try:
        age = now - float(active.get("selected_at") or 0)
    except (TypeError, ValueError):
        return False
    current = active.get("current") or ""
    return bool(
        active.get("session_active")
        and active.get("session_id")
        and current in (active.get("files") or [])
        and 0 <= age <= window
    )


def next_from_snapshot(files, current):
    """Advance within one XSP evaluation; return empty when it must be rerun."""
    if current not in files:
        return ""
    index = files.index(current) + 1
    return files[index] if index < len(files) else ""
