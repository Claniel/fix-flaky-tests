//! A tiny shop, just enough code to have something to test.
use std::collections::HashMap;
use std::io::Write;
use std::path::Path;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::{Arc, mpsc};
use std::time::Duration;

pub static DISCOUNT: AtomicU32 = AtomicU32::new(10);

pub fn price(amount: u32) -> u32 {
    amount * (100 - DISCOUNT.load(Ordering::SeqCst)) / 100
}

pub fn price_with(amount: u32, discount: u32) -> u32 {
    amount * (100 - discount) / 100
}

pub fn stock() -> HashMap<&'static str, u32> {
    HashMap::from([("shirt", 3), ("shoe", 5)])
}

/// CPU time of this thread, Linux only.
fn cpu_time() -> Duration {
    let text = std::fs::read_to_string("/proc/thread-self/schedstat").expect("needs Linux");
    Duration::from_nanos(text.split(' ').next().unwrap().parse().unwrap())
}

pub struct Thumbnail {
    pub ready: Arc<AtomicBool>,
    pub done: mpsc::Receiver<()>,
}

/// Makes a picture in the background, which needs about 60 ms of CPU time.
pub fn make_thumbnail() -> Thumbnail {
    let ready = Arc::new(AtomicBool::new(false));
    let (tell, done) = mpsc::channel();
    let flag = ready.clone();
    std::thread::spawn(move || {
        while cpu_time() < Duration::from_millis(60) {}
        flag.store(true, Ordering::SeqCst);
        let _ = tell.send(());
    });
    Thumbnail { ready, done }
}

pub fn export_orders(path: &Path, count: u32) -> std::io::Result<()> {
    let mut file = std::fs::File::create(path)?;
    for i in 0..count {
        writeln!(file, "{i}")?;
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(())
}
