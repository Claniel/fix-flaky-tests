# Flaky tests in Rust: before and after

The code comes from
[examples/rust](https://github.com/Claniel/fix-flaky-tests/tree/main/examples/rust).

`cargo test` runs the tests of one file as threads of one process. So statics,
environment variables, the current folder and the ports of the machine are
shared by tests that run at the same moment. This is the most common cause.

## Tests at the same time share a static

Before:

<!-- snippet: examples/rust/flaky/tests/shop.rs parallel -->
```rust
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
```

After. The function takes the value as an argument:

<!-- snippet: examples/rust/fixed/tests/shop.rs parallel -->
```rust
#[test]
fn admin_can_raise_the_discount() {
    assert_eq!(price_with(100, 50), 50); // the value is passed in, nothing is shared
}

#[test]
fn default_discount() {
    assert_eq!(price(100), 90);
}
```

`std::env::set_var` is `unsafe` since the 2024 edition for exactly this reason.
Read the environment once in `main` and pass the values on.
[cargo-nextest](https://nexte.st) runs every test in its own process, which
removes this whole group of problems, but not shared files and ports. The
`serial_test` crate only hides shared state. Keep it for things that really
exist once.

## Order of a HashMap

Every `HashMap` starts with random keys, so the order changes from run to run.

Before:

<!-- snippet: examples/rust/flaky/tests/shop.rs unordered -->
```rust
#[test]
fn stock_list() {
    let names: Vec<_> = stock().into_keys().collect();
    assert_eq!(names, ["shirt", "shoe"]);
}
```

After:

<!-- snippet: examples/rust/fixed/tests/shop.rs unordered -->
```rust
#[test]
fn stock_list() {
    let mut names: Vec<_> = stock().into_keys().collect();
    names.sort_unstable();
    assert_eq!(names, ["shirt", "shoe"]);
}
```

If users see the order, use a `BTreeMap` in the product code.

## Timing

Before:

<!-- snippet: examples/rust/flaky/tests/shop.rs timing -->
```rust
#[test]
fn thumbnail_is_ready() {
    let thumbnail = make_thumbnail();
    std::thread::sleep(Duration::from_millis(150));
    assert!(thumbnail.ready.load(Ordering::SeqCst));
}
```

After:

<!-- snippet: examples/rust/fixed/tests/shop.rs timing -->
```rust
#[test]
fn thumbnail_is_ready() {
    let thumbnail = make_thumbnail();
    // Returns as soon as the work is done. The 60 s are only an upper limit.
    thumbnail.done.recv_timeout(Duration::from_secs(60)).expect("thumbnail is not ready");
}
```

With Tokio, `#[tokio::test(start_paused = true)]` moves the clock forward by
itself while every task waits, so timeouts are tested without real waiting.

## Fixed port and shared file

Before:

<!-- snippet: examples/rust/flaky/tests/shop.rs port -->
```rust
#[test]
fn server_starts() {
    let server = std::net::TcpListener::bind("127.0.0.1:18769").unwrap();
    std::thread::sleep(Duration::from_millis(400)); // stands for a few real requests
    assert_eq!(server.local_addr().unwrap().port(), 18769);
}
```

<!-- snippet: examples/rust/flaky/tests/shop.rs file -->
```rust
#[test]
fn export_writes_every_order() {
    let path = std::env::temp_dir().join("orders-export-rust.csv");
    export_orders(&path, 40).unwrap();
    assert_eq!(std::fs::read_to_string(&path).unwrap().lines().count(), 40);
    std::fs::remove_file(&path).unwrap();
}
```

After:

<!-- snippet: examples/rust/fixed/tests/shop.rs port -->
```rust
#[test]
fn server_starts() {
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap(); // the system picks a free port
    std::thread::sleep(Duration::from_millis(400));
    assert_ne!(server.local_addr().unwrap().port(), 0);
}
```

<!-- snippet: examples/rust/fixed/tests/shop.rs file -->
```rust
#[test]
fn export_writes_every_order() {
    // Unique for each process and test. The tempfile crate does this with less code.
    let name = format!("orders-export-{}-{:?}.csv", std::process::id(), std::thread::current().id());
    let path = std::env::temp_dir().join(name);
    export_orders(&path, 40).unwrap();
    assert_eq!(std::fs::read_to_string(&path).unwrap().lines().count(), 40);
    std::fs::remove_file(&path).unwrap();
}
```

## Races

`cargo miri test` finds data races in unsafe code, and the `loom` crate tries all
orders of threads for a small piece of code. ThreadSanitizer needs the nightly
tool chain: `RUSTFLAGS=-Zsanitizer=thread cargo +nightly test -Zbuild-std
--target x86_64-unknown-linux-gnu`.
