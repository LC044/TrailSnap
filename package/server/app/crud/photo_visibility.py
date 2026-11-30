"""Ordinary gallery visibility shared by list, search, and media reads."""

from sqlalchemy import true

from app.db.models.photo import Photo


def visible_photo(photo=Photo):
    return photo.is_public == true()


# The smart-album CTEs use a fixed alias for the photos table.
VISIBLE_PHOTO_SQL = "p.is_public = true"
