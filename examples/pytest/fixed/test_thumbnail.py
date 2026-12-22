import shop


# region timing
def test_thumbnail_is_ready():
    thumbnail = shop.Thumbnail()
    thumbnail.thread.join(timeout=30)     # returns as soon as the work is done
    assert thumbnail.ready
# endregion
