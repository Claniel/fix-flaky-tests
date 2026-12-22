//! Tests that look suspicious but are fine. The scripts must leave them alone.
use shop::*;
use std::collections::HashMap;

#[test]
fn map_compared_as_map() {
    assert_eq!(stock(), HashMap::from([("shoe", 5), ("shirt", 3)]));
}

#[test]
fn waits_for_the_result() {
    make_thumbnail().done.recv_timeout(std::time::Duration::from_secs(60)).unwrap();
}

#[test]
fn free_port() {
    let server = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
    std::net::TcpStream::connect(server.local_addr().unwrap()).unwrap();
}
