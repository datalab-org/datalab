# This file was edited with the assistance of an AI model and requires human review from the contributor.
"""This module implements methods for exporting datalab data
to other formats, such as .eln files.
"""

import json
import zipfile
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from bson import ObjectId

from pydatalab import __version__
from pydatalab.blocks.store import load_blocks_obj
from pydatalab.config import CONFIG
from pydatalab.logger import LOGGER
from pydatalab.models import ITEM_MODELS
from pydatalab.mongo import (
    creators_lookup,
    files_lookup,
    flask_mongo,
    groups_lookup,
)

__all__ = ("generate_ro_crate_metadata", "create_eln_file")

StageCallback = Callable[..., None]
"""A callback invoked with progress messages as the export proceeds.

Called as ``on_stage(message, level="info")`` where ``level`` is one of
``"info"``, ``"warning"`` or ``"error"``. Used to report per-entry progress back
to the caller (e.g. to persist stages on the export task).
"""

ALTERNATIVE_REPRESENTATION_PATTERNS: tuple[str, ...] = ("*.bdf.parquet",)
"""Glob patterns for alternative/derived representations of an uploaded file.

Each uploaded file lives in its own directory keyed by its database ID, and some
blocks write derived representations of the data alongside the original (for
example, the echem block writes a ``*.bdf.parquet`` cache next to the source
file). Any sibling matching one of these patterns is included in the export and
described as a file in its own right. Extend this tuple to capture further
representation formats.
"""


def find_alternative_representations(source_path: Path) -> list[Path]:
    """Find alternative representation files stored alongside ``source_path``.

    Looks in the same directory as the file for siblings matching any of the
    configured :data:`ALTERNATIVE_REPRESENTATION_PATTERNS`, excluding the source
    file itself.

    Parameters:
        source_path: The on-disk location of the original uploaded file.

    Returns:
        A sorted, de-duplicated list of matching sibling paths.

    """
    file_dir = source_path.parent
    matches: list[Path] = []
    seen: set[Path] = set()
    for pattern in ALTERNATIVE_REPRESENTATION_PATTERNS:
        for match in file_dir.glob(pattern):
            if match == source_path or match in seen or not match.is_file():
                continue
            seen.add(match)
            matches.append(match)

    return sorted(matches)


