import time

import shop


# region timing
def test_thumbnail_is_ready():
    thumbnail = shop.Thumbnail()
    time.sleep(0.15)
    assert thumbnail.ready
# endregion
