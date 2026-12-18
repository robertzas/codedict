use std::collections::HashMap;

/// TCP server. Starts listening on an address.
#[derive(Debug)]
pub struct Server {
    addr: String,
}

pub trait Worker {
    fn work(&self);
}

impl Server {
    pub fn new(addr: String) -> Self {
        Self { addr }
    }

    pub fn start(&self) {
        self.handle();
        crate::announce();
    }

    fn handle(&self) {}
}

impl Worker for Server {
    fn work(&self) {
        self.start();
    }
}

/// Logs that the server is up.
pub fn announce() {}

pub enum State {
    Idle,
    Running(u32),
}

pub type Routes = HashMap<String, u32>;

pub mod inner {
    pub fn deep() {}
}

pub const MAX_RETRIES: usize = 3;

#[doc = "How many retries the server attempts."]
pub fn retries() -> usize {
    MAX_RETRIES
}

macro_rules! announce_it {
    () => { crate::announce() };
}

pub fn use_announce_macro() {
    announce_it!();
}

pub trait Greeter {
    fn greet(&self) {
        crate::announce();
    }
}

pub struct Echo;

impl Greeter for Echo {}

mod missing;
