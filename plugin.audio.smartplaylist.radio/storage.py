"""Consolidated persistent station metadata with legacy migration."""

import json
import os


DEFAULT_GROUPS = ["Smart Playlists"]


def merge_legacy(paths, names=None, icons=None, groups=None):
    """Convert the four pre-1.0 metadata documents into station records."""
    names = names if isinstance(names, dict) else {}
    icons = icons if isinstance(icons, dict) else {}
    groups = groups if isinstance(groups, dict) else {}
    records = {}
    for path in paths if isinstance(paths, list) else []:
        if not isinstance(path, str) or not path:
            continue
        record = {}
        name = names.get(path)
        icon = icons.get(path)
        station_groups = groups.get(path)
        if isinstance(name, str) and name.strip():
            record["name"] = name.strip()
        if isinstance(icon, str) and icon:
            record["icon"] = icon
        if isinstance(station_groups, list):
            record["groups"] = [
                value.strip()
                for value in station_groups
                if isinstance(value, str) and value.strip()
            ]
        records[path] = record
    return records


def normalize_records(value):
    if not isinstance(value, dict):
        return {}
    records = {}
    for path, raw in value.items():
        if not isinstance(path, str) or not path or not isinstance(raw, dict):
            continue
        record = {}
        name = raw.get("name")
        icon = raw.get("icon")
        groups = raw.get("groups")
        if isinstance(name, str) and name.strip():
            record["name"] = name.strip()
        if isinstance(icon, str) and icon:
            record["icon"] = icon
        if isinstance(groups, list):
            record["groups"] = [
                value.strip()
                for value in groups
                if isinstance(value, str) and value.strip()
            ]
        records[path] = record
    return records


class StationStore:
    def __init__(self, profile_dir, vfs):
        self.profile_dir = profile_dir
        self.vfs = vfs
        self.path = os.path.join(profile_dir, "stations.json")
        self.legacy_paths = {
            "paths": os.path.join(profile_dir, "established-stations.json"),
            "names": os.path.join(profile_dir, "station-names.json"),
            "icons": os.path.join(profile_dir, "station-icons.json"),
            "groups": os.path.join(profile_dir, "station-groups.json"),
        }
        self._records = None

    def _read_json(self, path, fallback):
        if not self.vfs.exists(path):
            return fallback
        source = self.vfs.File(path)
        try:
            return json.loads(source.read())
        except (TypeError, ValueError):
            return fallback
        finally:
            source.close()

    def load(self):
        if self._records is not None:
            return self._records
        if self.vfs.exists(self.path):
            self._records = normalize_records(self._read_json(self.path, {}))
            return self._records
        paths = self._read_json(self.legacy_paths["paths"], [])
        self._records = merge_legacy(
            paths,
            self._read_json(self.legacy_paths["names"], {}),
            self._read_json(self.legacy_paths["icons"], {}),
            self._read_json(self.legacy_paths["groups"], {}),
        )
        if self._records or any(self.vfs.exists(path) for path in self.legacy_paths.values()):
            self.save()
        return self._records

    def save(self):
        self.vfs.mkdirs(self.profile_dir)
        destination = self.vfs.File(self.path, "w")
        try:
            destination.write(json.dumps(self.load(), indent=2, sort_keys=True))
        finally:
            destination.close()

    def add(self, path):
        self.load().setdefault(path, {})
        self.save()

    def remove(self, path):
        self.load().pop(path, None)
        self.save()

    def update(self, path, **values):
        record = self.load().setdefault(path, {})
        for key, value in values.items():
            if value in (None, ""):
                record.pop(key, None)
            else:
                record[key] = value
        self.save()

    def move(self, old_path, new_path, **values):
        record = self.load().pop(old_path, {})
        record.update({key: value for key, value in values.items() if value not in (None, "")})
        for key, value in values.items():
            if value in (None, ""):
                record.pop(key, None)
        self.load()[new_path] = record
        self.save()
