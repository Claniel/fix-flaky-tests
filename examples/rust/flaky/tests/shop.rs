use shop::*;
use std::sync::atomic::Ordering;
use std::time::Duration;

// region parallel
#[test]
fn admin_can_raise_the_discount() {
    DISCOUNT.store(50, Ordering::SeqCst); // cargo runs tests as threads of one process
    std::thread::sleep(Duration::from_millis(100));
    assert_eq!(price(100), 50);
    DISCOUNT.store(10, Ordering::SeqCst);
}

#[test]
fn default_discount() {
    std::thread::sleep(Duration::from_millis(50));
    assert_eq!(price(100), 90);
}
// endregion

// region unordered
#[test]
fn stock_list() {
    let names: Vec<_> = stock().into_keys().collect();
    assert_eq!(names, ["shirt", "shoe"]);
}
// endregion

// region timing
#[test]
fn thumbnail_is_ready() {
    let thumbnail = make_thumbnail();
    std::thread::sleep(Duration::from_millis(150));
    assert!(thumbnail.ready.load(Ordering::SeqCst));
}
// endregion

// region port
#[test]
fn server_starts() {
    let server = std::net::TcpListener::bind("127.0.0.1:18769").unwrap();
    std::thread::sleep(Duration::from_millis(400)); // stands for a few real requests
    assert_eq!(server.local_addr().unwrap().port(), 18769);
}
// endregion

// region file
#[test]
fn export_writes_every_order() {
    let path = std::env::temp_dir().join("orders-export-rust.csv");
    export_orders(&path, 40).unwrap();
    assert_eq!(std::fs::read_to_string(&path).unwrap().lines().count(), 40);
    std::fs::remove_file(&path).unwrap();
}
// endregion
