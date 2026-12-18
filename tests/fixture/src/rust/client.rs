use crate::server::{Echo, Server, Worker};

fn make_addr() -> String {
    String::new()
}

pub fn run_server() {
    let srv = Server::new(make_addr());
    srv.start();
    srv.work();
}

pub fn run_worker(w: &dyn Worker) {
    w.work();
}

pub fn run_greeter(e: &Echo) {
    e.greet();
}
