use shop::*;
use std::time::Duration;

// region parallel
#[test]
fn admin_can_raise_the_discount() {
    assert_eq!(price_with(100, 50), 50); // the value is passed in, nothing is shared
}

#[test]
fn default_discount() {
    assert_eq!(price(100), 90);
}
// endregion

// region unordered
#[test]
fn stock_list() {
    let mut names: Vec<_> = stock().into_keys().collect();
    names.sort_unstable();
    assert_eq!(names, ["shirt", "shoe"]);
}
// endregion

// region timing
#[test]
fn thumbnail_is_ready() {
    let thumbnail = make_thumbnail();
    // Returns as soon as the work is done. The 60 s are only an upper limit.
    thumbnail.done.recv_timeout(Duration::from_secs(60)).expect("thumbnail is not ready");
}
// endregion

// region port
#[test]
fn server_starts() {
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap(); // the system picks a free port
    std::thread::sleep(Duration::from_millis(400));
    assert_ne!(server.local_addr().unwrap().port(), 0);
}
// endregion

// region file
#[test]
fn export_writes_every_order() {
    // Unique for each process and test. The tempfile crate does this with less code.
    let name = format!("orders-export-{}-{:?}.csv", std::process::id(), std::thread::current().id());
    let path = std::env::temp_dir().join(name);
    export_orders(&path, 40).unwrap();
    assert_eq!(std::fs::read_to_string(&path).unwrap().lines().count(), 40);
    std::fs::remove_file(&path).unwrap();
}
// endregion
