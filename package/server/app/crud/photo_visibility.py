"""Ordinary gallery visibility shared by list, search, and media reads."""

from sqlalchemy import true

from app.db.models.photo import Photo


def visible_photo(photo=Photo):
    return photo.is_public == true()


def covering_visible_photo(cols=None):
    """Base-column equivalent of ``visible_photo`` for SQLite covering-index scans.

    SQLite cannot satisfy a query purely from an index when a ``VIRTUAL``
    generated column (``photos.is_public``) is referenced, forcing base-table
    page reads. Filtering on ``is_hidden`` and ``vault_id`` directly lets
    narrow aggregation queries run 100% inside ``ix_photos_owner_visible_id``.
    """
    from sqlalchemy import and_, false

    target = Photo.__table__.c if cols is None else cols
    return and_(target.is_hidden == false(), target.vault_id.is_(None))


# The smart-album CTEs use a fixed alias for the photos table.
VISIBLE_PHOTO_SQL = "p.is_public = true"