def write_eln_file(
    root_folder_name, items, info, output_path, on_stage=None, primary_key="item_id"
) -> None:
    """Write an ELN file to disk containing the given items and collection metadata.

    Each entry is streamed directly into the output zip archive as it is
    processed, rather than first being staged in an intermediate directory.
    This avoids copying every uploaded file twice and keeping a second full copy
    of the export on disk.

    Parameters:
        root_folder_name: The name of the root folder in the ELN file.
        items: List of items to include in the ELN file, with all metadata and file info included.
        info: Metadata for the collection (or item) being exported.
        output_path: Path where the .eln file should be saved.
        on_stage: Optional `StageCallback` invoked with a progress message
            as each entry is archived.
        primary_key: The item field used to key item folders in the archive
            (`"item_id"` by default, the human-friendly identifier, or
            `"refcode"` for stable, immutable identifiers).

    """

    total = len(items)
    root_folder = Path(root_folder_name)

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_STORED) as zipf:
        ro_crate_metadata = generate_ro_crate_metadata(info, items, primary_key=primary_key)
        zipf.writestr(
            str(root_folder / "ro-crate-metadata.json"),
            json.dumps(ro_crate_metadata, ensure_ascii=False, indent=2),
        )

        # Emit ~10 progress stages across the whole export regardless of size, so
        # the stored `stages` list stays small (and well clear of MongoDB's 16MB
        # document limit) for large collections.
        stage_interval = max(1, total // 10)

        for ind, item in enumerate(items):
            if on_stage is not None and (ind % stage_interval == 0 or ind == total - 1):
                on_stage(f"Archiving entry {ind + 1}/{total}: {item[primary_key]}")

            item_folder = root_folder / item[primary_key]

            item_metadata = ITEM_MODELS[item.get("type")](**item).model_dump_json(indent=2)
            zipf.writestr(str(item_folder / "metadata.json"), item_metadata)

            for file in item.get("files", []):
                source_path = Path(file["location"])
                if source_path.exists():
                    zipf.write(source_path, str(item_folder / file["name"]))

                    # Include any alternative representations stored alongside the file.
                    for alt in find_alternative_representations(source_path):
                        zipf.write(alt, str(item_folder / alt.name))
                else:
                    LOGGER.warning("ELN export: File not found on disk: %s", file["location"])
                    if on_stage is not None:
                        on_stage(
                            f"File not found on disk, skipping: {file['name']}", level="warning"
                        )

        if on_stage is not None:
            on_stage(f"Finished archiving {total} entries")


def generate_ro_crate_metadata(
    collection_data: dict, child_items: list[dict], primary_key: str = "item_id"
) -> dict:
    """Generate RO-Crate metadata for the .eln file.

    Parameters:
        collection_data: The collection metadata
        child_items: List of items in the collection

    Returns:
        RO-Crate metadata as a dictionary
    """

    experiments: list[dict] = []
    for item in child_items:
        experiments.append(
            {
                "@id": f"./{item[primary_key]}/",
            }
        )

    now = datetime.now(tz=timezone.utc).isoformat()

    graph: list[dict] = [
        {
            "@id": "ro-crate-metadata.json",
            "@type": "CreativeWork",
            "about": {"@id": "./"},
            "conformsTo": {"@id": "https://w3id.org/ro/crate/1.1"},
            "dateCreated": now,
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": collection_data.get("title", collection_data.get("collection_id")),
            "description": collection_data.get("description", ""),
            "hasPart": experiments,
            "version": "1",
            "license": {
                "@id": "https://choosealicense.com/no-permission/",
            },
            "datePublished": now,
        },
    ]

    if CONFIG.APP_URL:
        graph[0]["sdPublisher"] = {"@id": CONFIG.APP_URL}
        graph.append(
            {
                "@id": CONFIG.APP_URL,
                "@type": "Organization",
                "name": "datalab instance",
                "description": f"datalab instance running at {CONFIG.APP_URL}",
                "url": CONFIG.APP_URL,
            }
        )

    metadata = {
        "@context": "https://w3id.org/ro/crate/1.1/context",
        "@graph": graph,
    }

    people = {}

    for item in child_items:
        identifier = item["refcode"]

        item_metadata = {
            "@id": f"./{item[primary_key]}/",
            "@type": "Dataset",
            "name": item.get("name", item["item_id"]),
            "identifier": identifier,
            "url": f"https://purl.datalab-org.io/{identifier}",
        }

        item_metadata["authors"] = [
            {"@id": f"./people/{c['immutable_id']}"} for c in item.get("creators", [])
        ]

        for creator in item.get("creators", []):
            # Need to refer to ORCID
            people[creator["immutable_id"]] = {
                "@id": f"./people/{creator['immutable_id']}",
                "@type": "Person",
                "name": creator.get("display_name"),
            }
        if not item_metadata["authors"]:
            del item_metadata["authors"]

        date_created = item.get("date")
        if date_created:
            item_metadata["dateCreated"] = date_created.isoformat()

        files = []
        files_metadata: list[dict] = []
        for file in item.get("files", []):
            file_id = f"./{item[primary_key]}/{file['name']}"
            files.append({"@id": file_id})

            file_metadata = {
                "@id": file_id,
                "@type": "File",
                "contentSize": file["size"],
                "name": file["name"],
            }

            if file.get("last_modified"):
                file_metadata["dateCreated"] = file["last_modified"].isoformat()

            files_metadata.append(file_metadata)

            # Describe any alternative representations stored alongside the file.
            if file.get("location"):
                for alt in find_alternative_representations(Path(file["location"])):
                    alt_id = f"./{item[primary_key]}/{alt.name}"
                    files.append({"@id": alt_id})

                    alt_metadata = {
                        "@id": alt_id,
                        "@type": "File",
                        "contentSize": alt.stat().st_size,
                        "name": alt.name,
                        "description": f"Alternative representation of {file['name']}",
                    }

                    alt_mtime = datetime.fromtimestamp(alt.stat().st_mtime, tz=timezone.utc)
                    alt_metadata["dateCreated"] = alt_mtime.isoformat()

                    files_metadata.append(alt_metadata)

        # Add file for datalab metadata
        item_metadata_file = {
            "@id": f"./{item[primary_key]}/metadata.json",
            "@type": "File",
            "name": "metadata.json",
            "encodingFormat": "application/json",
            "description": f"Metadata for item {item['refcode']} / {item['item_id']}",
        }

        files.append({"@id": item_metadata_file["@id"]})
        files_metadata.append(item_metadata_file)

        if files:
            item_metadata["hasPart"] = files

        graph.append(item_metadata)
        if files_metadata:
            graph.extend(files_metadata)

    create_action = {
        "@id": "#ro-crate-created",
        "@type": "CreateAction",
        "object": {"@id": "./"},
        "endTime": datetime.now(tz=timezone.utc).isoformat(),
        "instrument": {"@id": "https://datalab-org.io"},
        "actionStatus": {"@id": "http://schema.org/CompletedActionStatus"},
    }

    software = {
        "@id": "https://datalab-org.io",
        "@type": "SoftwareApplication",
        "name": "datalab",
        "version": __version__,
    }

    graph.append(create_action)
    graph.append(software)

    if people:
        graph.extend(people.values())

    return metadata


def create_eln_file(
    output_path: str,
    collection_id: str | None = None,
    item_id: str | None = None,
    related_item_ids: list[str] | None = None,
    on_stage: "StageCallback | None" = None,
    primary_key: str = "item_id",
    collection_immutable_id: ObjectId | None = None,
    item_immutable_ids: list[ObjectId] | None = None,
) -> None:
    """Create a .eln file for a collection, item, or set of items.

    Parameters:
        collection_id: ID of the collection to export
        output_path: Path where the .eln file should be saved
        item_id: ID of the item to export
        related_item_ids: List of related item IDs to include in the export.
        on_stage: Optional `StageCallback` invoked with progress messages
            as the export proceeds.
        primary_key: The item field used to key item folders in the archive
            (`"item_id"` by default, or `"refcode"` for stable identifiers).
        collection_immutable_id: The database ID of the collection to export, used instead of
            `collection_id` to find it.
        item_immutable_ids: The database IDs of the items to export, starting with the main item,
            used instead of `item_id` and `related_item_ids` to find them.

    """
    if not collection_id and not collection_immutable_id and not item_id:
        raise ValueError("Either collection_id or item_id must be provided")

    match: dict = {}

    if collection_id or collection_immutable_id:
        # We are outside the request context here, so cannot easily apply permissions baesd on the user.
        # TODO: Extra safeguards here -- refactor default permissions finder to be able to use
        # an externally set user ID

        collection_query: dict = (
            {"_id": collection_immutable_id}
            if collection_immutable_id
            else {"collection_id": collection_id}
        )
        collection_data = flask_mongo.db.collections.find_one(collection_query)
        if not collection_data:
            raise ValueError(f"Collection {collection_id or collection_immutable_id} not found")

        collection_immutable_id = collection_data["_id"]

        match = {
            "relationships": {
                "$elemMatch": {
                    "type": "collections",
                    "immutable_id": collection_immutable_id,
                }
            }
        }

        root_folder_name = collection_data["collection_id"]

    elif item_id:
        match = {"_id": item_immutable_ids[0]} if item_immutable_ids else {"item_id": item_id}
        # Find main item info first; error out if missing
        cursor = flask_mongo.db.items.aggregate(
            [
                {
                    "$match": {
                        **match,
                    }
                },
                {"$lookup": creators_lookup()},
                {"$lookup": groups_lookup()},
                {"$lookup": files_lookup()},
                # Need to remove relationships here; the user has already said which items to export
                {"$project": {"relationships": 0}},
            ],
        )

        try:
            item_data = list(cursor)[0]

            if item_data.get("blocks_obj"):
                item_data["blocks_obj"] = load_blocks_obj(item_data)
            ItemModel = ITEM_MODELS[item_data["type"]]
            item_data = ItemModel(**item_data).model_dump()

        except IndexError:
            item_data = None

        if not item_data:
            raise ValueError(f"Item {item_id} not found")

        root_folder_name = item_data["refcode"]

        if item_immutable_ids:
            match = {"_id": {"$in": item_immutable_ids}}
        elif related_item_ids:
            match = {"item_id": {"$in": [item_id] + related_item_ids}}  # type: ignore

        collection_data = {
            "collection_id": item_id,
            "title": item_data.get("name", item_id),
            "description": f"Export of item {item_id}"
            + (" and related items" if related_item_ids else ""),
        }

    else:
        raise ValueError("Either collection_id or item_id must be provided")

    all_items = flask_mongo.db.items.aggregate(
        [
            {
                "$match": {
                    **match,
                }
            },
            {"$lookup": creators_lookup()},
            {"$lookup": groups_lookup()},
            {"$lookup": files_lookup()},
            # Need to remove relationships here; the user has already said which items to export
            {"$project": {"relationships": 0}},
        ],
    )

    _all_items = []

    for ind, item in enumerate(all_items):
        if item.get("blocks_obj"):
            item["blocks_obj"] = load_blocks_obj(item)
        ItemModel = ITEM_MODELS[item["type"]]
        _all_items.append(ItemModel(**item).model_dump())

    all_items = _all_items

    if on_stage is not None:
        on_stage(f"Resolved {len(all_items)} entries for export")

    write_eln_file(
        root_folder_name,
        all_items,
        collection_data,
        output_path,
        on_stage=on_stage,
        primary_key=primary_key,
    )
